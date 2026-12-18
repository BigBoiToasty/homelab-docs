#!/usr/bin/env bash
# leak-check.sh — block commits that would publish secrets or personal data.
#
# This repo is public. Run as git hooks (see scripts/README.md):
#   leak-check.sh              check lines added in the staged diff (pre-commit)
#   leak-check.sh --msg FILE   check a commit message (commit-msg)
#   leak-check.sh --all        check every tracked file (manual audit)
#   leak-check.sh --self-test  prove the rules catch what they should
#
# Your own identifiers (name, domain, e-mail, addresses, phone) live OUTSIDE
# the repo, one Perl regex per line (case-insensitive, # comments):
#   ${HOMELAB_PRIVATE_PATTERNS:-~/.config/homelab-docs/private-patterns}
# If that file is missing the check fails closed.
# Findings print file:line and rule name only, never the matched value.
set -euo pipefail

PRIVATE_FILE=${HOMELAB_PRIVATE_PATTERNS:-$HOME/.config/homelab-docs/private-patterns}

read -r -d '' CHECK_PL <<'PERL' || true
use strict; use warnings;
my @private;
open(my $pf, '<', $ENV{PRIVATE_FILE}) or die "cannot read private patterns: $ENV{PRIVATE_FILE}\n";
while (<$pf>) { chomp; s/^\s+|\s+$//g; next if $_ eq '' || /^#/; push @private, qr/$_/i; }
close $pf;
die "private patterns file has no patterns: $ENV{PRIVATE_FILE}\n" unless @private;

# Values that are obviously placeholders, not real secrets.
my $placeholder = qr/^(?:<[^>]*>?|\$\{?\w+\}?|x+|\*+|\.\.\.|\[REDACTED[^\]]*\]?|changeme|example\w*|none|null|true|false|required|your[_-]?\w*)$/i;

my @rules = (
  [ 'private-key block', qr/-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----/ ],
  [ 'known API key format', qr/\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|glpat-[\w-]{20,}|sk-(?:ant-)?[A-Za-z0-9_-]{20,}|[rs]k_live_[A-Za-z0-9]{16,}|xox[abposr]-[\w-]{10,}|AKIA[0-9A-Z]{16}|tskey-[\w-]{10,}|AIza[\w-]{30,}|ya29\.[\w-]{20,})/ ],
  [ 'webhook URL', qr{(?:discord(?:app)?\.com/api/webhooks/\d+/[\w-]+|hooks\.slack\.com/services/[\w/]+)}i ],
  [ 'JWT', qr/\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*/ ],
  [ 'credentials in URL', qr{\b[a-z][a-z0-9+.-]*://(?!user:pass)[^\s/:@<>`'"]+:[^\s/@<>`'"]+@}i ],
  [ 'long random string', qr/(?<![\w\/.:+=-])(?=[A-Za-z0-9+\/_-]*[0-9])(?=[A-Za-z0-9+\/_-]*[a-z])(?=[A-Za-z0-9+\/_-]*[A-Z])(?=[A-Za-z0-9+\/_-]*[A-Za-z0-9+]{12})[A-Za-z0-9+\/_-]{32,}={0,2}(?![\w\/.-])/ ],
  [ 'e-mail address', qr/\b[\w.+-]+@(?!example\.(?:com|org|net)\b)(?!users\.noreply\.github\.com\b)[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b/ ],
  [ 'LAN IP (10.x / 192.168.x)', qr/(?<![\d.])(?:10\.\d{1,3}|192\.168)\.\d{1,3}\.\d{1,3}(?![\d.])/ ],
  [ 'Tailscale IP', qr/(?<![\d.])100\.(?!100\.100\.100(?![\d.]))(?!64\.0\.0(?![\d.]))(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}(?![\d.])/ ],
  [ 'public IPv6', qr/(?<![\w:])(?!2001:db8)[23][0-9a-f]{3}(?::[0-9a-f]{0,4}){2,7}(?![\w:])/i ],
  [ 'MAC address', qr/(?<![\w:-])(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}(?![\w:-])/i ],
  [ 'tailnet name', qr/(?<![<\w-])[\w-]+\.ts\.net\b/i ],
  [ 'phone number', qr/(?<![\w.])(?:\+?1[ .-]?)?\(?[2-9]\d{2}\)?[ .-]\d{3}[ .-]\d{4}(?![\w.])/ ],
  [ 'SSN-like number', qr/(?<![\w-])\d{3}-\d{2}-\d{4}(?![\w-])/ ],
  [ 'card-like number', qr/(?<![\d-])(?:\d{4}[ -]){3}\d{4}(?![\d-])/ ],
);
# shortcut: all-letter values under 12 chars are skipped (prose like "token: only"); a short all-letter password slips through, so add it to private-patterns.
# A real key has a 12+ char run without - _ or /; hyphenated names (owner/Model-35B-A3B-GGUF) do not.
my $assign_re = qr/\b[\w.-]*(?:password|passwd|passphrase|secret|token|api[_-]?key|apikey|access[_-]?key|private[_-]?key|auth[_-]?key|client[_-]?secret)[\w.-]*["']?[ \t]*[:=][ \t]*["'`]?([^\s"'`,;)|]+)/i;

my $hits = 0;
while (my $rec = <STDIN>) {
  chomp $rec;
  my ($file, $line, $text) = split /\t/, $rec, 3;
  next unless defined $text;
  my @found;
  for my $re (@private) { if ($text =~ $re) { push @found, 'personal identifier (private-patterns)'; last } }
  for my $r (@rules) { push @found, $r->[0] if $text =~ $r->[1] }
  while ($text =~ /$assign_re/g) { my $v = $1; push @found, 'secret value assigned' unless $v =~ $placeholder || $v =~ /^-/ || ($v !~ /\d/ && length($v) < 12) }
  next unless @found;
  my %seen; @found = grep { !$seen{$_}++ } @found;
  print STDERR "  $file:$line  [", join(', ', @found), "]\n";
  $hits++;
}
exit($hits ? 1 : 0);
PERL

run_check() { PRIVATE_FILE=$PRIVATE_FILE perl -e "$CHECK_PL"; }

blocked_names() {  # staged file names that should never be committed
  git diff --cached --name-only --diff-filter=ACMR \
    | grep -E '(^|/)(\.env(\..*)?|secrets/.*|.*\.(key|pem|p12|pfx|kdbx|ovpn)|id_(rsa|ed25519|ecdsa)(\.pub)?|audit(-.*)?\.md|.*\.audit\.md|audits/.*)$' || true
}

staged_lines() {  # file<TAB>line<TAB>text for every added line
  git diff --cached -U0 --no-color --no-ext-diff --diff-filter=ACMR | perl -ne '
    if (/^diff --git /) { $h = 0; next }
    if (!$h) { $f = $1 if m{^\+\+\+ b/(.*)}; $h = 1 if /^@@/; }
    if (/^@@ -\S+ \+(\d+)/) { $n = $1; $h = 1; next }
    next unless $h;
    if (/^\+(.*)/) { print "$f\t$n\t$1\n"; $n++ }'
}

fail() {
  printf '\n%s\n' "$1" >&2
  printf '%s\n' 'Fix or mask the value (e.g. <YOUR_SECRET>, 192.168.x.x, example.com), then commit again.' \
    'Only if you are sure it is a false positive: git commit --no-verify' >&2
  exit 1
}

case "${1:-}" in
  --self-test)
    t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
    printf 'hunter[0-9]name\n' > "$t/p"
    # Samples are assembled from pieces so this file never contains them literally.
    bad=( "db_pass""word = s3cretValue" "-----BEGIN RSA PRIV""ATE KEY-----" "ghp""_abcdefghijklmnopqrstuvwxyz0123" \
          "https://discord.com/api/web""hooks/123/abcDEF" "mail me at joe@""gmail.com" "lan 10.0.""4.20" "box 192.16""8.1.7" \
          "ts 100.10""1.2.3" "me.tail1234.ts"".net" "call 555-""867-5309" "postgres://u:p""w@db" "hunter""2name" \
          "mac aa:bb:cc:""dd:ee:ff" "v6 26""00:1700:abcd:1::5" "tok Zq8xLw3Pk9""Rt2VbN7mYc-4HsJ6dGfQ1aEo" )
    good=( 'password=<YOUR_SECRET>' 'LAN 192.168.x.x' 'gateway 172.17.0.1:5678' 'dns 100.100.100.100' \
           'https://n8n.example.com' '<vm>.<tailnet>.ts.net' 'POSTGRES_PASSWORD=x' 'image 17.6.1.136' \
           'token required' 'RCON password-protected' 'sha256:deadbeefdeadbeefdeadbeefdeadbeefdeadbeef' \
           'huihui-ai/Huihui-gemma-4-12B-it-qat-q4_0-unquantized-abliterated-GGUF' )
    fails=0
    for s in "${bad[@]}";  do printf 't\t1\t%s\n' "$s" | PRIVATE_FILE=$t/p perl -e "$CHECK_PL" 2>/dev/null && { echo "MISSED: $s"; fails=1; }; done
    for s in "${good[@]}"; do printf 't\t1\t%s\n' "$s" | PRIVATE_FILE=$t/p perl -e "$CHECK_PL" 2>/dev/null || { echo "FALSE POSITIVE: $s"; fails=1; }; done
    [ $fails = 0 ] && echo "self-test ok (${#bad[@]} caught, ${#good[@]} allowed)"
    exit $fails ;;
esac

[ -r "$PRIVATE_FILE" ] || fail "leak-check: private patterns file missing: $PRIVATE_FILE (fails closed)."

case "${1:-}" in
  --msg)
    grep -vn '^#' "$2" | sed 's/:/\t/' | sed 's/^/commit-message\t/' | run_check \
      || fail "leak-check: the commit message contains something private." ;;
  --all)
    git grep -nI -e '' | sed 's/:/\t/; s/:/\t/' | run_check \
      || fail "leak-check: tracked files contain something private." ;;
  "")
    names=$(blocked_names)
    [ -z "$names" ] || { printf '  %s\n' $names >&2; fail "leak-check: these files must never be committed."; }
    staged_lines | run_check || fail "leak-check: staged changes contain something private." ;;
  *) echo "usage: $0 [--msg FILE | --all | --self-test]" >&2; exit 2 ;;
esac
