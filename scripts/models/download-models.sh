#!/usr/bin/env bash
# Download the GGUF models in models.tsv to /mnt/tank/models and verify each one. Never runs a model.
# Each file is pinned to a repo commit and its sha256; a file that fails a check goes to quarantine/.
# Safe to re-run: finished files are skipped, partial ones resume. --verify re-hashes finished files.
# Usage: download-models.sh [--verify] [tier...]   (tiers: server desktop archive; default all)
set -uo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
MANIFEST=${MANIFEST:-$HERE/models.tsv}
DEST=${MODELS_DIR:-/mnt/tank/models}
VERIFY=0
[ "${1:-}" = --verify ] && { VERIFY=1; shift; }
TIERS=" ${*:-server desktop archive} "
mkdir -p "$DEST/quarantine"
LOG="$DEST/download.log"
log() { echo "$(date '+%F %T') $*" | tee -a "$LOG"; }

# Disk space: everything still missing, plus 50 GB to spare.
need=0
while IFS=$'\t' read -r tier repo commit path bytes sha; do
  [[ $tier == \#* || $TIERS != *" $tier "* ]] && continue
  [ -f "$DEST/${repo/\//__}/$path" ] || need=$((need + bytes))
done < "$MANIFEST"
avail=$(( $(df --output=avail -B1 "$DEST" | tail -1) ))
if (( need + 50*1000**3 > avail )); then
  log "STOP: need $((need/1000**3)) GB + 50 GB spare, only $((avail/1000**3)) GB free"; exit 1
fi
log "start: $((need/1000**3)) GB to download, $((avail/1000**3)) GB free"

fail=0
while IFS=$'\t' read -r tier repo commit path bytes sha; do
  [[ $tier == \#* || $TIERS != *" $tier "* ]] && continue
  dir="$DEST/${repo/\//__}"
  file="$dir/$path"
  mkdir -p "$(dirname "$file")"

  # Model card, license and where it came from, once per repo.
  if [ ! -f "$dir/SOURCE.txt" ]; then
    printf 'repo: https://huggingface.co/%s\ncommit: %s\ntier: %s\n' "$repo" "$commit" "$tier" > "$dir/SOURCE.txt"
    for meta in README.md LICENSE; do
      curl -sfL "https://huggingface.co/$repo/resolve/$commit/$meta" -o "$dir/$meta" || rm -f "$dir/$meta"
    done
  fi

  if [ -f "$file" ] && (( ! VERIFY )); then
    log "skip (done): $repo/$path"; continue
  fi
  if [ ! -f "$file" ] && [ "$(stat -c %s "$file.part" 2>/dev/null)" != "$bytes" ]; then
    log "download: $repo/$path ($((bytes/1000**3)) GB)"
    if ! curl -fL --retry 20 --retry-delay 30 --retry-all-errors -C - -s -S \
         "https://huggingface.co/$repo/resolve/$commit/$path" -o "$file.part"; then
      log "FAIL download (re-run to resume): $repo/$path"; fail=1; continue
    fi
  elif [ -f "$file" ]; then
    mv "$file" "$file.part"
  fi

  got=$(stat -c %s "$file.part")
  reason=""
  if [ "$got" != "$bytes" ]; then
    reason="size $got, expected $bytes"
  elif [ "$(sha256sum "$file.part" | cut -d' ' -f1)" != "$sha" ]; then
    reason="sha256 mismatch"
  elif ! out=$(python3 -I "$HERE/check-gguf.py" "$file.part"); then
    reason="GGUF check: ${out#*: }"
  fi
  if [ -n "$reason" ]; then
    mv "$file.part" "$DEST/quarantine/$(basename "$path").$(date +%s)"
    log "QUARANTINED $repo/$path: $reason"; fail=1; continue
  fi
  mv "$file.part" "$file"
  log "verified: $repo/$path ${out#*: }"
done < "$MANIFEST"

log "finished: $( ((fail)) && echo 'with failures, see above' || echo 'all files verified')"
exit $fail
