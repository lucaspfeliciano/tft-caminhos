"""Coletor de partidas ranqueadas de TFT (Challenger/GM/Mestre) via API da Riot.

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

# --- configuração -----------------------------------------------------------
GRUPOS = {  # roteamento regional -> plataformas
    "americas": ["br1", "na1"],
    "asia": ["kr"],
    "europe": ["euw1"],
}
TIERS = ["challenger", "grandmaster", "master"]  # TODO: tirar master quando a ladder encher
FILA_RANQUEADA = 1100
INTERVALO_POR_HOST = 1.3  # ~92 chamadas a cada 2 min por host (limite 100/2min)
GUARDAR_DIAS = 30
BANCO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tft.db")
# -----------------------------------------------------------------------------

_ultima = {}
_lock = threading.Lock()


class ChaveInvalida(Exception):
    pass


def get(host, caminho, chave):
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
        """
    )
    return con


def limpar_antigas(con):
    limite = int((time.time() - GUARDAR_DIAS * 86400) * 1000)
    velhas = "SELECT match_id FROM partidas WHERE data_ms < ?"
    con.execute(f"DELETE FROM unidades WHERE match_id IN ({velhas})", (limite,))
    con.execute(f"DELETE FROM jogadores WHERE match_id IN ({velhas})", (limite,))
    con.execute("DELETE FROM partidas WHERE data_ms < ?", (limite,))
    con.commit()
    con.execute("VACUUM")


def salvar_partida(con, regiao, partida, bruto=False):
    info = partida["info"]
    mid = partida["metadata"]["match_id"]
    con.execute(
        "INSERT OR IGNORE INTO partidas VALUES (?,?,?,?,?,?)",
        (mid, regiao, info.get("game_version"), info.get("tft_set_number"),
         info.get("game_datetime"), json.dumps(partida) if bruto else None),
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


def coletar_grupo(rota, plataformas, chave, args, con, vistas, fim, erros):
    try:
        for plat in plataformas:
            puuids = []
            for tier in TIERS:
                liga = get(plat, f"/tft/league/v1/{tier}", chave) or {}
                ent = liga.get("entries", []) if isinstance(liga, dict) else []
                print(f"::notice::[{plat}] {tier}: resposta {type(liga).__name__} chaves={list(liga)[:8] if isinstance(liga, dict) else '-'} entries={len(ent)} exemplo={sorted(ent[0])[:12] if ent else '-'}", flush=True)
                puuids += [e["puuid"] for e in liga.get("entries", []) if e.get("puuid")]
            print(f"::notice::[{plat}] {len(puuids)} jogadores Challenger/GM/Mestre", flush=True)
            ids = set()
            for puuid in puuids:
                if time.time() > fim:
                    break
                ids.update(get(rota, f"/tft/match/v1/matches/by-puuid/{puuid}/ids?count={args.partidas}", chave) or [])
            novas = sorted(ids - vistas, reverse=True)  # mais recentes primeiro
            print(f"::notice::[{plat}] {len(ids)} partidas encontradas, {len(novas)} novas", flush=True)
            for i, mid in enumerate(novas, 1):
                if time.time() > fim:
                    print(f"[{plat}] tempo esgotado; o resto fica para a próxima", flush=True)
                    return
                partida = get(rota, f"/tft/match/v1/matches/{mid}", chave)
                with _lock:
                    if partida and partida["info"].get("queue_id") == FILA_RANQUEADA:
                        salvar_partida(con, plat, partida, args.bruto)
                    con.execute("INSERT OR IGNORE INTO vistas VALUES (?)", (mid,))
                    vistas.add(mid)
                    if i % 25 == 0:
                        con.commit()
            with _lock:
                con.commit()
    except ChaveInvalida:
        erros.append(rota)
    except Exception as e:
        import traceback
        print(f"::error::[{rota}] {type(e).__name__}: {e} | {traceback.format_exc().splitlines()[-3].strip()}", flush=True)
        erros.append(rota)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--partidas", type=int, default=10, help="partidas recentes por jogador")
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
    fim = time.time() + args.max_minutos * 60
    erros = []
    threads = [threading.Thread(target=coletar_grupo, args=(r, p, chave, args, con, vistas, fim, erros))
               for r, p in GRUPOS.items()]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    con.commit()
    total = con.execute("SELECT COUNT(*) FROM partidas").fetchone()[0]
    print(f"::notice::Banco com {total} partidas.")
    if erros:
        sys.exit("A coleta teve erro. Veja as anotações acima.")


if __name__ == "__main__":
    main()
