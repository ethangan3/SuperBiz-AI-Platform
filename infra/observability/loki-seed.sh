#!/bin/sh
set -eu

LOKI_URL="${LOKI_URL:-http://loki:3100}"

while true; do
  now="$(date +%s)000000000"
  curl -sS -X POST "${LOKI_URL}/loki/api/v1/push" \
    -H "Content-Type: application/json" \
    --data-raw "{\"streams\":[{\"stream\":{\"cluster\":\"local\",\"namespace\":\"default\",\"service\":\"payment-api\",\"level\":\"ERROR\",\"job\":\"superbiz-seed\"},\"values\":[[\"${now}\",\"ERROR Checkout request failed: upstream inventory timeout after 3000ms trace_id=pay-9132\"]]},{\"stream\":{\"cluster\":\"local\",\"namespace\":\"default\",\"service\":\"payment-api\",\"level\":\"WARN\",\"job\":\"superbiz-seed\"},\"values\":[[\"${now}\",\"WARN CPU throttling detected on pod payment-api-local throttled_periods=73 trace_id=pay-8841\"]]},{\"stream\":{\"cluster\":\"local\",\"namespace\":\"default\",\"service\":\"order-worker\",\"level\":\"WARN\",\"job\":\"superbiz-seed\"},\"values\":[[\"${now}\",\"WARN Queue backlog above threshold lag=1260 messages trace_id=ord-2107\"]]}]}"
  sleep 15
done
