"""Restore oversized, hash-bound recipes without changing their original bytes."""
from pathlib import Path
import argparse
import gzip
import hashlib
import json
import os
import shutil


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def restore(root):
    folder = root / '丽兹素材库/统一校色/v1/审阅/交接'
    manifest = json.loads((folder / '压缩标注清单.json').read_text(encoding='utf-8'))
    for row in manifest['files']:
        source = (root / row['archive_path']).resolve()
        dest = (root / row['restore_path']).resolve()
        if not source.is_relative_to(root) or not dest.is_relative_to(root):
            raise ValueError('Payload paths must stay inside the repository')
        if sha(source) != row['archive_sha256']:
            raise ValueError(f'Archive SHA mismatch: {source}')
        if dest.exists():
            if sha(dest) != row['original_sha256']:
                raise ValueError(f'Existing recipe differs; preserve it and resolve manually: {dest}')
            print(f'{row["clip_id"]}: original bytes already present', flush=True)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        temp = dest.with_suffix(dest.suffix + '.restore.tmp')
        try:
            with gzip.open(source, 'rb') as src, temp.open('xb') as out:
                shutil.copyfileobj(src, out, 1024 * 1024)
            if temp.stat().st_size != row['original_bytes'] or sha(temp) != row['original_sha256']:
                raise ValueError(f'Restored bytes fail verification: {dest}')
            os.replace(temp, dest)
        finally:
            if temp.exists():
                temp.unlink()
        print(f'{row["clip_id"]}: restored byte-identical recipe', flush=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', type=Path, default=Path(__file__).resolve().parent.parent)
    restore(ap.parse_args().root.resolve())
