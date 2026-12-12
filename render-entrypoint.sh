#!/bin/sh
set -eu
log() { printf '%s %s\n' '[freqtrade-render]' "$*"; }
fail() { log "ERROR: $*"; exit 1; }
PROFILE="${PAIR_PROFILE:-active_15}"
case "$PROFILE" in active_15|backtest_3|backtest_10|backtest_8) ;; *) fail "Unknown PAIR_PROFILE '$PROFILE'." ;; esac
CONFIG="/freqtrade/user_data/profiles/${PROFILE}.json"
STRATEGY_DIR="/freqtrade/user_data/strategies"
[ -r "$CONFIG" ] || fail "Configuration file not found: $CONFIG"
for name in FREQTRADE_API_USERNAME FREQTRADE_API_PASSWORD FREQTRADE_JWT_SECRET FREQTRADE_WS_TOKEN; do
  eval "value=\${$name:-}"
  [ -n "$value" ] || fail "Missing $name. Add it in Render > Environment before starting."
done
PORT="${PORT:-10000}"
case "$PORT" in ''|*[!0-9]*) fail 'PORT must be numeric.' ;; esac
[ "$PORT" -ge 1 ] && [ "$PORT" -le 65535 ] || fail 'PORT must be 1-65535.'
export FREQTRADE__DRY_RUN=true
export FREQTRADE__API_SERVER__ENABLED=true
export FREQTRADE__API_SERVER__LISTEN_IP_ADDRESS=127.0.0.1
export FREQTRADE_INTERNAL_PORT=10001
export FREQTRADE__API_SERVER__LISTEN_PORT="$FREQTRADE_INTERNAL_PORT"
export FREQTRADE__API_SERVER__USERNAME="$FREQTRADE_API_USERNAME"
export FREQTRADE__API_SERVER__PASSWORD="$FREQTRADE_API_PASSWORD"
export FREQTRADE__API_SERVER__JWT_SECRET_KEY="$FREQTRADE_JWT_SECRET"
export FREQTRADE__API_SERVER__WS_TOKEN="$FREQTRADE_WS_TOKEN"
export FREQTRADE__DB_URL="${FREQTRADE__DB_URL:-sqlite:////var/data/tradesv3.dryrun.sqlite}"
# Bybit credentials are optional for public-market-data dry-run.
# Freqtrade removes exchange credentials automatically while dry_run=true.
if [ -n "${BYBIT_API_KEY:-}" ]; then export FREQTRADE__EXCHANGE__KEY="$BYBIT_API_KEY"; fi
if [ -n "${BYBIT_API_SECRET:-}" ]; then export FREQTRADE__EXCHANGE__SECRET="$BYBIT_API_SECRET"; fi
[ -d /var/data ] || fail 'Persistent disk mount /var/data is missing.'
[ -w /var/data ] || fail 'Persistent disk /var/data is not writable.'
python3 - "$CONFIG" "$PROFILE" <<'PY'
import json, sys
path, profile = sys.argv[1:]
with open(path, encoding='utf-8') as f: cfg=json.load(f)
if cfg.get('dry_run') is not True: raise SystemExit('dry_run is not true; refusing to start')
if cfg.get('trading_mode')!='futures' or cfg.get('margin_mode')!='isolated': raise SystemExit('Expected futures / isolated')
if cfg.get('exchange',{}).get('name')!='bybit': raise SystemExit('Expected Bybit exchange')
if cfg.get('max_open_trades')!=3 or cfg.get('timeframe')!='5m': raise SystemExit('Expected max_open_trades=3 and timeframe=5m')
if cfg.get('strategy')!='PhoenixPrecisionV7_B': raise SystemExit('Unexpected strategy')
pairs=cfg.get('exchange',{}).get('pair_whitelist',[])
if not pairs or len(pairs)!=len(set(pairs)): raise SystemExit('Empty or duplicate whitelist')
print(f'Profile {profile}: Bybit linear futures; {len(pairs)} static pairs; DRY RUN; 3 max trades; 5m')
PY
log "Validating Freqtrade config for profile $PROFILE."
freqtrade show-config --config "$CONFIG" --print-json >/dev/null
python3 - "$STRATEGY_DIR" <<'PY'
import sys
sys.path.insert(0,sys.argv[1])
from PhoenixPrecisionV7_B import PhoenixPrecisionV7_B
assert PhoenixPrecisionV7_B.__name__=='PhoenixPrecisionV7_B'
print('Strategy import preflight: OK')
PY
log "Starting Freqtrade trade process in DRY RUN on BYBIT USDT perpetual futures with profile $PROFILE on API port $PORT."
exec python3 /freqtrade/render-monitor.py -- freqtrade trade --config "$CONFIG" --strategy PhoenixPrecisionV7_B --strategy-path "$STRATEGY_DIR"
