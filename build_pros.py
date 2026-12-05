"""Lê dados_pros/*.txt e injeta os dados no site/index.html (entre /*PROS*/ ... /*FIM*/).

Rode depois de atualizar qualquer arquivo de dados_pros (ex.: a cada patch):
    python build_pros.py
"""
import json
import os
import re

PASTA = os.path.dirname(os.path.abspath(__file__))
DP = os.path.join(PASTA, "dados_pros")

ACADEMY_NOMES = {
    "ahri-alune": ("Ahri Alune", "Ahri"), "sona-max-cap": ("Sona Max Cap", "Sona"),
    "goth-baddie": ("Goth Baddie", "Zeri"), "vayne-graves": ("Vayne Graves", "Vayne"),
    "beach-rock": ("Beach Rock", "Graves"), "ionic-spazz": ("Ionic Spazz", "Jinx"),
    "jhin-flex": ("Jhin Flex", "Jhin"), "kda-reroll": ("KDA Reroll", "Neeko"),
    "hyperpop-reroll": ("Hyperpop Reroll", "Ziggs"), "slayer-viego": ("Slayer Viego", "Viego"),
    "pentakayle": ("Pentakayle", "Kayle"), "samira-qiyana": ("Samira Qiyana", "Qiyana"),
    "backstage-access": ("Backstage Access", "Aurora"), "draven-viego": ("Draven Viego", "Draven"),
    "malzahar-prodigy": ("Malzahar Prodigy", "Malzahar"), "renata-guards": ("Renata Guards", "Renata Glasc"),
    "lucian-ez": ("Lucian EZ", "Ezreal"), "ionic-spark": ("Ionic Spark", "Gwen"),
    "firestarter": ("Firestarter", "Akali"), "senna-steel": ("Senna Steel", "Senna"),
    "gu-damage": ("Gu Damage", "Akali"), "rock-idol": ("Rock Idol", "Vayne"),
    "heartsteel": ("Heartsteel", "Yone"), "sad-sax": ("Sad Sax", "Bard"),
    "ashe-lulu": ("Ashe Lulu", "Ashe"), "kaynarina": ("Kaynarina", "Kayn"),
    "jugg-karthus": ("Jugg Karthus", "Karthus"),
}
COMPS = {"BFSword": 0, "RecurveBow": 1, "NeedlesslyLargeRod": 2, "TearOfTheGoddess": 3,
         "ChainVest": 4, "NegatronCloak": 5, "GiantsBelt": 6, "SparringGloves": 7}
ITENS = ["Deathblade", "Giant Slayer", "Hextech Gunblade", "Spear of Shojin", "Edge of Night",
         "Bloodthirster", "Sterak's Gage", "Infinity Edge", "Red Buff", "Guinsoo's Rageblade",
         "Void Staff", "Titan's Resolve", "Kraken's Fury", "Nashor's Tooth", "Last Whisper",
         "Rabadon's Deathcap", "Archangel's Staff", "Crownguard", "Ionic Spark", "Morellonomicon",
         "Jeweled Gauntlet", "Blue Buff", "Protector's Vow", "Adaptive Helm", "Spirit Visage",
         "Hand of Justice", "Bramble Vest", "Gargoyle Stoneplate", "Sunfire Cape", "Steadfast Heart",
         "Dragon's Claw", "Evenshroud", "Quicksilver", "Warmog's Armor", "Striker's Flail",
         "Thief's Gloves"]
chave = lambda s: re.sub(r"[^a-z]", "", s.lower())
ITEM_POR_CHAVE = {chave(i): i for i in ITENS}


def item(nome):
    return ITEM_POR_CHAVE.get(chave(nome), re.sub(r"([a-z])([A-Z])", r"\1 \2", nome))


def unidades(txt):
    out = []
    for parte in re.findall(r"[^,\[]+(?:\[[^\]]*\])?", txt):
        parte = parte.strip(" ,")
        if not parte or parte == "-":
            continue
        m = re.match(r"(.+?)(?:\[(.*)\])?$", parte)
        nome, its = m.group(1).strip(), m.group(2)
        its = [item(x) for x in its.split("+")] if its else []
        its = [x for x in its if not re.search(r"Emblem|\d", x)]
        out.append([nome, its])
    return out


def academy():
    res = []
    for linha in open(os.path.join(DP, "comps_academy.txt"), encoding="utf-8"):
        m = re.match(r"([a-z0-9-]+)\|([SABC]): (.*)", linha.strip())
        if not m:
            continue
        slug, tier, resto = m.groups()
        nome, carry = ACADEMY_NOMES[slug]
        secoes = dict(re.match(r"(\w+) ?(.*)", s.strip()).groups() for s in resto.split(" | "))
        board = unidades(secoes.get("BOARD", ""))
        extra = []
        for k in ("LVL7", "LVL8", "LVL9", "LVL10"):
            extra += [[u[0], u[1]] for u in unidades(secoes.get(k, ""))]
        res.append({
            "n": nome, "t": tier, "c": carry, "url": f"https://tftacademy.com/tierlist/comps/set-19-{slug}",
            "u": board, "x": extra, "early": unidades(secoes.get("EARLY", "")),
            "prio": [COMPS[c] for c in secoes.get("PRIO", "").split("+") if c in COMPS],
            "flex": [u[0] for u in unidades(secoes.get("FLEX", ""))],
        })
    return res


def tiers(arquivo, marcador_secao=r"\[(.+)\]"):
    out, sec = {}, None
    for linha in open(os.path.join(DP, arquivo), encoding="utf-8"):
        linha = linha.strip()
        m = re.match(marcador_secao, linha)
        if m:
            sec = m.group(1)
            out[sec] = {}
            continue
        m = re.match(r"([SABCD]): (.*)", linha)
        if m and sec:
            out[sec][m.group(1)] = [x.strip() for x in m.group(2).split(";") if x.strip()]
    return out


def bis():
    out = {}
    for linha in open(os.path.join(DP, "bis_academy.txt"), encoding="utf-8"):
        if ":" in linha and not linha.startswith("fonte"):
            u, its = linha.split(":", 1)
            out[u.strip()] = [item(x.strip()) for x in its.split(",")]
    return out


def itens_tier():
    txt = open(os.path.join(DP, "items_tiers.txt"), encoding="utf-8").read()
    ac = {}
    for t, lista in re.findall(r"([SAB]): ([^|]+)", txt.split("\n")[0]):
        for x in lista.split(","):
            ac[item(x.strip())] = t
    mt = {}
    for nome, t, media in re.findall(r"([A-Za-z' ]+) ([SABCD]) (\d\.\d\d)", txt.split("\n")[1].split(":", 1)[1]):
        mt[item(nome.strip())] = [t, float(media)]
    return {"ac": ac, "mt": mt}


def sologesang():
    out = []
    for linha in open(os.path.join(DP, "sologesang_metatft.txt"), encoding="utf-8"):
        m = re.match(r"([SABCD]): (.*?) > (.*?) \| (.*?) \| (.*)", linha.strip())
        if m:
            out.append(list(m.groups()))
    return out


def unidades_mt():
    txt = open(os.path.join(DP, "units_metatft.txt"), encoding="utf-8").read().split("\n")[2]
    return {n.strip(): [t, float(a)] for n, t, a in re.findall(r"([^;]+?) ([SABCD]) (\d\.\d\d) [\d.]+", txt)}


def aug_desc():
    out = {}
    for f in sorted(os.listdir(DP)):
        if not f.startswith("augments_desc_"):
            continue
        for linha in open(os.path.join(DP, f), encoding="utf-8"):
            partes = linha.rstrip("\n").split("|", 3)
            if len(partes) == 4:
                id_, pt, en, desc = partes
                out[en] = [pt, desc, id_]
    return out


dados = {
    "academy": academy(),
    "augAc": tiers("augments_academy.txt"),
    "augMt": tiers("augments_metatft.txt"),
    "bis": bis(),
    "itens": itens_tier(),
    "solo": sologesang(),
    "unMt": unidades_mt(),
    "augDesc": aug_desc(),
}
html_path = os.path.join(PASTA, "site", "index.html")
html = open(html_path, encoding="utf-8").read()
novo = re.sub(r"/\*PROS\*/.*?/\*FIM\*/", lambda m: "/*PROS*/" + json.dumps(dados, ensure_ascii=False, separators=(",", ":")) + "/*FIM*/", html, flags=re.S)
open(html_path, "w", encoding="utf-8").write(novo)
print(f"{len(dados['academy'])} comps Academy, {sum(len(v) for s in dados['augAc'].values() for v in s.values())} augments Academy, "
      f"{len(dados['bis'])} BIS, {len(dados['solo'])} comps Sologesang, {len(dados['unMt'])} unidades MetaTFT")
