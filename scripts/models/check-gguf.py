#!/usr/bin/env python3
"""Check that a file is a well-formed GGUF and nothing else, without loading it.

Reads only the header with the standard library. Fails (exit 1) when:
- the magic/version is wrong or a length field points past the end of the file;
- a tensor lies outside the data area, two tensors overlap, or bytes trail after the last tensor;
- the chat template (Jinja, run by some loaders) uses Python internals, the trick behind
  CVE-2024-34359 (code execution from a GGUF chat template in llama-cpp-python).
Usage: check-gguf.py FILE...   (run with python3 -I: the files are untrusted data)
"""
import re
import struct
import sys

# ggml type id -> (elements per block, bytes per block). Unknown ids skip the size check.
TYPE_SIZE = {
    0: (1, 4), 1: (1, 2), 2: (32, 18), 3: (32, 20), 6: (32, 22), 7: (32, 24), 8: (32, 34), 9: (32, 36),
    10: (256, 84), 11: (256, 110), 12: (256, 144), 13: (256, 176), 14: (256, 210), 15: (256, 292),
    16: (256, 66), 17: (256, 74), 18: (256, 98), 19: (256, 50), 20: (32, 18), 21: (256, 110),
    22: (256, 82), 23: (256, 136), 24: (1, 1), 25: (1, 2), 26: (1, 4), 27: (1, 8), 28: (1, 8),
    29: (256, 56), 30: (1, 2), 34: (256, 54), 35: (256, 66), 39: (32, 17),
}
SCALAR = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}
# Jinja sandbox-escape gadgets; no real chat template needs them.
BAD_TEMPLATE = re.compile(r"__\w+__|\b(lipsum|cycler|joiner|popen|subprocess|import|eval|exec|globals|builtins|os\.)\b")


class Bad(Exception):
    pass


class Reader:
    def __init__(self, f, size):
        self.f, self.size = f, size

    def read(self, n):
        if n < 0 or self.f.tell() + n > self.size:
            raise Bad(f"length {n} at byte {self.f.tell()} runs past end of file")
        return self.f.read(n)

    def unpack(self, fmt):
        return struct.unpack(fmt, self.read(struct.calcsize(fmt)))[0]

    def string(self):
        return self.read(self.unpack("<Q")).decode("utf-8", "replace")

    def value(self, t):
        if t in SCALAR:
            return self.unpack(SCALAR[t])
        if t == 8:
            return self.string()
        if t == 9:
            it, n = self.unpack("<I"), self.unpack("<Q")
            if n > self.size:
                raise Bad(f"array of {n} items is larger than the file")
            if it in SCALAR:  # skip numeric arrays without building them
                self.read(n * struct.calcsize(SCALAR[it]))
                return f"<{n} numbers>"
            return [self.value(it) for _ in range(n)]
        raise Bad(f"unknown metadata type {t}")


def check(path):
    with open(path, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(0)
        r = Reader(f, size)
        if r.read(4) != b"GGUF":
            raise Bad("not a GGUF file (bad magic)")
        version = r.unpack("<I")
        if version not in (2, 3):
            raise Bad(f"unsupported GGUF version {version}")
        n_tensors, n_kv = r.unpack("<Q"), r.unpack("<Q")
        if n_tensors > size or n_kv > size:
            raise Bad("header counts larger than the file")
        meta = {}
        for _ in range(n_kv):
            key = r.string()
            meta[key] = r.value(r.unpack("<I"))
        tensors, unknown = [], set()
        for _ in range(n_tensors):
            name = r.string()
            n_dims = r.unpack("<I")
            if n_dims > 8:
                raise Bad(f"tensor {name} has {n_dims} dims")
            n = 1
            for _ in range(n_dims):
                n *= r.unpack("<Q")
            ttype, offset = r.unpack("<I"), r.unpack("<Q")
            if ttype in TYPE_SIZE:
                blk, bsize = TYPE_SIZE[ttype]
                nbytes = n // blk * bsize
            else:
                unknown.add(ttype)
                nbytes = None
            tensors.append((offset, nbytes, name))
        align = meta.get("general.alignment", 32)
        data_start = -(-f.tell() // align) * align
        data_size = size - data_start
        if data_size < 0:
            raise Bad("file ends inside the header")

    end = 0
    for offset, nbytes, name in sorted(tensors):
        if offset % align:
            raise Bad(f"tensor {name} is not aligned")
        if offset < end:
            raise Bad(f"tensor {name} overlaps the previous tensor")
        if offset > data_size:
            raise Bad(f"tensor {name} starts past end of file")
        if nbytes is not None:
            end = offset + nbytes
            if end > data_size:
                raise Bad(f"tensor {name} runs past end of file")
        else:
            end = offset
    trailing = data_size - (-(-end // align) * align) if tensors else data_size
    if not unknown and trailing > 0:
        raise Bad(f"{trailing} unexplained bytes after the last tensor")

    template = meta.get("tokenizer.chat_template", "")
    if isinstance(template, str):
        hit = BAD_TEMPLATE.search(template)
        if hit:
            raise Bad(f"chat template uses '{hit.group(0)}' (possible template code execution)")

    note = f", size check skipped for tensor types {sorted(unknown)}" if unknown else ""
    return (f"ok  arch={meta.get('general.architecture')} name={meta.get('general.name')!r} "
            f"tensors={n_tensors} split={meta.get('split.no', 0)}/{meta.get('split.count', 1)}"
            f" template={'yes' if template else 'no'}{note}")


if __name__ == "__main__":
    failed = False
    for p in sys.argv[1:]:
        try:
            print(f"{p}: {check(p)}")
        except (Bad, struct.error, OSError) as e:
            print(f"{p}: FAIL {e}")
            failed = True
    sys.exit(1 if failed else 0)
