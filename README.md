# TFT Caminhos

Ferramenta de estudo de TFT. Você monta o board, os itens e as opções de augment, e a página mostra o que boards parecidos de Challenger/GM (BR, NA, KR, EUW) fizeram e onde terminaram.

**Site:** https://lucaspfeliciano.github.io/tft-caminhos/

## Como funciona

1. Todo dia às 04:17 (Brasília), o GitHub Actions roda `coletor.py`: busca as partidas ranqueadas recentes de Challenger e GM na API da Riot e guarda tudo num SQLite (persistido no cache do Actions, mantendo 30 dias).
2. `export.py` gera `dados.json` com os últimos 14 dias.
3. A página (`site/index.html`) e o `dados.json` são publicados no GitHub Pages.

Para rodar na hora: aba **Actions** → *Coletar partidas e publicar* → **Run workflow**.

## Configuração (uma vez só)

- **Secret:** Settings → Secrets and variables → Actions → New repository secret → nome `RIOT_API_KEY`.
- **Pages:** Settings → Pages → Source: **GitHub Actions**.

A chave de desenvolvedor da Riot expira em 24h. Para a coleta diária funcionar sem você mexer, use uma **Personal API Key** (developer.riotgames.com). Se a chave expirar, o site continua no ar com os dados anteriores e o GitHub avisa que o workflow falhou.

## Ajustes

No topo de `coletor.py`: `GRUPOS` (regiões), `TIERS` (adicione `"master"` para mais volume), `GUARDAR_DIAS`.

`stats.py` gera CSVs de estudo (augments, itens por unidade, comps) se você rodar localmente com um `tft.db`.

## Dados dos pros

`dados_pros/` guarda o que foi lido das tier lists (TFTLab, TFT Academy, MetaTFT). Depois de atualizar algum arquivo (por exemplo, num patch novo), rode `python build_pros.py`: ele injeta os dados no `site/index.html`. As comps da TFTLab ficam direto no `index.html` (constante `PRO`).
