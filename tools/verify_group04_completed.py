"""Read-only, standard-library verification of a completed group04 increment."""
from pathlib import Path, PurePosixPath
import argparse
import hashlib
import json
import stat


def sha(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def verify(root):
    root = root.absolute()
    def checked(p):
        for q in (p, *p.parents):
            if q.exists() or q.is_symlink():
                s = q.lstat()
                if stat.S_ISLNK(s.st_mode) or getattr(s, 'st_file_attributes', 0) & 0x400:
                    raise ValueError(f'Link/reparse path forbidden: {q}')
        return p
    checked(root)
    mp = root/'逐文件SHA256.json'; side = root/'逐文件SHA256.json.sha256'
    expected = checked(side).read_text(encoding='utf8').split()[0]
    if sha(checked(mp)) != expected:
        raise ValueError('Manifest SHA differs')
    m = json.loads(mp.read_text(encoding='utf8'))
    ids = ['LZ023', 'LZ032', 'LZ033', 'LZ034', 'LZ041']
    if m['status'] != 'complete_verified_delivery' or m['ids'] != ids or m['frame_count'] != 605:
        raise ValueError('Wrong scope or incomplete delivery')
    names = set(); size = 0
    for row in m['files']:
        rel = PurePosixPath(row['path'])
        if rel.is_absolute() or '..' in rel.parts or '\\' in row['path'] or ':' in row['path'] or row['path'] in names:
            raise ValueError(f'Unsafe or duplicate manifest path: {row["path"]}')
        names.add(row['path']); p = checked(root/Path(*rel.parts))
        if not p.is_file() or p.stat().st_size != row['bytes'] or sha(p) != row['sha256']:
            raise ValueError(f'File missing/changed: {row["path"]}')
        size += row['bytes']
    if len(names) != m['file_count'] or size != m['bytes']:
        raise ValueError('Manifest totals differ')
    exclusions = {'逐文件SHA256.json', '逐文件SHA256.json.sha256'}
    if set(m['hash_exclusions']) != exclusions:
        raise ValueError('Unexpected hash exclusions')
    actual = {p.relative_to(root).as_posix() for p in root.rglob('*') if checked(p).is_file()}
    if actual != names | exclusions:
        raise ValueError(f'Extra/missing files: {sorted(actual ^ (names | exclusions))[:12]}')
    print(f'PASS: 第04组 5段/605帧，{len(names)} 个交付文件的SHA与清单一致。')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', type=Path, default=Path(__file__).resolve().parent.parent)
    args = ap.parse_args()
    verify(args.root)
