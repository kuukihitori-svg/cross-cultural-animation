#!/usr/bin/env python3
"""Download public source EDF through normal proxy/TLS and verify annex hash."""
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parent


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while block := source.read(1024 * 1024):
            digest.update(block)
    return digest.hexdigest()


def main():
    info = json.loads((ROOT / "provenance.json").read_text())
    target = ROOT / info["source_edf_path"]
    expected_hash = info["source_edf_sha256"]
    if target.exists():
        if target.stat().st_size == info["source_edf_bytes"] and sha256(target) == expected_hash:
            print("Existing source EDF verified:", target)
            return
        raise RuntimeError("An existing source EDF has a different hash; preserving it unchanged.")
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".edf.part")
    if partial.exists():
        raise RuntimeError("A partial file already exists; preserving it unchanged.")
    digest = hashlib.sha256()
    with urllib.request.urlopen(info["source_edf_download_url"], timeout=60) as response:
        with partial.open("xb") as destination:
            while block := response.read(1024 * 1024):
                destination.write(block)
                digest.update(block)
    if partial.stat().st_size != info["source_edf_bytes"] or digest.hexdigest() != expected_hash:
        raise RuntimeError("Downloaded file failed hash/size verification; .part is preserved.")
    partial.rename(target)
    print("Downloaded and verified:", target, target.stat().st_size, digest.hexdigest())


if __name__ == "__main__":
    main()
