# ANY GUY LEARNING TO CODE LOOKING AT THIS, PLEASE REMEMBER, WHAT YOU ARE LEARNING IS LOGIC AND HOW VARIABLES AND FUNCTIONS INTERACT WITH ONE ANOTHER. THIS WHOLE THING IS FULLY AI WRITTEN THOUGH.



# India Mandi Directory — `lolthexd.github.io/mandis`

A daily-refreshed static site + data worker for India's agricultural market yards:

- **Mandi directory** — every reporting Agmarknet market yard (4,179 yards across 36 states/UTs), live from `api.agmarknet.gov.in/v1/market-district-state`.
- **e-NAM directory** — 962 mandis parsed from the official e-NAM Directory (20 Jul 2021 PDF) with district, address, phone, commodity groups and commodities traded.
- **State-wise e-NAM filing** — PIB release PRID 2241414 (data as on 28 Feb 2026): integrated mandis, farmers, volume, value, fund release for 27 states/UTs.
- **Today's prices** — latest all-India daily mandi price snapshot (16k+ rows, 1,700+ markets, 250+ commodities) from data.gov.in's *Current Daily Price of Various Commodities from Various Markets (Mandi)* resource (Agmarknet feed). Also feeds the crop lists for the mandi directory.
- **Big watchlist** — every crop×market pair seen in the daily snapshot + directory is written to `watchlist_full.json` (~15,000+ pairs). A rotating slice (~60 oldest pairs/run) gets last-7-day prices from Agmarknet's public `market-price/lastweek` endpoint and is cached in `weekly.json`; `scripts/refresh_watchlist.py` can refresh in larger batches from a personal cron.
- **Tomato research** — AP monthly prices 2021–2026, AP tomato-belt district prices, May→June / May→July storage unit economics and scenario matrix.
- **Downloads** — daily-generated CSV files and a multi-sheet Excel workbook (`site/downloads/india_mandi_intelligence.xlsx`).

Site URL: **https://lolthexd.github.io/mandis/** (GitHub Pages project site from this repo).

## How the worker runs

`.github/workflows/update.yml`:

1. Runs daily at **01:45 UTC (07:15 IST)**, on `workflow_dispatch`, and on push to `main`.
2. `python scripts/update_data.py` pulls the open (captcha-free) Agmarknet endpoints, merges them with the bundled seeds, and writes:
   - `site/data/*.json` for the front-end
   - `site/downloads/*.csv` + `site/downloads/india_mandi_intelligence.xlsx`
3. Commits the refreshed data back to `main` with `[skip ci]` (so no deploy loop).
4. Uploads `site/` and deploys to GitHub Pages with `actions/deploy-pages`.

No secrets or API keys are needed — all endpoints are public. `GITHUB_TOKEN` with the workflow permissions handles commit + Pages deployment.

## One-time setup (after pushing to GitHub)

1. Create an **empty public repo** `lolthexd/mandis` on GitHub (no README/license, so the push isn't rejected).
2. Push this repo:
   ```bash
   git remote add origin git@github.com:loltheXD/mandis.git
   git push -u origin main
   ```
3. Repo **Settings → Pages → Build and deployment → Source: GitHub Actions**. (The workflow's `configure-pages` step also passes `enablement: true`, but the first setup may still need this clicked once in repo Settings; a failed run at "Configure Pages" means Pages is not enabled.)
4. Repo **Settings → Actions → General → Workflow permissions**: allow read/write (the workflow requests `contents: write`, `pages: write`, `id-token: write` explicitly).
5. Run the workflow once from the **Actions** tab (`Refresh mandi data and deploy Pages` → Run workflow) or wait for the next 07:15 IST run.
6. Site goes live at `https://lolthexd.github.io/mandis/`.

## Local run

```bash
pip install -r requirements.txt
python scripts/update_data.py                     # refreshes site/data + site/downloads (60 watchlist pairs)
python scripts/update_data.py --watchlist-limit 0 --watchlist-sleep 0.8   # everything (slow)
python scripts/update_data.py --export-dir ../mandi_directory   # also copies CSV/XLSX exports
python scripts/refresh_watchlist.py --limit 300 --sleep 0.6     # personal cron: refresh next 300 oldest pairs
python scripts/refresh_watchlist.py --limit 0 --min-age-hours 18  # personal cron: full refresh of stale pairs
python -m http.server 8080 --directory site       # preview http://localhost:8080/
```

## Data sources & caveats

| Source | Used for | Notes |
|---|---|---|
| `api.agmarknet.gov.in/v1/market-district-state` | All reporting market yards | Open, no captcha; live count each run |
| `api.agmarknet.gov.in/v1/daily-price-arrival/filters` | Commodity catalogue (609), date ranges | Open |
| `api.agmarknet.gov.in/v1/prices-and-arrivals/market-price/lastweek` | Weekly watchlist prices | Open; one call per crop–market pair |
| `api.agmarknet.gov.in/v1/price-trend/wholesale-prices-monthly` | Tomato state/district monthly series | Open; 3-month window per call, rate-limited |
| e-NAM Directory PDF, 20 Jul 2021 | 962 mandis + commodity lists | Static seed (`seed/enam_mandis_2021.csv`); no open e-NAM API; 38 rows lost in PDF table parsing |
| PIB PRID 2241414, PIB NoteId 158169 | State-wise e-NAM integration, farmers, trade | Static seed (`seed/enam_statewise_pib_feb2026.csv`), data as on 28 Feb 2026 |

- The Agmarknet **daily/monthly report POST endpoints and weekly price-trend API require a captcha token** — this worker does not bypass them and only uses open endpoints. Daily per-mandi arrivals are therefore not included; the weekly watchlist gives the latest 7 days for spotlight markets.
- Agmarknet "reporting yards" ≠ all regulated yards (state AMCs regulate more; e.g. AP has 324 yards/sub-yards vs ~220 reporting).
- e-NAM directory is a 2021 snapshot; live integrated counts are in the PIB filing (1,656 mandis, 23 states + 4 UTs, 1.80 cr farmers, ₹4.84 lakh crore cumulative trade).
- Tomato monthly prices are simple monthly averages of mandi modal prices (not volume-weighted); 2026 runs through November. Unit economics are indicative research, not investment advice.

## Layout

```
.github/workflows/update.yml   daily refresh + commit + Pages deploy
scripts/update_data.py         fetcher + JSON/CSV/XLSX builder (stdlib + openpyxl)
seed/                          static official snapshots (e-NAM 2021, PIB Feb 2026, tomato research CSVs)
site/index.html                single-page app
site/styles.css, site/app.js   vanilla JS front-end (no external CDN/build step)
site/data/                     generated JSON (markets, enam, states, weekly, tomato, meta)
site/downloads/                generated CSV + XLSX downloads
requirements.txt               openpyxl
```

- **Yard status accounting (31 Dec 2026):** all 4,179 yards covered — 3,596 with reported crops (33 flagged stale/dormant), 583 with no trade record in Agmarknet 2010–2026 marked dormant/closed; AP 220/220 have crops. Data in `seed/market_commodities_history.json`, `seed/market_commodities_resolved.json`, `site/data/market_status.json`.
