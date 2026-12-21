"""Turn the raw tables into docs/data.json. Uses the authors' own calculation code."""
import json
import numpy as np, pandas as pd
import ism_core as core
from config import HISTORY, OUT, RAW, SECTOR, WEIGHTS
from fiyatreg_port import decompose

GROUPS = ['Services', 'Energy', 'Food & Non-Alcoholic Beverages', 'Alcohol, Tobacco & Gold', 'Core Goods']
ym = lambda idx: [d.strftime('%Y-%m') for d in idx]
num = lambda s, n=4: [None if pd.isna(x) else round(float(x), n) for x in s]
raw = lambda n: pd.read_csv(RAW/f'{n}.csv', index_col='date', parse_dates=True)

def paper_group(code):          # copied from build_live_2026.py
    if code.startswith('01'): return 'Food & Non-Alcoholic Beverages'
    if code.startswith('02') or code == '13211': return 'Alcohol, Tobacco & Gold'
    if code in {'04411','04510','04521','04522','04541','04542','07221','07222','07223','07224'}: return 'Energy'
    if (code in {'03141','03142','04320','05330','05629','06229','06231','06310','06410','13131','13132','13301','13902','13909'}
        or code.startswith(('0723','0724','073','074','083','094','096','098','10','11','12'))): return 'Services'
    return 'Core Goods'

def prices(cpi, exp):
    rate = (cpi.pct_change(12, fill_method=None) * 100).loc['2015-01-01':]
    return {'months': ym(rate.index), 'rates': {c: num(rate[c], 2) for c in rate}}, \
           {'months': ym(exp.index), **{c: num(exp[c], 2) for c in exp}}

def momentum(items):
    """Published history through 2025, then the current basket with each year's own weights."""
    infl = core.compute_monthly_inflation(items)
    live = items.index[items.index.year >= 2026]
    years = [y for y in sorted(set(live.year)) if (WEIGHTS/f'cpi_{y}.csv').exists()]
    waiting = sorted(set(live.year) - set(years))
    dates = live[live.year.isin(years)]
    rows = []
    for d in dates:
        w = pd.read_csv(WEIGHTS/f'cpi_{d.year}.csv', dtype={'code': str}).set_index('code').weight
        if set(w.index) != set(items.columns):
            raise ValueError(f'cpi_{d.year}.csv does not cover the same categories as the price data')
        rows.append(w.reindex(items.columns) / w.sum())
    weights = pd.DataFrame(rows, index=dates)
    mapping = {g: [c for c in items.columns if paper_group(c) == g] for g in GROUPS}
    out = {}
    for window in (120, 60):
        res, _ = core.rolling_ar1_residuals(infl, window=window, min_obs=20)
        pos, neg = core.compute_momentum_signals(res, k=3)
        sp, sn = core.compute_weighted_shares(pos, neg, weights)
        now = pd.DataFrame({'ISM_INDEX': core.compute_ism_index(sp, sn), 'S_pos': sp, 'S_neg': sn})
        grp = core.compute_ism_by_group(res, weights, mapping, k=3)
        old = pd.read_csv(HISTORY/f'ism_{window}.csv', index_col='date', parse_dates=True)
        ogr = pd.read_csv(HISTORY/f'ism_groups_{window}.csv', index_col='date', parse_dates=True)
        full = pd.concat([old[now.columns].dropna(), now]); g = pd.concat([ogr, grp]).reindex(full.index)
        if not full.ISM_INDEX.between(-1, 1).all() or not np.allclose(full.ISM_INDEX, full.S_pos - full.S_neg):
            raise ValueError('ISM failed its range check')
        out[str(window)] = {'months': ym(full.index), 'ism': num(full.ISM_INDEX), 'pos': num(full.S_pos),
                            'neg': num(full.S_neg), 'groups': {k: num(g[k]) for k in GROUPS}}
    return {**out, 'break': '2026-01', 'waiting': waiting}

def supply_demand(retail):
    parts = []
    for s in SECTOR:
        v, t = retail[f'{s}_volume'], retail[f'{s}_turnover']
        parts.append(pd.DataFrame({'SEKTOR': s, 'p': retail.index.to_period('M'), 'Hacim': v.values, 'Fiyat': (t / v).values}))
    panel = pd.concat(parts, ignore_index=True)
    w = pd.read_csv(WEIGHTS/'retail.csv').pivot(index='Year', columns='SEKTOR', values='weight')
    last = int(w.index.max())
    for y in range(last + 1, retail.index[-1].year + 1): w.loc[y] = w.loc[last]    # carry forward
    out = {}
    for name, band in (('sign', 0.0), ('band', 0.1)):
        agg, _ = decompose(panel, w, band=band)
        idx = agg.index.to_timestamp()
        out[name] = {'months': ym(idx), 'dem': num(agg.DEMyearly, 3), 'sup': num(agg.SUPyearly, 3),
                     'amb': num(agg.AMGyearly, 3)}
    return out

def build():
    heat, exp = prices(raw('cpi_main'), raw('expectations'))
    data = {'prices': heat, 'expectations': exp, 'demand': supply_demand(raw('retail')), 'momentum': momentum(raw('cpi_items'))}
    data['latest'] = {'prices': heat['months'][-1], 'expectations': exp['months'][-1],
                      'demand': data['demand']['sign']['months'][-1], 'momentum': data['momentum']['120']['months'][-1]}
    return data

def save(data):
    """Write only when the numbers changed. Never replace newer data with older."""
    old = json.loads(OUT.read_text(encoding='utf8')) if OUT.exists() else {}
    for k, v in old.get('latest', {}).items():
        if data['latest'][k] < v: raise ValueError(f'{k} would go back from {v} to {data["latest"][k]}')
    if {k: v for k, v in old.items() if k != 'updated'} == data: return False
    data = {'updated': pd.Timestamp.now(tz='UTC').strftime('%Y-%m-%d'), **data}
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf8')
    return True

if __name__ == '__main__':
    d = build(); print('changed' if save(d) else 'no change', d['latest'])
