"""Download from EVDS. The key is read from EVDS_API_KEY and sent only as a header."""
import json, os, re, time, urllib.error, urllib.request
import pandas as pd
from config import API, EXPECT, MAIN, RAW, RETAIL

LIMIT = 1000          # EVDS observations per request

def month(text):
    """EVDS writes monthly dates as 2026-1; accept day-first forms too."""
    p = [int(x) for x in re.split(r'[-./]', str(text).strip())]
    y = next(x for x in p if x > 1000)
    m = p[1] if p[0] == y or len(p) == 3 else p[0]
    return pd.Timestamp(y, m, 1)

def request(codes, start, end):
    key = os.environ.get('EVDS_API_KEY', '').strip()
    if not key:
        raise RuntimeError('EVDS_API_KEY is not set')
    url = f"{API}series={'-'.join(codes)}&startDate={start:%d-%m-%Y}&endDate={end:%d-%m-%Y}&type=json"
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={'key': key, 'User-Agent': 'turkiye-dashboard'})
            body = urllib.request.urlopen(req, timeout=60).read().decode('utf-8')
            if not body.lstrip().startswith('{'):
                raise RuntimeError('EVDS returned a web page instead of data; the service address may have changed')
            return json.loads(body)['items']
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise RuntimeError(f'EVDS refused the request ({e.code}); check the API key') from None
            error = e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            error = e
        time.sleep(5 * 2 ** attempt)
    raise RuntimeError(f'EVDS did not answer: {error}')

def series(codes, start, end=None):
    """codes: {column: EVDS code}. Returns a monthly table, one column each."""
    start, end = pd.Timestamp(start), pd.Timestamp(end or pd.Timestamp.today().normalize())
    months = (end.year - start.year) * 12 + end.month - start.month + 1
    size = max(1, min(25, LIMIT // months))
    names, parts = list(codes), []
    for i in range(0, len(names), size):
        chunk = names[i:i + size]
        items = request([codes[n] for n in chunk], start, end)
        frame = pd.DataFrame({n: {month(r['Tarih']): r.get(codes[n].replace('.', '_')) for r in items} for n in chunk})
        missing = [n for n in chunk if pd.to_numeric(frame[n], errors='coerce').notna().sum() == 0]
        if missing:
            raise RuntimeError(f'No data for {missing}; the series codes may have changed')
        parts.append(frame.apply(pd.to_numeric, errors='coerce'))
        time.sleep(1)
    out = pd.concat(parts, axis=1).sort_index()
    out.index.name = 'date'
    return out

def read(name):
    return pd.read_csv(RAW/f'{name}.csv', index_col='date', parse_dates=True)

def complete(frame):
    """Drop trailing months that are only partly released."""
    while len(frame) and frame.iloc[-1].isna().any():
        frame = frame.iloc[:-1]
    return frame

def extend(name, codes, first):
    """CPI indices: add new months; download all history again if old values moved."""
    old = read(name)
    new = series(codes, old.index[-1] - pd.DateOffset(months=13))
    both = old.index.intersection(new.index)
    a, b = old.loc[both, new.columns], new.loc[both]
    same = ((a - b).abs() <= 1e-5 * b.abs()) | (a.isna() & b.isna())
    if not same.all().all():
        print(f'{name}: published history changed, downloading it all again')
        return complete(series(codes, first))
    return complete(pd.concat([old, new.loc[new.index > old.index[-1], old.columns]]))

def cpi_main(): return extend('cpi_main', MAIN, '2014-01-01')
def cpi_items():
    cols = pd.read_csv(RAW/'cpi_items.csv', nrows=0).columns[1:]
    return extend('cpi_items', {c: f'TP.TUKFIY2025.{c}' for c in cols}, '2005-01-01')
def expectations(): return series(EXPECT, '2015-01-01').dropna(how='all')
def retail(): return complete(series(RETAIL, '2010-01-01'))   # seasonal adjustment revises all months

SOURCES = {'cpi_main': cpi_main, 'cpi_items': cpi_items, 'expectations': expectations, 'retail': retail}
