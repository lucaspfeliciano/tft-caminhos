"""Coletor de partidas ranqueadas de TFT via API da Riot, com coleta em cadeia.

Sementes: jogadores de Challenger/GM/Mestre e das primeiras páginas de Diamante I e II
de cada servidor. Cada partida baixada traz 8 jogadores; os outros 7 entram na fila
(até PROFUNDIDADE saltos), então a amostra cresce mesmo com a ladder vazia no começo do set.

Roda no GitHub Actions todo dia (ver .github/workflows/coletar.yml), mas também funciona local:
    export RIOT_API_KEY=RGAPI-...
    python coletor.py --partidas 10 --max-minutos 60

Só biblioteca padrão. Cada roteamento regional (americas, asia, europe) roda em paralelo,
porque o limite de requisições da Riot é separado por região.
Partidas já salvas são puladas; o que não coube no tempo fica para a próxima execução.
"""
import argparse
import json
import os
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import deque

# --- configuração -----------------------------------------------------------
GRUPOS = {  # roteamento regional -> plataformas (a primeira de cada grupo tem prioridade na fila)
    "americas": ["na1", "br1", "la1", "la2"],
    "asia": ["kr", "jp1"],
    "europe": ["euw1", "eun1", "tr1", "ru"],
    "sea": ["oc1", "sg2", "tw2", "vn2"],
}
TIERS_TOPO = ["challenger", "grandmaster", "master"]
DIAMANTE = ["I", "II"]          # divisões de Diamante usadas como semente (página 1 de cada)
PROFUNDIDADE = 2                # saltos a partir das sementes na coleta em cadeia
REBUSCAR_HORAS = 20             # não busca de novo o histórico de um jogador antes disso
FILA_RANQUEADA = 1100
INTERVALO_POR_HOST = 1.3  # ~92 chamadas a cada 2 min por host (limite 100/2min)
GUARDAR_DIAS = 14
BANCO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tft.db")
# -----------------------------------------------------------------------------

_ultima = {}
_lock = threading.Lock()


class ChaveInvalida(Exception):
    pass


def get(host, caminho, chave, tolerante=False):
    url = f"https://{host}.api.riotgames.com{caminho}"
    for _ in range(5):
        espera = INTERVALO_POR_HOST - (time.time() - _ultima.get(host, 0))
        if espera > 0:
            time.sleep(espera)
        _ultima[host] = time.time()
        req = urllib.request.Request(url, headers={"X-Riot-Token": chave, "User-Agent": "tft-caminhos/1.0 (+github.com/lucaspfeliciano/tft-caminhos)", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(int(e.headers.get("Retry-After", 10)))
                continue
            if e.code in (401, 403) and tolerante:
                print(f"::warning::Riot respondeu {e.code} em {host}{caminho.split('?')[0]}; pulando", flush=True)
                return None
            if e.code in (401, 403):
                corpo = e.read()[:300].decode("utf-8", "replace")
                print(f"  Riot respondeu {e.code} em {host}{caminho}: {corpo}", flush=True)
                print(f"::error::Riot respondeu {e.code} em {host}{caminho.split('?')[0]}: {corpo.replace(chr(10),' ')}", flush=True)
                raise ChaveInvalida()
            if e.code == 404:
                if "/league/" in caminho:
                    print(f"::warning::Riot respondeu 404 em {host}{caminho.split('?')[0]}", flush=True)
                return None
            print(f"::warning::Riot respondeu {e.code} em {host}{caminho.split('?')[0]}; tentando de novo", flush=True)
            time.sleep(5)
        except (urllib.error.URLError, TimeoutError):
            time.sleep(5)
    return None


def abrir_banco():
    con = sqlite3.connect(BANCO, check_same_thread=False)
    con.executescript(
        """
        CREATE TABLE IF NOT EXISTS partidas (
            match_id TEXT PRIMARY KEY, regiao TEXT, versao TEXT,
            set_num INTEGER, data_ms INTEGER, bruto TEXT);
        CREATE TABLE IF NOT EXISTS jogadores (
            match_id TEXT, puuid TEXT, colocacao INTEGER, nivel INTEGER,
            gold_restante INTEGER, ultima_rodada INTEGER,
            augments TEXT, traits TEXT, PRIMARY KEY (match_id, puuid));
        CREATE TABLE IF NOT EXISTS unidades (
            match_id TEXT, puuid TEXT, unidade TEXT, estrelas INTEGER, custo INTEGER, itens TEXT);
        CREATE INDEX IF NOT EXISTS ix_unid_match ON unidades(match_id);
        CREATE TABLE IF NOT EXISTS vistas (match_id TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS buscados (puuid TEXT PRIMARY KEY, ts INTEGER);
        """
    )
    if "elo" not in [r[1] for r in con.execute("PRAGMA table_info(partidas)")]:
        con.execute("ALTER TABLE partidas ADD COLUMN elo TEXT")  # tier da semente que levou à partida
    return con


def limpar_antigas(con):
    limite = int((time.time() - GUARDAR_DIAS * 86400) * 1000)
    velhas = "SELECT match_id FROM partidas WHERE data_ms < ?"
    con.execute(f"DELETE FROM unidades WHERE match_id IN ({velhas})", (limite,))
    con.execute(f"DELETE FROM jogadores WHERE match_id IN ({velhas})", (limite,))
    con.execute("DELETE FROM partidas WHERE data_ms < ?", (limite,))
    con.execute("DELETE FROM buscados WHERE ts < ?", (int(time.time()) - 3 * 86400,))
    con.commit()
    con.execute("VACUUM")


def salvar_partida(con, regiao, partida, elo, bruto=False):
    info = partida["info"]
    mid = partida["metadata"]["match_id"]
    con.execute(
        "INSERT OR IGNORE INTO partidas (match_id, regiao, versao, set_num, data_ms, bruto, elo) VALUES (?,?,?,?,?,?,?)",
        (mid, regiao, info.get("game_version"), info.get("tft_set_number"),
         info.get("game_datetime"), json.dumps(partida) if bruto else None, elo),
    )
    for p in info["participants"]:
        traits = [{"nome": t["name"], "unidades": t["num_units"], "estilo": t.get("style", 0)}
                  for t in p.get("traits", []) if t.get("tier_current", 0) > 0]
        con.execute(
            "INSERT OR IGNORE INTO jogadores VALUES (?,?,?,?,?,?,?,?)",
            (mid, p["puuid"], p["placement"], p.get("level"), p.get("gold_left"),
             p.get("last_round"), json.dumps(p.get("augments", [])), json.dumps(traits)),
        )
        for u in p.get("units", []):
            con.execute("INSERT INTO unidades VALUES (?,?,?,?,?,?)",
                        (mid, p["puuid"], u["character_id"], u.get("tier"), u.get("rarity"),
                         json.dumps(u.get("itemNames", []))))


def sementes(plat, chave):
    """Jogadores de topo + Diamante I/II de um servidor: [(puuid, tier)]."""
    out = []
    for tier in TIERS_TOPO:
        liga = get(plat, f"/tft/league/v1/{tier}?queue=RANKED_TFT", chave, tolerante=True) or {}
        out += [(e["puuid"], tier) for e in liga.get("entries", []) if e.get("puuid")]
    for div in DIAMANTE:
        lista = get(plat, f"/tft/league/v1/entries/DIAMOND/{div}?queue=RANKED_TFT&page=1", chave, tolerante=True) or []
        out += [(e["puuid"], "diamond") for e in lista if isinstance(e, dict) and e.get("puuid")]
    return out


def coletar_grupo(rota, plataformas, chave, args, con, vistas, buscados, fim, erros, contagem):
    try:
        # fila intercalada entre servidores, com o primeiro do grupo (ex.: NA) em dobro
        por_plat = {}
        for plat in plataformas:
            s = sementes(plat, chave)
            por_plat[plat] = [(p, t, 0, plat) for p, t in s]
            print(f"[{plat}] {len(s)} sementes", flush=True)
        fila, ordem = deque(), plataformas[:1] + plataformas
        while any(por_plat.values()):
            for plat in ordem:
                if por_plat[plat]:
                    fila.append(por_plat[plat].pop(0))
        na_fila = {x[0] for x in fila}
        desde = int(time.time() - GUARDAR_DIAS * 86400)
        n_jog = n_part = 0
        while fila and time.time() < fim:
            puuid, elo, prof, plat = fila.popleft()
            if time.time() - buscados.get(puuid, 0) < REBUSCAR_HORAS * 3600:
                continue
            ids = get(rota, f"/tft/match/v1/matches/by-puuid/{puuid}/ids?count={args.partidas}&startTime={desde}", chave) or []
            with _lock:
                buscados[puuid] = int(time.time())
                con.execute("INSERT OR REPLACE INTO buscados VALUES (?,?)", (puuid, buscados[puuid]))
            n_jog += 1
            for mid in ids:
                if mid in vistas or time.time() > fim:
                    continue
                partida = get(rota, f"/tft/match/v1/matches/{mid}", chave)
                with _lock:
                    vistas.add(mid)
                    con.execute("INSERT OR IGNORE INTO vistas VALUES (?)", (mid,))
                    if not partida or partida["info"].get("queue_id") != FILA_RANQUEADA:
                        continue
                    salvar_partida(con, mid.split("_")[0].lower(), partida, elo, args.bruto)
                    n_part += 1
                    if n_part % 50 == 0:
                        con.commit()
                if prof < PROFUNDIDADE and len(fila) < 20000:
                    for p in partida["metadata"].get("participants", []):
                        if p not in na_fila and p not in buscados:
                            na_fila.add(p)
                            fila.append((p, elo, prof + 1, plat))  # vizinhos vão para o fim da fila
        with _lock:
            con.commit()
            contagem[rota] = (n_jog, n_part, len(fila))
        print(f"::notice::[{rota}] {n_jog} jogadores consultados, {n_part} partidas novas, {len(fila)} ainda na fila", flush=True)
    except ChaveInvalida:
        erros.append(rota)
    except Exception as e:
        import traceback
        print(f"::error::[{rota}] {type(e).__name__}: {e} | {traceback.format_exc().splitlines()[-3].strip()}", flush=True)
        erros.append(rota)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--partidas", type=int, default=20, help="partidas recentes por jogador")
    ap.add_argument("--max-minutos", type=int, default=300)
    ap.add_argument("--bruto", action="store_true", help="guardar o JSON completo de cada partida")
    args = ap.parse_args()

    chave = (os.environ.get("RIOT_API_KEY") or "").strip()
    if not chave:
        sys.exit("Defina RIOT_API_KEY.")
    print(f"Chave: {chave[:5]}…{chave[-4:]} ({len(chave)} caracteres)", flush=True)

    con = abrir_banco()
    limpar_antigas(con)
    vistas = {r[0] for r in con.execute("SELECT match_id FROM vistas")}
    buscados = dict(con.execute("SELECT puuid, ts FROM buscados"))
    contagem = {}
    fim = time.time() + args.max_minutos * 60
    erros = []
    threads = [threading.Thread(target=coletar_grupo, args=(r, p, chave, args, con, vistas, buscados, fim, erros, contagem))
               for r, p in GRUPOS.items()]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    con.commit()
    total = con.execute("SELECT COUNT(*) FROM partidas").fetchone()[0]
    por_reg = con.execute("SELECT regiao, COUNT(*) FROM partidas GROUP BY regiao ORDER BY 2 DESC").fetchall()
    print(f"::notice::Banco com {total} partidas ({GUARDAR_DIAS} dias): " + ", ".join(f"{r} {n}" for r, n in por_reg))
    if erros:
        sys.exit("A coleta teve erro. Veja as anotações acima.")


if __name__ == "__main__":
    main()
