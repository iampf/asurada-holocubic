#!/usr/bin/env python3
"""Download pinned luroufan-tts v4.5 assets at image build time.

Assets are hash-named upstream and verified against sha256 below, so
the bridge always runs the exact boy-voice build that was auditioned.
Total ~9 MiB (simd/relaxed WASM + yomi/trunk/boy GGUF). The SDK
(luroufan.js / reading.js) is vendored next to this file instead:
upstream serves it with a changing cache-bust query, so downloading
it could not be hash-pinned.
Upstream: https://github.com/Jakevin/luroufan-tts (Apache-2.0, see
LICENSE/NOTICE next to this file). Binaries are fetched, not vendored
into this repo.
"""
import hashlib
import json
import os
import sys
import urllib.request

BASE = "https://luroufan-tts.jakevin.uk/"

# path -> sha256 (pinned 2027-01-03, v4.5 bilingual boy voice)
ASSETS = {
    "bin/yomi-db15d66508.gguf": "db15d66508e9d732529602a6f124fe2f1502b6eabe5fd289c69f957c0d636bc8",
    "bin/trunk-7d906c8c84.gguf": "7d906c8c849f80d1bec8a5b61e368c3bcbd0ac3d2d1cdcf8dfcf5fe550d3b5a6",
    "bin/film-luroufan_boy-d397ca26ad.gguf": "d397ca26ade27418094c18e430b99a39ac3522d2a810b49ccc716afaa2db2ec8",
    "bin/simd-0c3b77254e.wasm": "0c3b77254e8fd13968e1ea3b441637604770ca497d029baffb0c16ed8eaddb73",
    "bin/simd-86cad7a2bf.js": "86cad7a2bfb2774810f0a8603987862e2af21722e95683e3942dfdbf14a16ea2",
    "bin/relaxed-504a09734f.wasm": "504a09734fd5fd4e9565da15abc5b3e9ecaaa94c4e6fb3725058a506c3b93c8a",
    "bin/relaxed-86cad7a2bf.js": "86cad7a2bfb2774810f0a8603987862e2af21722e95683e3942dfdbf14a16ea2",
}

# Boy-only manifest (upstream files.json also lists the girl voice;
# voices[0] is what preload loads, so boy goes first and alone).
FILES_JSON = {
    "yomi": {"name": "bin/yomi-db15d66508.gguf", "size": 1454560},
    "trunk": {"name": "bin/trunk-7d906c8c84.gguf", "size": 5067648},
    "voices": [{
        "voice": "luroufan_boy", "who": 0, "film": True,
        "file": {"name": "bin/film-luroufan_boy-d397ca26ad.gguf",
                 "size": 128032},
    }],
    "simd": {"wasm": {"name": "bin/simd-0c3b77254e.wasm", "size": 1283846},
             "glue": "bin/simd-86cad7a2bf.js"},
    "relaxed": {"wasm": {"name": "bin/relaxed-504a09734f.wasm",
                         "size": 1286820},
                "glue": "bin/relaxed-86cad7a2bf.js"},
}


def main(dest: str) -> None:
    for rel, sha in ASSETS.items():
        path = os.path.join(dest, rel)
        if os.path.exists(path):
            with open(path, "rb") as fh:
                if hashlib.sha256(fh.read()).hexdigest() == sha:
                    print("ok (cached)", rel)
                    continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        print("downloading", rel)
        req = urllib.request.Request(
            BASE + rel, headers={"User-Agent": "asurada-bridge-build"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = resp.read()
        got = hashlib.sha256(data).hexdigest()
        if got != sha:
            raise SystemExit(f"sha256 mismatch for {rel}: {got} != {sha}")
        with open(path, "wb") as fh:
            fh.write(data)
    with open(os.path.join(dest, "files.json"), "w") as fh:
        json.dump(FILES_JSON, fh, indent=1)
    print("luroufan assets ready in", dest)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1
         else os.path.dirname(os.path.abspath(__file__)))
