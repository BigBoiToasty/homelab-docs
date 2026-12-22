#!/usr/bin/env bash
#
# verify-homelab.sh: prove the homelab works, one PASS/FAIL line per check. Read-only.
#
# Usage: sudo bash verify-homelab.sh [area ...] [--deep]
#   areas: certs nginx public containers gpu media photos backups alerts games network packages (default: all)
#   --deep also runs the slow checks (certbot renewal dry-run, ~30 s)
#
# Private values (the real domain) come from ~/.config/homelab-docs/verify.env, never from this repo.
# Each check is one line here; the why behind each lives in .claude/skills/verify-homelab/references/features/.

set -uo pipefail
ENV=${VERIFY_ENV:-$HOME/.config/homelab-docs/verify.env}
[[ -r $ENV ]] || { echo "verify: $ENV missing (needs DOMAIN=...)"; exit 2; }
# shellcheck source=/dev/null
. "$ENV"
: "${DOMAIN:?DOMAIN not set in $ENV}"
(( EUID == 0 )) || { echo "verify: run as root"; exit 2; }

deep=0; areas=()
AREAS="certs nginx public containers gpu media photos backups alerts games network packages"
for a in "$@"; do
  if [[ $a == --deep ]]; then deep=1
  elif [[ " $AREAS " == *" $a "* ]]; then areas+=("$a")
  else echo "verify: unknown area '$a' (areas: $AREAS)"; exit 2; fi  # a typo must not run zero checks and say PASS
done
want() { (( ${#areas[@]} == 0 )) || [[ " ${areas[*]} " == *" $1 "* ]]; }
fails=0; ran=0
# check <name> <expected regex> <command...>: PASS if the command's output matches
check() {
  local name=$1 expect=$2; shift 2
  local out; out=$(timeout 120 bash -c "$*" 2>&1 | tr '\n' ' ' | sed 's/ *$//')  # match the full output; only the display is shortened
  ran=$((ran + 1))
  if [[ $out =~ $expect ]]; then printf 'PASS  %-34s %s\n' "$name" "${out:0:80}"
  else printf 'FAIL  %-34s got: %s\n' "$name" "${out:0:150}"; fails=$((fails + 1)); fi
}
silenced() { grep -h '^container:' /etc/homelab-alerts/silence 2>/dev/null | cut -d: -f2 | paste -sd'|'; }
LIVE=/etc/letsencrypt/live/$DOMAIN

if want certs; then
  check "cert file valid > 20 days"     'will not expire' "openssl x509 -in $LIVE/fullchain.pem -noout -checkend $((20 * 86400))"
  check "nginx serves the cert on disk" '^same$' "a=\$(openssl x509 -in $LIVE/fullchain.pem -noout -fingerprint -sha256); b=\$(openssl s_client -connect 127.0.0.1:443 -servername monitor.$DOMAIN </dev/null 2>/dev/null | openssl x509 -noout -fingerprint -sha256); case \"\$a\" in *Fingerprint=*) ;; *) echo no-disk-fingerprint; exit;; esac; case \"\$b\" in *Fingerprint=*) ;; *) echo nginx-gave-no-cert; exit;; esac; [ \"\$a\" = \"\$b\" ] && echo same || echo different"
  check "renewal config + reload hook"  'renew_hook = docker exec nginx-proxy' "grep renew_hook /etc/letsencrypt/renewal/$DOMAIN.conf"
  check "renewal timer enabled"         '^enabled' "systemctl is-enabled snap.certbot.renew.timer"
  check "apt certbot can't come back"   'Candidate: \(none\)' "apt-cache policy certbot | grep Candidate"
  (( deep )) && check "renewal dry-run"  'all simulated renewals succeeded' "certbot renew --dry-run --no-random-sleep-on-renew"  # without it, non-interactive runs first sleep up to ~8 min (random) and hit the timeout
fi

if want nginx; then
  check "nginx config test" 'test is successful' "docker exec nginx-proxy nginx -t"
  for host in $(grep -ho 'server_name [^;]*' /root/docker/reverse-proxy/conf.d/*.conf | awk '{print $2}' | sort -u); do
    # no -k: the certificate must verify too
    check "site ${host%%.*}" '^(200|301|302|307|401|403)$' "curl -s -o /dev/null -w '%{http_code}' --max-time 15 --resolve $host:443:127.0.0.1 https://$host/"
  done
fi

if want public; then
  check "portfolio (Cloudflare Tunnel)" '^200$' "curl -s -o /dev/null -w '%{http_code}' --max-time 20 https://$DOMAIN/"
  check "Mush (Cloudflare Tunnel)"      '^200$' "curl -s -o /dev/null -w '%{http_code}' --max-time 20 https://mush.$DOMAIN/"
  check "cloudflared running"           '^active$' "systemctl is-active cloudflared"
fi

if want containers; then
  s=$(silenced); s=${s:-^$}
  # game mode stops these on purpose while a Wolf app runs (same rule as game-mode-auto)
  if docker ps --format '{{.Image}}' | grep -E '^ghcr\.io/games-on-whales/' | grep -qvE '^ghcr\.io/games-on-whales/(wolf|wolf-ui):'; then
    s="$s|$(sed -n 's/^APPS=(\(.*\)).*/\1/p' /usr/local/bin/game-mode | tr ' ' '|')"
  fi
  # Wolf's session containers (name ends in _<client id>) are left behind when a reboot stops them (exit 143); other exit codes still fail
  s="$s|$(docker ps -a --filter exited=143 --format '{{.Names}}' | grep -E '^Wolf[A-Za-z-]*_[0-9]+$' | paste -sd'|')"
  # "none found" only means something if docker actually answered
  check "docker answers (>= 20 running)"       '^ok [0-9]+$' "n=\$(docker ps -q | grep -cE '^[0-9a-f]{12}\$'); [ \$n -ge 20 ] && echo ok \$n || echo only \$n"
  D="docker info --format '{{.ServerVersion}}' | grep -qE '^[0-9]' || { echo docker-not-answering; exit; };"
  check "no stopped containers (unsilenced)"   '^none$' "$D docker ps -a --filter status=exited --format '{{.Names}}' | grep -vxE '$s' | paste -sd' ' | grep . || echo none"
  check "no unhealthy containers (unsilenced)" '^none$' "$D docker ps --filter health=unhealthy --format '{{.Names}}' | grep -vxE '$s' | paste -sd' ' | grep . || echo none"
  check "no restart loops"                     '^none$' "$D docker ps -q | xargs docker inspect -f '{{.Name}} {{.RestartCount}}' | awk 'NF!=2 || \$2!~/^[0-9]+\$/ {print \"bad:\" \$0; next} \$2>5{print}' | paste -sd' ' | grep . || echo none"
  # catches any service or timer added later, not just the ones named here
  check "no failed systemd units"              '^none$' "systemctl --version | grep -q '^systemd [0-9]' || { echo systemctl-not-answering; exit; }; systemctl list-units --failed --no-legend --plain | awk '{print \$1}' | paste -sd' ' | grep . || echo none"
fi

if want gpu; then
  check "nvidia-smi"                      'RTX' "nvidia-smi --query-gpu=name,driver_version --format=csv,noheader"
  check "driver built for running kernel" 'installed' "dkms status -k \$(uname -r) | grep nvidia"
  check "driver built for newest kernel"  'installed' "k=\$(ls /boot/vmlinuz-* | sed 's|.*vmlinuz-||' | sort -V | tail -1); dkms status -k \$k | grep nvidia"
  check "nouveau blacklisted in initramfs" 'blacklist-nouveau' "k=\$(ls /boot/vmlinuz-* | sed 's|.*vmlinuz-||' | sort -V | tail -1); lsinitramfs /boot/initrd.img-\$k | grep blacklist-nouveau"
  check "Ollama answers"                  'models' "curl -s --max-time 10 http://172.17.0.1:11434/api/tags"
  check "Wolf uses the GPU encoder"       'nvcodec' "docker logs wolf 2>&1 | grep 'Using h264 encoder' | tail -1"
fi

if want media; then
  check "Jellyfin health" '^Healthy$'      "curl -s --max-time 10 http://127.0.0.1:8096/health"
  for app in sonarr:8989 radarr:7878 prowlarr:9696 kavita:5000; do
    check "${app%%:*} answers" '^(200|301|302|401)$' "curl -s -o /dev/null -w '%{http_code}' --max-time 10 http://127.0.0.1:${app#*:}/"
  done
fi

if want photos; then
  check "Immich ping"            'pong' "curl -s --max-time 10 http://127.0.0.1:2283/api/server/ping"
  check "photo copy OK, < 26 h"  ' OK .*fresh' "l=/var/log/immich-photo-copy.log; tail -1 \$l; [ \$(( \$(date +%s) - \$(stat -c %Y \$l) )) -lt 93600 ] && echo fresh"
fi

if want backups; then
  check "app dumps < 26 h"       '^fresh' "[ -n \"\$(find /root/backups/app-dumps -mindepth 1 -maxdepth 1 -mmin -1560)\" ] && echo fresh || ls -t /root/backups/app-dumps | head -1"
  check "Terraria backup < 26 h" '^fresh' "[ -n \"\$(find /mnt/tank/backups/terraria -name '*.tar.gz' -mmin -1560)\" ] && echo fresh || echo stale"
  check "Terraria saved < 15 min" '^fresh' "[ -n \"\$(find /srv/games/terraria/Worlds/world1expert.wld -mmin -15)\" ] && echo fresh || echo stale"
  check "Terraria hourly < 70 min" '^fresh' "[ -n \"\$(find /mnt/tank/backups/terraria/hourly -name 'world1expert_*.wld' -mmin -70)\" ] && echo fresh || echo stale"
fi

if want alerts; then
  check "alerts timer active"     '^active$'  "systemctl is-active homelab-alerts.timer"
  check "alerts last run ok"      'success'   "systemctl show homelab-alerts.service -p Result"
  check "no unsilenced problems"  '^\{\}$|^\{ *\}$' "python3 /usr/local/bin/homelab-alerts.py --dry-run | python3 -c 'import sys,json,re; t=sys.stdin.read(); p=json.loads(re.search(r\"current problems: (\\{.*?\\})\\s*\\nsilenced\",t,re.S).group(1)); s=set(re.findall(r\"[\\w:./-]+\",t.split(\"silenced:\")[1])); print(json.dumps({k:v for k,v in p.items() if k not in s}))'"
fi

if want games; then
  check "Minecraft answers RCON"    'players online' "docker exec minecraft rcon-cli list"
  check "Terraria not looping"      '^[0-9]$|^[1-4][0-9]$' "docker inspect terraria -f '{{.RestartCount}}'"
  check "Playit agent running"      '^running$' "docker inspect playit -f '{{.State.Status}}'"
fi

if want network; then
  check "Tailscale up"              '^100\.' "tailscale ip -4"
  check "no VNC on all addresses"   '^none$' "ss -tlnH | grep -q ':22 ' || { echo ss-shows-no-sshd; exit; }; ss -tlnH | awk '\$4 ~ /^(0\\.0\\.0\\.0|\\[::\\]|\\*):59[0-9][0-9]\$/' | grep . || echo none"
  check "Samba has no guest access" '^none$' "testparm -s 2>/dev/null | grep -q '^\[global\]' || { echo testparm-gave-nothing; exit; }; testparm -s 2>/dev/null | grep -iE 'guest ok *= *yes|map to guest *= *bad' || echo none"
fi

if want packages; then
  check "auto-updates skip kernel + NVIDIA" 'linux-image.*nvidia|nvidia.*linux-image' "grep -h 'Package-Blacklist' /etc/apt/apt.conf.d/52homelab-unattended"
  check "protected list valid"      '== |hidden'  "python3 $(dirname "$(readlink -f "$0")")/find-junk.py 2>&1 | head -3"
  check "new containers/stacks covered" '^covered' "python3 $(dirname "$(readlink -f "$0")")/find-junk.py --coverage 2>&1"
fi

echo
(( ran )) || { echo "verify: no checks ran"; exit 2; }
(( fails )) && { echo "verify: $fails FAIL"; exit 1; } || echo "verify: all PASS"
