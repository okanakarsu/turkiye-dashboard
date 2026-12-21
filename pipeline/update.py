"""Daily job: fetch, calculate, check, save. A source that fails keeps its last good data."""
import sys
import build, fetch
from config import RAW

failed, before = [], {}
for name, get in fetch.SOURCES.items():
    path = RAW/f'{name}.csv'; before[path] = path.read_bytes()
    try:
        new, old = get(), fetch.read(name)
        if len(new) < len(old) or set(new.columns) != set(old.columns):
            raise ValueError('fewer months or different series than before')
        new[old.columns].to_csv(path)
        print(f'{name}: latest {new.index[-1]:%Y-%m}')
    except Exception as e:
        failed.append(name); print(f'::error::{name}: {e}')
try:
    data = build.build()
    print('Published new data' if build.save(data) else 'No new data', data['latest'])
    if data['momentum']['waiting']:
        print(f"::warning::Add data/weights/cpi_{data['momentum']['waiting'][0]}.csv so the momentum index can continue")
except Exception as e:
    for path, text in before.items(): path.write_bytes(text)      # undo everything
    failed.append('calculation'); print(f'::error::calculation: {e}')
sys.exit(1 if failed else 0)
