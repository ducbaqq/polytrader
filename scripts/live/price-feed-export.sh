#!/usr/bin/env bash
# Hourly: write the finished hours of the PolyBolt Chainlink capture as recorder-format raw files
# (price_feed_export.py) and copy them to the bucket's raw/ prefix, where `polydata sync` finds them like any
# recorder file. Copy only: nothing in the bucket is deleted or changed. Logs to journald.
# Env (from /opt/polytrader/.env): SPACES_BUCKET, SPACES_REGION, SPACES_KEY, SPACES_SECRET.
set -euo pipefail
OUT="${PRICE_FEED_RAW_DIR:-/opt/polytrader/live/price-feed-raw}"
export RCLONE_CONFIG_SPACES_TYPE=s3
export RCLONE_CONFIG_SPACES_PROVIDER=DigitalOcean
export RCLONE_CONFIG_SPACES_ACCESS_KEY_ID="$SPACES_KEY"
export RCLONE_CONFIG_SPACES_SECRET_ACCESS_KEY="$SPACES_SECRET"
export RCLONE_CONFIG_SPACES_ENDPOINT="${SPACES_REGION}.digitaloceanspaces.com"
export RCLONE_CONFIG_SPACES_ACL=private
export RCLONE_CONFIG=/dev/null
python3 "$(dirname "$0")/price_feed_export.py" --out "$OUT"
rclone copy "$OUT" "spaces:${SPACES_BUCKET}/raw" --include "rtds_price.polybolt.tsv.zst" --transfers 4 --s3-no-check-bucket -q
echo "[price-feed-export] ok: $(find "$OUT" -name '*.zst' | wc -l) hour files local"
