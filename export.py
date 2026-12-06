"""Exporta o tft.db para dados.json, o arquivo que a página da ferramenta carrega.

Uso:
    python export.py              # set mais recente, todas as datas
    python export.py --dias 14 --saida site/dados.json
"""
import argparse
import datetime
import json
import os
import sqlite3
import time

PASTA = os.path.dirname(os.path.abspath(__file__))


class Indice:
    def __init__(self):
        self.lista, self.pos = [], {}

    def __call__(self, nome):
        if nome not in self.pos:
            self.pos[nome] = len(self.lista)
            self.lista.append(nome)
        return self.pos[nome]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias", type=int)
    ap.add_argument("--max-partidas", type=int, default=15000,
                    help="só as N partidas mais recentes, para o dados.json não pesar no navegador")
    ap.add_argument("--saida", default=os.path.join(PASTA, "dados.json"))
    args = ap.parse_args()

    con = sqlite3.connect(os.path.join(PASTA, "tft.db"))
    set_atual = con.execute("SELECT MAX(set_num) FROM partidas").fetchone()[0]
    filtro, params = "p.set_num = ?", [set_atual]
    if args.dias:
        filtro += " AND p.data_ms >= ?"
        params.append(int((time.time() - args.dias * 86400) * 1000))

    filtro += f" AND p.match_id IN (SELECT match_id FROM partidas p WHERE {filtro} ORDER BY data_ms DESC LIMIT ?)"
    params = params + params + [args.max_partidas]

    U, I, A, T = Indice(), Indice(), Indice(), Indice()
    unidades = {}
    for mid, puuid, unidade, estrelas, itens in con.execute(
        f"SELECT u.match_id, u.puuid, u.unidade, u.estrelas, u.itens FROM unidades u "
        f"JOIN partidas p USING(match_id) WHERE {filtro}", params):
        unidades.setdefault((mid, puuid), []).append(
            [U(unidade), estrelas or 1, [I(x) for x in json.loads(itens)]])

    boards, partidas = [], set()
    for mid, puuid, colocacao, augs, traits in con.execute(
        f"SELECT j.match_id, j.puuid, j.colocacao, j.augments, j.traits FROM jogadores j "
        f"JOIN partidas p USING(match_id) WHERE {filtro}", params):
        partidas.add(mid)
        boards.append([
            colocacao,
            unidades.get((mid, puuid), []),
            [A(a) for a in json.loads(augs)],
            [[T(t["nome"]), t["unidades"]] for t in json.loads(traits)],
        ])

    saida = {
        "set": set_atual,
        "partidas": len(partidas),
        "gerado": datetime.date.today().isoformat(),
        "dias": args.dias,
        "u": U.lista, "i": I.lista, "a": A.lista, "t": T.lista,
        "b": boards,
    }
    caminho = args.saida
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(saida, f, separators=(",", ":"))
    print(f"{len(partidas)} partidas, {len(boards)} boards -> {caminho} "
          f"({os.path.getsize(caminho) // 1024} KB)")


if __name__ == "__main__":
    main()
