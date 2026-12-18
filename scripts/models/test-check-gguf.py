#!/usr/bin/env python3
"""Self-check for check-gguf.py: a good file passes, each kind of bad file fails."""
import os
import struct
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))


def s(text):
    b = text.encode()
    return struct.pack("<Q", len(b)) + b


def gguf(template="{{ messages[0]['content'] }}", trailing=b"", truncate=0, overlap=False):
    kv = [s("general.architecture") + struct.pack("<I", 8) + s("llama"),
          s("tokenizer.chat_template") + struct.pack("<I", 8) + s(template)]
    # two F32 tensors of 8 elements (32 bytes each)
    infos = b""
    for i, off in enumerate([0, 0 if overlap else 32]):
        infos += s(f"t{i}") + struct.pack("<I", 1) + struct.pack("<Q", 8) + struct.pack("<I", 0) + struct.pack("<Q", off)
    head = b"GGUF" + struct.pack("<IQQ", 3, 2, len(kv)) + b"".join(kv) + infos
    head += b"\0" * (-len(head) % 32)
    data = head + b"\1" * 64 + trailing
    return data[:-truncate] if truncate else data


CASES = {
    "good": (gguf(), 0),
    "truncated": (gguf(truncate=10), 1),
    "trailing payload": (gguf(trailing=b"MZ" + b"\0" * 62), 1),
    "overlapping tensors": (gguf(overlap=True), 1),
    "template escape": (gguf(template="{{ cycler.__init__.__globals__.os.popen('id').read() }}"), 1),
    "not gguf": (b"PK\3\4" + b"\0" * 100, 1),
}

failed = 0
with tempfile.TemporaryDirectory() as d:
    for name, (blob, want) in CASES.items():
        p = os.path.join(d, "f.gguf")
        with open(p, "wb") as f:
            f.write(blob)
        r = subprocess.run([sys.executable, "-I", os.path.join(HERE, "check-gguf.py"), p], capture_output=True, text=True)
        ok = r.returncode == want
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name}: {r.stdout.strip().split(': ', 1)[-1]}")
sys.exit(1 if failed else 0)
