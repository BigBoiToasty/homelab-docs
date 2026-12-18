#!/usr/bin/env python3
"""Turn saved Instagram folders into one text digest: caption + spoken transcript per reel.

Input is the "Download your information" export (Saved items, JSON), zip or the extracted saved_collections.json.
  reel-digest.py EXPORT.zip "cs stuff" serber [--out DIR]
  reel-digest.py --self-test
Audio comes from yt-dlp (no login) and is transcribed by the running Whisper container, then deleted.
Transcripts are cached in DIR/reels.jsonl, so a rerun only does new or previously failed reels.
DIR/digest.md is the result for sorting. It holds personal data: never commit it.
"""
import json, os, subprocess, sys, tempfile, time, urllib.request, zipfile

WHISPER = os.environ.get("WHISPER_URL")  # default: IP of the running container with 'whisper' in its name, port 9000
YTDLP = os.path.expanduser("~/.local/bin/yt-dlp")
PAUSE = 4          # seconds between downloads, to stay polite to Instagram
MAX_FAILS = 5      # this many failures in a row = Instagram is blocking us; stop instead of hammering
NO_AUDIO = ("No video formats found", "Requested format is not available")  # photo post / silent reel
MIN_RATE = 0.5     # words/second; below this whisper is guessing at music ("Thanks for watching!"), real talk is 2-3


def fix(s):
    """Meta's export writes UTF-8 bytes as Latin-1 code points; undo that."""
    try:
        return s.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


def load(path):
    if path.endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            name = next(n for n in z.namelist() if n.endswith("saved_collections.json"))
            return json.loads(z.read(name))
    return json.load(open(path))


def reels(collections, wanted):
    """Yield (folder, url, owner, caption) for every item in the wanted folders."""
    for c in collections:
        lv = c["label_values"]
        folder = fix(next(x["value"] for x in lv if x.get("label") == "Name"))
        if folder not in wanted:
            continue
        for group in (x for x in lv if "dict" in x):
            for item in group["dict"]:
                f = {y["label"]: y.get("value") for y in item["dict"] if "label" in y}
                owner = next((z.get("value") for y in item["dict"] if y.get("title") == "Owner"
                              for d in y["dict"] for z in d["dict"] if z.get("label") == "Username"), "")
                yield folder, f.get("URL", ""), owner, fix(f.get("Caption") or "")


def is_speech(words, seconds):
    return seconds > 0 and words / seconds >= MIN_RATE


def looping(text):
    """Whisper stuck repeating itself ("uh, I think, uh, I think...", "yeah, yeah, yeah")."""
    # shortcut: distinct-word ratio drops on very long real speech too; fine for reels (real ones measured >= 0.41)
    w = [x.strip(".,!?-").lower() for x in text.split()]
    return len(w) >= 6 and len(set(w)) / len(w) < 0.3


def whisper_url():
    if WHISPER:
        return WHISPER
    ids = subprocess.run(["docker", "ps", "-q", "--filter", "name=whisper"], capture_output=True, text=True, check=True).stdout.split()
    if len(ids) != 1:
        sys.exit(f"expected one running whisper container, found {len(ids)}; set WHISPER_URL")
    ip = subprocess.run(["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",
                         ids[0]], capture_output=True, text=True, check=True).stdout.strip()
    return f"http://{ip}:9000/transcribe"


def transcribe(url, wurl):
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run([YTDLP, "-q", "--no-warnings", "-f", "ba", "-o", f"{tmp}/a.%(ext)s", url],
                           capture_output=True, text=True, timeout=300)
        files = os.listdir(tmp)
        if any(m in r.stderr for m in NO_AUDIO):
            return "", False
        if r.returncode or not files:
            raise RuntimeError("yt-dlp: " + (r.stderr.strip().splitlines() or ["no file"])[-1])
        data = open(os.path.join(tmp, files[0]), "rb").read()
    req = urllib.request.Request(wurl, data=data, method="POST")
    out = json.load(urllib.request.urlopen(req, timeout=900))
    if "error" in out:
        raise RuntimeError("whisper: " + out["error"])
    return out["text"], is_speech(len(out["words"]), out["duration"])


def main(export, folders, out):
    os.makedirs(out, exist_ok=True)
    cache_path = os.path.join(out, "reels.jsonl")
    cache = {}
    if os.path.exists(cache_path):
        for line in open(cache_path):
            r = json.loads(line); cache[r["url"]] = r
    items = list(reels(load(export), set(folders)))
    missing = set(folders) - {i[0] for i in items}
    if missing:
        sys.exit(f"no such folder(s): {sorted(missing)}")
    wurl, fails, todo = whisper_url(), 0, [i for i in items if i[1] not in cache]
    print(f"{len(items)} reels, {len(items) - len(todo)} cached, {len(todo)} to transcribe")
    with open(cache_path, "a") as cf:
        for n, (folder, url, owner, caption) in enumerate(todo, 1):
            try:
                text, speech = transcribe(url, wurl); fails = 0
            except Exception as e:  # deleted reel, photo post, login wall: note it, retry on next run
                print(f"[{n}/{len(todo)}] FAIL {url}: {e}"); fails += 1
                if fails >= MAX_FAILS:
                    print("too many failures in a row; stopping. Rerun later (finished reels are cached)."); break
                continue
            rec = {"url": url, "folder": folder, "owner": owner, "caption": caption, "transcript": text, "speech": speech}
            cf.write(json.dumps(rec, ensure_ascii=False) + "\n"); cf.flush(); cache[url] = rec
            print(f"[{n}/{len(todo)}] ok {url}")
            time.sleep(PAUSE)
    with open(os.path.join(out, "digest.md"), "w") as d:
        for i, (folder, url, owner, caption) in enumerate(items, 1):
            r = cache.get(url)
            said = ("(no transcript: download failed)" if not r else
                    "(no audio: photo post or silent video)" if r.get("speech") is False and not r["transcript"] else
                    f"(no real speech, probably music; whisper guessed: {r['transcript'].strip()})" if r.get("speech") is False or looping(r["transcript"]) else
                    r["transcript"].strip())
            d.write(f"## {i}. [{folder}] {url} @{owner}\n\n**Caption:** {caption.strip() or '(none)'}\n\n**Said:** {said}\n\n")
    done = sum(1 for i in items if i[1] in cache)
    print(f"digest: {os.path.join(out, 'digest.md')} ({done}/{len(items)} transcribed)")


def self_test():
    assert fix("cafÃ©") == "café" and fix("plain") == "plain" and fix("café") == "café"
    sample = [{"label_values": [
        {"label": "Name", "value": "cs stuff"},
        {"dict": [{"dict": [{"label": "URL", "value": "https://www.instagram.com/reel/X/"},
                            {"label": "Caption", "value": "cafÃ©"},
                            {"dict": [], "title": "Hashtags"},
                            {"dict": [{"dict": [{"label": "Username", "value": "bob"}], "title": ""}], "title": "Owner"}]}]}]},
        {"label_values": [{"label": "Name", "value": "funny"}, {"dict": [{"dict": [{"label": "URL", "value": "u"}]}]}]}]
    assert list(reels(sample, {"cs stuff"})) == [("cs stuff", "https://www.instagram.com/reel/X/", "bob", "café")]
    assert not is_speech(3, 13.8) and not is_speech(0, 0) and is_speech(100, 40)
    assert looping("Yeah, yeah, yeah, yeah, yeah, yeah.") and looping("So, uh, I think, " * 20) and not looping("I built the ultimate jellyfin server with three apps")
    print("self-test ok")


if __name__ == "__main__":
    a = sys.argv[1:]
    if a == ["--self-test"]:
        self_test(); sys.exit()
    out = os.path.expanduser("~/reel-digest")
    if "--out" in a:
        i = a.index("--out"); out = a[i + 1]; del a[i:i + 2]
    if len(a) < 2:
        sys.exit(__doc__)
    main(a[0], a[1:], out)
