"""Gera CSVs de estudo a partir do tft.db.

Uso:
    python stats.py                 # set mais recente no banco, todas as datas
    python stats.py --dias 7        # só últimos 7 dias (útil depois de um patch)
    python stats.py --min 50        # amostra mínima por linha (padrão 30)

Saída na pasta saida/:
    augments.csv             colocação média, top 4 e vitória por augment
    augments_por_ordem.csv   o mesmo, separado por 1º/2º/3º augment escolhido
    itens_por_unidade.csv    colocação média de cada item em cada unidade
    comps.csv                colocação média pelas 2 maiores traits ativas
Colocação média menor = melhor. Média geral é 4,5.
"""
import argparse
import csv
import json
import os
import sqlite3
import time
from collections import defaultdict

PASTA = os.path.dirname(os.path.abspath(__file__))


def agregar():
    return {"n": 0, "soma": 0, "top4": 0, "vit": 0}


def somar(a, colocacao):
    a["n"] += 1
    a["soma"] += colocacao
    a["top4"] += colocacao <= 4
    a["vit"] += colocacao == 1


def escrever(nome, chaves, dados, minimo):
    linhas = []
    for k, a in dados.items():
        if a["n"] < minimo:
            continue
        k = k if isinstance(k, tuple) else (k,)
        linhas.append(list(k) + [a["n"], round(a["soma"] / a["n"], 2),
                                 round(100 * a["top4"] / a["n"], 1),
                                 round(100 * a["vit"] / a["n"], 1)])
    linhas.sort(key=lambda l: l[-3])
    caminho = os.path.join(PASTA, "saida", nome)
    with open(caminho, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(chaves + ["jogos", "colocacao_media", "top4_pct", "vitoria_pct"])
        w.writerows(linhas)
    print(f"{nome}: {len(linhas)} linhas")


def limpar(nome):
    # TFT19_Augment_Foo -> Foo ; TFT19_Ahri -> Ahri ; TFT_Item_Deathblade -> Deathblade
    return nome.split("_")[-1] if nome else nome


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dias", type=int)
    ap.add_argument("--min", type=int, default=30)
    args = ap.parse_args()

    con = sqlite3.connect(os.path.join(PASTA, "tft.db"))
    set_atual = con.execute("SELECT MAX(set_num) FROM partidas").fetchone()[0]
    filtro, params = "p.set_num = ?", [set_atual]
    if args.dias:
        filtro += " AND p.data_ms >= ?"
        params.append(int((time.time() - args.dias * 86400) * 1000))

    os.makedirs(os.path.join(PASTA, "saida"), exist_ok=True)
    n = con.execute(f"SELECT COUNT(*) FROM partidas p WHERE {filtro}", params).fetchone()[0]
    print(f"Set {set_atual}: {n} partidas")

    aug, aug_ord, comps = defaultdict(agregar), defaultdict(agregar), defaultdict(agregar)
    for colocacao, augs, traits in con.execute(
        f"SELECT j.colocacao, j.augments, j.traits FROM jogadores j "
        f"JOIN partidas p USING(match_id) WHERE {filtro}", params):
        for ordem, a in enumerate(json.loads(augs), 1):
            somar(aug[limpar(a)], colocacao)
            somar(aug_ord[(limpar(a), ordem)], colocacao)
        principais = sorted(json.loads(traits), key=lambda t: -t["unidades"])[:2]
        chave = " + ".join(f"{t['unidades']} {limpar(t['nome'])}" for t in principais)
        somar(comps[chave], colocacao)

    itens = defaultdict(agregar)
    for colocacao, unidade, lista in con.execute(
        f"SELECT j.colocacao, u.unidade, u.itens FROM unidades u "
        f"JOIN jogadores j USING(match_id, puuid) JOIN partidas p USING(match_id) "
        f"WHERE {filtro}", params):
        for item in set(json.loads(lista)):
            somar(itens[(limpar(unidade), limpar(item))], colocacao)

    escrever("augments.csv", ["augment"], aug, args.min)
    escrever("augments_por_ordem.csv", ["augment", "ordem"], aug_ord, args.min)
    escrever("itens_por_unidade.csv", ["unidade", "item"], itens, args.min)
    escrever("comps.csv", ["comp"], comps, args.min)


if __name__ == "__main__":
    main()
