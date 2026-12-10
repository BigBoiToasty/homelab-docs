#!/usr/bin/env bash
# Stop hook: quick homelab checks after each Claude reply. Silent when all pass.
# A NEW failure makes Claude keep working once (fix or report it); a failure already
# reported is only shown to the user, so something Claude can't fix (expired VPN) never loops.
input=$(cat)
[ "$(jq -r '.stop_hook_active // false' <<<"$input")" = true ] && exit 0
dir=$(cd "$(dirname "$0")/../.." && pwd)
state=/root/.cache/homelab-verify-stop.last
out=$("$dir/scripts/verify-homelab.sh" containers network 2>&1)
fails=$(grep '^FAIL' <<<"$out")
[ -z "$(grep '^verify:' <<<"$out")" ] && fails="FAIL  verify-homelab.sh did not finish: $(tail -1 <<<"$out")"
cov=$(python3 "$dir/scripts/find-junk.py" --coverage 2>&1) || fails+=$'\n'"FAIL  coverage: $cov"
fails=$(sed '/^$/d' <<<"$fails")
if [ -z "$fails" ]; then rm -f "$state"; exit 0; fi
if [ "$fails" = "$(cat "$state" 2>/dev/null)" ]; then
  jq -n --arg m "verify-homelab still failing (already reported):"$'\n'"$fails" '{systemMessage: $m}'
else
  printf '%s' "$fails" > "$state"
  jq -n --arg r "verify-homelab found new failures after this reply. Fix them if your change caused them, otherwise tell the owner:"$'\n'"$fails" '{decision: "block", reason: $r}'
fi
