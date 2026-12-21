# Türkiye inflation dashboard

A web page with three parts, updated automatically from the central bank's EVDS service:

1. **Prices & expectations**: inflation by spending group; expectations of markets, firms and households.
2. **Demand & supply**: Akarsu & Aktuğ retail inflation decomposition.
3. **Shock momentum**: the ISM index, 120- and 60-month windows.

## Set up once

1. Create a **public** GitHub repository named `turkiye-dashboard` and upload everything in this folder. Then choose **Add file > Create new file**, name it `.github/workflows/update.yml`, and paste in the contents of the separate `update.yml` file. That file is the daily schedule.
2. Sign in at https://evds3.tcmb.gov.tr, open your profile and copy your API key.
3. In the repository: **Settings > Secrets and variables > Actions > New repository secret**. Name: `EVDS_API_KEY`. Value: the key. Never put the key in a file.
4. **Settings > Pages**: deploy from a branch, branch `main`, folder `/docs`.
5. **Actions > Update dashboard data > Run workflow**, to test it. A green tick means the data source works.
6. In Google Sites, open the Dashboard page: **Insert > Embed > By URL**, and paste `https://YOUR-NAME.github.io/turkiye-dashboard/`. Make the box full width and about 2000 pixels tall.

One part alone: add `?only=prices`, `?only=demand` or `?only=momentum` to the address.

## What happens every day

At 08:23 UTC (11:23 in Istanbul) GitHub downloads the series, recalculates, checks and saves. Nothing changes on days without new data. If one source fails, it keeps its last good data, the others still update, and the run is marked failed (GitHub emails you, depending on your notification settings).

## Once a year

- **Momentum index:** add `data/weights/cpi_2027.csv` (same columns as `cpi_2026.csv`) when TurkStat publishes the 2027 basket weights, normally with the January data. Until then the index stops at December and the page says so. This keeps the rule in the original `build_live_2026.py`: never assume new weights.
- **Demand & supply:** `data/weights/retail.csv` repeats the 2024 weights for 2025 and 2026, as in the original package, and later years carry the last row forward. Replace these when you have newer weights.

## Files

- `pipeline/ism_core.py`, `pipeline/fiyatreg_port.py`: the original calculation code, unchanged.
- `pipeline/fetch.py`, `build.py`, `update.py`: download, calculate, check and save.
- `data/history/`: ISM through 2025, frozen, from `output/actual_2025_weights`.
- `docs/`: the web page and its data.

On the data retrieved in December 2026, the results match `output/live_2026` and `python_check/expected_extended_*.csv` to rounding.
