#!/bin/sh
set -eu
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$ROOT"
EXPECTED='1004ea8ea6d7b038ca66810c3e8573b4e1f9711184a988b157fc4f571a82db21'
ACTUAL="$(sha256sum user_data/strategies/PhoenixPrecisionV7_B.py | awk '{print $1}')"
[ "$ACTUAL" = "$EXPECTED" ] || { echo "Strategy SHA mismatch: $ACTUAL" >&2; exit 1; }
python3 - <<'PY'
import json
from pathlib import Path
profiles={'active_15':15,'backtest_3':3,'backtest_10':10,'backtest_8':8}
for name,count in profiles.items():
    cfg=json.loads((Path('user_data/profiles')/f'{name}.json').read_text())
    pairs=cfg['exchange']['pair_whitelist']
    assert len(pairs)==count and len(set(pairs))==count, (name,len(pairs))
    assert cfg['dry_run'] is True
    assert cfg['trading_mode']=='futures' and cfg['margin_mode']=='isolated'
    assert cfg['timeframe']=='5m' and cfg['max_open_trades']==3
    assert cfg['dry_run_wallet']==1000 and cfg['fee']==0.0005
    assert cfg['strategy']=='PhoenixPrecisionV7_B'
    assert cfg['pairlists']==[{'method':'StaticPairList'}]
    assert cfg['exchange']['name']=='bybit'
    assert cfg['exchange']['enable_ws']=={'ohlcv': True, 'orderbook': True}
    assert cfg['entry_pricing']['use_order_book'] is True
    assert cfg['exit_pricing']['use_order_book'] is True
    assert cfg['exchange']['ccxt_config']['enableRateLimit'] is True
    assert cfg['exchange']['ccxt_async_config']['enableRateLimit'] is True
    print(f'{name}: Bybit JSON OK, {count} pairs, DRY RUN, futures/isolated, 5m, max-open=3')
assert json.loads(Path('user_data/config.json').read_text()) == json.loads(Path('user_data/profiles/active_15.json').read_text())
print('config.json matches active_15')
PY
python3 -m py_compile user_data/strategies/PhoenixPrecisionV7_B.py
rm -rf user_data/strategies/__pycache__
sh -n render-entrypoint.sh
sh -n scripts/verify-package.sh
python3 -m py_compile render-monitor.py
rm -rf __pycache__
printf '%s\n' 'PASS: strategy hash, profile JSON/invariants, Python syntax, shell syntax, memory monitor syntax.'
