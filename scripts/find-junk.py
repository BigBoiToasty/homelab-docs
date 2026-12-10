#!/usr/bin/env python3
"""find-junk.py: find leftovers on the homelab VM and say how sure we are that each one is junk.

It never deletes anything. It prints a report, and with --plan FILE writes the removal commands
for the SAFE and LIKELY items, every line commented out, for the owner to review and run.

Tiers:
  SAFE    known rebuildable things (caches, dangling images, disabled snap revisions)
  LIKELY  backup copies (*.bak, *.old, ...) older than 30 days whose original still exists,
          not referenced anywhere, outside protected paths, and old kernels
  CHECK   found and apparently unused, but nobody can say what it is: ask the owner
  DANGER  must not be removed the obvious way (e.g. a package purge that deletes live folders)
  KEEP    protected (/etc/homelab/protected-paths), mounted into a container, or referenced
          by compose, systemd, cron, scripts or the docs

Usage: find-junk.py [--plan FILE] [--keep] [--self-test] [--coverage]
  --coverage: say whether new containers/compose stacks are covered by the lists (used by verify-homelab)
"""
import glob, json, os, re, shlex, subprocess, sys, tempfile, time

PROTECTED_FILE = os.environ.get("HOMELAB_PROTECTED", "/etc/homelab/protected-paths")
DOCS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOW = time.time()
DAY = 86400
CTRL = re.compile(r"[\x00-\x1f\x7f]")
BACKUP_RE = re.compile(r"(\.(bak|old|orig|save|backup)([-._].*)?$|\.before[-.].*$|~$|\.tmp\.[\w.]+$)")
APP_PARENTS = ["/root", "/home/*", "/docker", "/docker/*", "/root/docker", "/root/docker/*", "/opt", "/srv"]
WALK_ROOTS = ["/root", "/home", "/docker", "/srv", "/opt", "/etc", "/usr/local", "/var/tmp", "/tmp"]
CODE_EXT = (".sh", ".py", ".mjs", ".js", ".ts", ".json", ".yml", ".yaml", ".toml", ".conf", ".env", ".ini", ".service", ".timer", ".ps1")
PRUNE = {".git", "node_modules", "__pycache__", "proc", "sys"}
CACHE_CLEAN = {  # how to clear each CACHE path properly; default is deleting its contents
    "/var/cache/apt/archives": "apt-get clean", "/root/.npm/_cacache": "npm cache clean --force",
    "/root/.cache/uv": "uv cache clean", "/root/.bun/install/cache": "bun pm cache rm"}


def sh(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=120).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


LABELS = ("DATA", "SECRET", "CONFIG", "CACHE")
ENTRY_RE = re.compile(r'^\s*(?:"([^"]+)"|(\S+))\s+(\S+)\s*(.*)$')


def parse_protected(lines):
    """[(path, label, why)] plus a list of problems. Any problem means the list can't be trusted."""
    out, problems = [], []
    for n, line in enumerate(lines, 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = ENTRY_RE.match(line)
        if not m or m.group(3) not in LABELS:
            problems.append(f"line {n}: expected <path> <{'|'.join(LABELS)}> <why>, got: {line.strip()[:80]}")
            continue
        out.append(((m.group(1) or m.group(2)).rstrip("/"), m.group(3), m.group(4).strip()))
    return out, problems


def load_protected(path=PROTECTED_FILE):
    if not os.path.exists(path):
        sys.exit(f"find-junk: {path} missing; without it nothing can be called safe. Refusing to run.")
    out, problems = parse_protected(open(path).readlines())
    problems += [f"{p} ({label}) does not exist: typo, or was it moved?" for p, label, _ in out if not os.path.exists(p)]
    if problems:
        sys.exit("find-junk: the protected list has problems, refusing to run:\n  " + "\n  ".join(problems))
    return out


def protection(path, protected):
    """Longest protected entry that is the path or contains it."""
    best = None
    for p, label, why in protected:
        if path == p or path.startswith(p + "/"):
            if not best or len(p) > len(best[0]):
                best = (p, label, why)
    return best


def evidence_corpus(docs=DOCS):
    """Text of everything that can say 'this path is in use': compose, systemd, cron, scripts, nginx, docs."""
    files = []
    for pat in ["/root/docker/*/*compose*.y*ml", "/root/docker/*/Dockerfile*", "/root/*/docker-compose.y*ml",
                "/root/docker/reverse-proxy/conf.d/*.conf", "/etc/systemd/system/*.service", "/etc/systemd/system/*.timer",
                "/var/spool/cron/crontabs/*", "/etc/cron.d/*", "/usr/local/bin/*", "/etc/fstab", "/etc/samba/smb.conf",
                "/etc/wolf/**/*.toml", f"{docs}/**/*.md", f"{docs}/scripts/*"]:
        files += glob.glob(pat, recursive=True)
    # code of the projects on this box: a folder only a script names is still in use
    for root in ["/root/CSStuff", "/root/Mush", "/root/docker", "/root/.local/bin", "/home"]:
        for d, dirs, names in os.walk(root):
            dirs[:] = [x for x in dirs if x not in PRUNE and x not in ("dist", "build", ".cache", ".agent-chrome")]
            files += [os.path.join(d, x) for x in names if x.endswith(CODE_EXT) or "." not in x]
    files += ["/root/.bashrc", "/root/.profile"]
    text = {}
    for f in files:
        try:
            if os.path.isfile(f) and os.path.getsize(f) < 2_000_000:
                t = open(f, errors="ignore").read()
                if re.search(r"compose[^/]*\.ya?ml$", f):  # ./data in a compose file means <its folder>/data
                    t += "\n" + re.sub(r"(?<![\w.])\./", os.path.dirname(f) + "/", t)
                text[f] = t
        except OSError:
            pass
    return text


def container_mounts():
    ids = sh("docker", "ps", "-aq").split()
    if not ids:
        return []
    out = sh("docker", "inspect", *ids, "--format", "{{range .Mounts}}{{.Source}}\n{{end}}")
    # a mount of the whole host (/, e.g. node-exporter) says nothing about any one folder
    return sorted({m.rstrip("/") for m in out.splitlines() if m.startswith("/") and m.rstrip("/")})


DATA_ROOTS = ("/root/", "/home/", "/mnt/", "/srv/", "/opt/", "/docker")


def coverage(protected, corpus, mounts, compose_files):
    """Problems that mean something added since the lists were written isn't covered yet."""
    probs = [f"container folder {m} is not in the protected list" for m in mounts
             if m.startswith(DATA_ROOTS) and not protection(m, protected)]
    probs += [f"compose file {f} is not read as evidence (add its folder to evidence_corpus)"
              for f in compose_files if f not in corpus]
    return probs


def compose_files():
    try:
        return [f for p in json.loads(sh("docker", "compose", "ls", "--all", "--format", "json") or "null")
                for f in p["ConfigFiles"].split(",")]
    except (ValueError, TypeError, KeyError):
        return None


def reference(path, corpus, mounts):
    """Why this path counts as in use, or None."""
    for m in mounts:
        if not m:
            continue
        if m == path or m.startswith(path + "/") or path.startswith(m + "/"):
            return f"mounted into a container ({m})"
    forms = {path}
    if path.startswith("/root/"):
        forms.add("~/" + path[len("/root/"):])
    for f, t in corpus.items():
        for s in forms:
            if s in t:
                return f"referenced in {f}"
    return None


def newest_change_days(path):
    """Days since anything under path changed (stops at the first recent file)."""
    if os.path.isfile(path):
        return (NOW - os.path.getmtime(path)) / DAY
    recent = sh("find", path, "-xdev", "-mmin", f"-{30 * 24 * 60}", "-print", "-quit").strip()
    return 0 if recent else (NOW - os.path.getmtime(path)) / DAY


def size(path):
    out = sh("du", "-sxb", path).split()
    return int(out[0]) if out else 0


def human(n):
    for unit in ["B", "K", "M", "G", "T"]:
        if n < 1024:
            return f"{n:.0f}{unit}"
        n /= 1024
    return f"{n:.0f}P"


def purge_risk(postrm, conffiles=(), protected=()):
    """(tier, reason) for purging a removed package, from its postrm script text and its leftover config files."""
    paths = sorted(set(re.findall(r"\brm(?:\s+-[-\w]*)*\s+[\"']?(/[\w./*-]+)", postrm)))
    live = [p for p in paths if glob.glob(p)]
    shared = [c for c in conffiles if os.path.exists(c) and protection(c, protected)]
    if shared:
        return "DANGER", f"purging deletes its config files {', '.join(shared)}, which sit in protected paths"
    if re.search(r"\b(deluser|userdel)\b", postrm):
        return "DANGER", "its purge script deletes a system user (maybe with its home folder); read it first"
    if live:
        return "DANGER", f"purging it deletes {', '.join(live)}, which exist now. Do NOT purge"
    if re.search(r"\bdb_(input|get)\b", postrm):
        return "DANGER", "its purge script asks questions (debconf), e.g. before deleting live data; read it first, never purge noninteractively"
    if re.search(r"rm\s+-[a-zA-Z]*\s+[\"']?\$", postrm):
        return "DANGER", "its purge script deletes paths held in variables; read it to see what they are"
    return "CHECK", "purge script deletes no literal path that exists now (read it anyway)"


def classify_backup(path, protected, corpus, mounts, age_days):
    """(tier, reason) for a file whose name looks like a backup copy."""
    prot = protection(path, protected)
    if prot and prot[1] in ("DATA", "SECRET"):
        return "KEEP", f"inside protected {prot[1]} path {prot[0]}"
    ref = reference(path, corpus, mounts)
    if ref:
        return "KEEP", ref
    original = BACKUP_RE.sub("", path)
    if prot:
        return "CHECK", f"backup copy inside protected {prot[1]} path {prot[0]}: owner decides"
    if path.startswith("/etc/"):
        return "CHECK", f"system file, {age_days:.0f} days old: a person decides"
    if age_days > 30 and original != path and os.path.exists(original):
        return "LIKELY", f"{age_days:.0f} days old, original {os.path.basename(original)} still exists, referenced nowhere"
    return "CHECK", f"{age_days:.0f} days old, " + ("original still exists" if os.path.exists(original) else "no original next to it")


def scan(protected, corpus, mounts):
    items = []  # (tier, what, size, reason, command)
    add = lambda *a: items.append(a)

    # 1. caches the protected list marks as rebuildable
    for p, label, why in protected:
        if label == "CACHE" and os.path.exists(p):
            add("SAFE", p, size(p), f"cache: {why}", CACHE_CLEAN.get(p, f"rm -rf -- {shlex.quote(p)}/*"))

    # 2. backup-looking files
    skip = {p for p, label, _ in protected if label in ("DATA", "SECRET", "CACHE")}
    for root in WALK_ROOTS:
        for d, dirs, files in os.walk(root):
            dirs[:] = [x for x in dirs if x not in PRUNE and os.path.join(d, x) not in skip
                       and not os.path.ismount(os.path.join(d, x))]
            for name in files + [x for x in dirs if BACKUP_RE.search(x)]:
                if not BACKUP_RE.search(name) or name == "LOG.old":  # LOG.old: LevelDB (Chrome) rotates it itself
                    continue
                path = os.path.join(d, name)
                if CTRL.search(path):  # a newline in a name could break out of the plan's comment lines
                    add("DANGER", path.encode("unicode_escape").decode(), 0, "name contains control characters: look at it by hand", "")
                    continue
                try:
                    age = (NOW - os.lstat(path).st_mtime) / DAY
                except OSError:
                    continue
                tier, reason = classify_backup(path, protected, corpus, mounts, age)
                add(tier, path, size(path), reason, f"rm -rf -- {shlex.quote(path)}")

    # 3. app and home folders nothing uses
    for pat in APP_PARENTS:
        for parent in glob.glob(pat):
            if not os.path.isdir(parent) or os.path.islink(parent):
                continue
            # a stack folder that a script, unit or cron job names: its subfolders are used through variables ($STACK/build)
            pref = reference(parent, {f: t for f, t in corpus.items() if not f.endswith(".md")}, []) if parent.count("/") >= 2 else None
            for name in sorted(os.listdir(parent)):
                path = os.path.join(parent, name)
                if not os.path.isdir(path) or os.path.islink(path) or os.path.ismount(path):
                    continue
                prot = protection(path, protected)
                if prot and prot[0] == path:
                    add("KEEP", path, 0, f"protected {prot[1]}: {prot[2]}", "")
                    continue
                if prot and prot[1] in ("DATA", "SECRET", "CACHE"):
                    continue
                ref = reference(path, corpus, mounts) or (pref and f"its folder {parent} is {pref}")
                if ref:
                    add("KEEP", path, 0, ref, "")
                    continue
                age = newest_change_days(path)
                if age < 30:
                    continue
                n = size(path)
                if name.startswith(".") and n < 50 * 2**20:
                    continue
                add("CHECK", path, n, f"not mounted or referenced anywhere, untouched {age:.0f} days", f"rm -rf -- {shlex.quote(path)}")

    # 4. docker
    used = set()
    for cid in sh("docker", "ps", "-aq").split():
        info = sh("docker", "inspect", cid, "--format", "{{.Image}} {{.Config.Image}}").split()
        used.update(info)
    allref = "\n".join(corpus.values())
    for line in sh("docker", "images", "--no-trunc", "--format", "{{.ID}} {{.Repository}}:{{.Tag}} {{.Size}}").splitlines():
        iid, name, sz = line.split(" ", 2)
        if name == "<none>:<none>":
            add("SAFE", f"image {iid[7:19]} (dangling)", 0, f"untagged leftover, {sz}", "docker image prune -f")
        elif iid not in used and name not in used:
            repo = name.rsplit(":", 1)[0]
            if repo.split("/")[-1] in allref:
                add("KEEP", f"image {name}", 0, f"not running, but named in compose/scripts/docs/Wolf (started on demand or a build base), {sz}", "")
            else:
                add("CHECK", f"image {name}", 0, f"no container uses it and nothing references it, {sz}", f"docker rmi {shlex.quote(name)}")
    for line in sh("docker", "ps", "-a", "--filter", "status=exited", "--format",
                   '{{.Names}}\t{{.Label "com.docker.compose.project"}}\t{{.Status}}').splitlines():
        name, project, status = line.split("\t")
        if project:
            add("KEEP", f"container {name}", 0, f"stopped, but part of compose stack {project} ({status})", "")
        else:
            add("CHECK", f"container {name}", 0, f"stopped, not in any compose stack ({status})", f"docker rm {shlex.quote(name)}")
    for vol in sh("docker", "volume", "ls", "-q", "--filter", "dangling=true").split():
        named = not re.fullmatch(r"[0-9a-f]{64}", vol)
        add("DANGER" if named else "CHECK", f"volume {vol}", 0,
            "named volume with no container: probably an app's data while its stack is down. Never remove without the owner"
            if named else "anonymous volume no container uses (could still hold data)", "" if named else f"docker volume rm {shlex.quote(vol)}")

    # 5. packages
    for line in sh("dpkg-query", "-W", "-f", "${db:Status-Abbrev} ${Package}\n").splitlines():
        status, pkg = line.split()
        if status != "rc":
            continue
        postrm = f"/var/lib/dpkg/info/{pkg}.postrm"
        conffiles = [l.split()[0] for l in sh("dpkg-query", "-W", "-f", "${Conffiles}\n", pkg).splitlines() if l.strip()]
        tier, reason = purge_risk(open(postrm, errors="ignore").read() if os.path.exists(postrm) else "", conffiles, protected)
        add(tier, f"package {pkg} (removed, config left)", 0, reason,
            f"dpkg --purge {pkg}   # interactive; never DEBIAN_FRONTEND=noninteractive" if tier == "CHECK" else "")
    running = os.uname().release
    kernels = sorted(re.findall(r"^ii\s+linux-image-(\d[\w.-]+-amd64)\s", sh("dpkg", "-l"), re.M),
                     key=lambda k: [int(x) for x in re.findall(r"\d+", k)])  # numeric: -100 is newer than -57
    keep = {running, *kernels[-2:]}  # running, newest, and one fallback to boot if the newest breaks
    for k in kernels:
        if k not in keep:
            add("LIKELY", f"package linux-image-{k}", 0, f"old kernel (running {running}; keeping {', '.join(sorted(keep))})", f"apt-get remove linux-image-{k}")
    for line in sh("snap", "list", "--all").splitlines():
        f = line.split()
        if "disabled" in line and len(f) > 2:
            add("SAFE", f"snap {f[0]} revision {f[2]}", 0, "old disabled revision", f"snap remove {f[0]} --revision={f[2]}")
    return items


def report(items, show_keep, plan):
    order = ["SAFE", "LIKELY", "CHECK", "DANGER", "KEEP"]
    for tier in order:
        rows = [i for i in items if i[0] == tier]
        if not rows or (tier == "KEEP" and not show_keep):
            continue
        total = sum(r[2] for r in rows)
        print(f"\n== {tier} ({len(rows)}{', ' + human(total) if total else ''})")
        for _, what, n, reason, _cmd in sorted(rows, key=lambda r: -r[2]):
            print(f"  {human(n) if n else '':>6}  {what}\n          {reason}")
    keep = sum(1 for i in items if i[0] == "KEEP")
    if not show_keep:
        print(f"\n({keep} KEEP items hidden; --keep shows them and why)")
    if plan:
        with open(plan, "w") as f:
            f.write(f"# find-junk plan {time.strftime('%F %H:%M')}. Every line is commented out on purpose.\n"
                    "# Read each item, check it against the report, then uncomment only the ones you approve.\n")
            for tier in ("SAFE", "LIKELY"):
                for _, what, n, reason, cmd in items:
                    if _ == tier and cmd and not CTRL.search(what + reason + cmd):
                        f.write(f"\n# [{tier}] {what} ({human(n) if n else '-'}): {reason}\n# {cmd}\n")
        print(f"plan written to {plan} (nothing deleted)")


def self_test():
    with tempfile.TemporaryDirectory() as t:
        os.makedirs(f"{t}/data"); os.makedirs(f"{t}/conf")
        for f in ["data/world.bak", "conf/app.conf", "conf/app.conf.bak", "conf/used.bak", "conf/lonely.old"]:
            open(f"{t}/{f}", "w").close()
        protected = [(f"{t}/data", "DATA", "worlds")]
        corpus = {"compose.yml": f"volumes: [{t}/conf/used.bak:/x]"}
        old = 90
        cases = [(f"{t}/data/world.bak", "KEEP"), (f"{t}/conf/app.conf.bak", "LIKELY"),
                 (f"{t}/conf/used.bak", "KEEP"), (f"{t}/conf/lonely.old", "CHECK")]
        bad = 0
        for path, want in cases:
            got, why = classify_backup(path, protected, corpus, [], old)
            ok = got == want
            bad += not ok
            print(f"{'ok ' if ok else 'BAD'} {os.path.basename(path):14} {got:6} (want {want}) {why}")
        got, _ = classify_backup(f"{t}/conf/app.conf.bak", protected, corpus, [], 5)
        bad += got != "CHECK"; print(f"{'ok ' if got == 'CHECK' else 'BAD'} recent copy    {got:6} (want CHECK)")
        got, _ = classify_backup(f"{t}/conf/app.conf.bak", [(f"{t}/conf", "CONFIG", "")], corpus, [], old)
        bad += got != "CHECK"; print(f"{'ok ' if got == 'CHECK' else 'BAD'} in CONFIG path {got:6} (want CHECK)")
        bad += reference(f"{t}/data", {}, [f"{t}/data/sub"]) is None; print("ok  mount inside a folder counts as in use" if reference(f"{t}/data", {}, [f"{t}/data/sub"]) else "BAD mount check")
        got, _ = classify_backup(f"{t}/conf/lonely.old", protected, corpus, [""], old)
        bad += got != "CHECK"; print(f"{'ok ' if got == 'CHECK' else 'BAD'} host-root mount {got:6} (want CHECK, a / mount proves nothing)")
        os.makedirs(f"{t}/etc", exist_ok=True)
        got, _ = classify_backup("/etc/fstab.bak-x", protected, corpus, [], old)
        bad += got != "CHECK"; print(f"{'ok ' if got == 'CHECK' else 'BAD'} /etc backup    {got:6} (want CHECK)")
        bad += shlex.split(f"rm -rf -- {shlex.quote(t + '/a $(x) b')}")[-1] != t + "/a $(x) b"
        print("ok  plan commands are shell-quoted")
        certbot_like = 'if [ "$1" = purge ]; then db_input high certbot/remove_live_certs; db_go; rm -rf /etc/letsencrypt.gone; fi'
        got, _ = purge_risk(certbot_like)
        bad += got != "DANGER"; print(f"{'ok ' if got == 'DANGER' else 'BAD'} postrm that asks first      {got} (want DANGER)")
        got, _ = purge_risk(f"rm -rf {t}/data")
        bad += got != "DANGER"; print(f"{'ok ' if got == 'DANGER' else 'BAD'} postrm deletes live folder  {got} (want DANGER)")
        got, _ = purge_risk('DIR=/var/x; rm -rf "$DIR"')
        bad += got != "DANGER"; print(f"{'ok ' if got == 'DANGER' else 'BAD'} postrm rm of a variable     {got} (want DANGER)")
        got, _ = purge_risk("update-rc.d foo remove")
        bad += got != "CHECK"; print(f"{'ok ' if got == 'CHECK' else 'BAD'} harmless postrm             {got} (want CHECK)")
        ks = sorted(["6.1.0-57-amd64", "6.1.0-100-amd64", "6.1.0-9-amd64"], key=lambda k: [int(x) for x in re.findall(r"\d+", k)])
        bad += ks[-1] != "6.1.0-100-amd64"; print(f"{'ok ' if ks[-1] == '6.1.0-100-amd64' else 'BAD'} kernel sort: newest is {ks[-1]}")
        for txt, want in [("rm -rf -- /etc/letsencrypt.gone/*", "CHECK"), (f"rm -r -f -- {t}/data", "DANGER"), (f"rm {t}/conf/app.conf", "DANGER"),
                          ("deluser --remove-home foo", "DANGER")]:
            got, _ = purge_risk(txt)
            bad += got != want; print(f"{'ok ' if got == want else 'BAD'} postrm {txt[:34]:34} {got} (want {want})")
        got, _ = purge_risk("", [f"{t}/data/world.bak"], protected)
        bad += got != "DANGER"; print(f"{'ok ' if got == 'DANGER' else 'BAD'} conffile in protected path   {got} (want DANGER)")
        ent, probs = parse_protected(['"/a b/c"  SECRET  spaced', "/x  CONFG  typo", "/y DATA", "# c"])
        ok = ent == [("/a b/c", "SECRET", "spaced"), ("/y", "DATA", "")] and len(probs) == 1
        bad += not ok; print(f"{'ok ' if ok else 'BAD'} protected list: quoted path parsed, typo label rejected")
        cov = coverage([("/root/docker", "DATA", "")], {"/root/docker/a/compose.yml": ""},
                       ["/root/docker/a/data", "/srv/new", "/var/run/docker.sock"],
                       ["/root/docker/a/compose.yml", "/opt/new/compose.yml"])
        ok = len(cov) == 2 and "/srv/new" in cov[0] and "/opt/new/compose.yml" in cov[1]
        bad += not ok; print(f"{'ok ' if ok else 'BAD'} coverage: new unprotected folder and unread compose file reported")
        print("self-test:", "PASS" if not bad else f"FAIL ({bad})")
        return bad


if __name__ == "__main__":
    known = {"--plan", "--keep", "--self-test", "--coverage"}
    args = sys.argv[1:]
    if "--plan" in args and (args.index("--plan") + 1 >= len(args) or args[args.index("--plan") + 1].startswith("--")):
        sys.exit("find-junk: --plan needs a file name")
    unknown = [a for i, a in enumerate(args) if a not in known and not (i > 0 and args[i - 1] == "--plan")]
    if unknown:
        sys.exit(f"find-junk: unknown argument(s) {unknown}; usage: find-junk.py [--plan FILE] [--keep] [--self-test] [--coverage]")
    if "--self-test" in sys.argv:
        sys.exit(1 if self_test() else 0)
    if os.geteuid() != 0:
        sys.exit("find-junk: run as root (it reads docker, dpkg and every home folder)")
    plan = sys.argv[sys.argv.index("--plan") + 1] if "--plan" in sys.argv else None
    protected = load_protected()
    if "--coverage" in sys.argv:
        mounts, cf = container_mounts(), compose_files()
        if not mounts or not cf:  # docker gave nothing: can't claim coverage
            sys.exit("find-junk: docker returned no mounts or compose projects; coverage unknown")
        probs = coverage(protected, evidence_corpus(), mounts, cf)
        print("\n".join(probs) if probs else f"covered ({len(mounts)} mounts, {len(cf)} compose files)")
        sys.exit(1 if probs else 0)
    report(scan(protected, evidence_corpus(), container_mounts()), "--keep" in sys.argv, plan)
