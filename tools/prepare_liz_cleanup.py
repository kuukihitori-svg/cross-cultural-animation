"""Prepare a bounded, content-preserving cleanup plan; this script never deletes."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / '丽兹素材库'
STAGING = ROOT / '任务拆分暂存'
ARCHIVE = ROOT / '任务归档'
WORK = ARCHIVE / '清理核对'
ROOTS = [LIB, STAGING, Path('D:/丽兹校色任务/01_回旋与举指'),
         Path('D:/丽兹校色任务/02_连转与折返'), Path('D:/丽兹校色任务/03_提裙与持帽'),
         Path('D:/丽兹校色任务/04_旋转与风裙'), Path('D:/丽兹已完成素材_24段')]
FORCED = {'.cache', '__pycache__', '材质标注', '算法快照', 'node_modules', '.venv'}
DOCUMENT_EXTENSIONS = {'.json', '.txt', '.md', '.csv', '.tsv'}
DELETABLE_EXTENSIONS = {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.tif', '.tiff',
                        '.mp4', '.avi', '.mkv', '.ffconcat', '.npy', '.npz', '.pkl', '.pickle',
                        '.gz', '.zip', '.7z', '.pyc', '.log', '.tmp', '.temp', '.bak', '.html',
                        '.py', '.ps1', '.bat', '.cmd', '.cjs', '.js', '.sh', '.css'}


def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def need(ok, text):
    if not ok:
        raise ValueError(text)


def write(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding='utf-8')


def reparse(p):
    return p.is_symlink() or (p.is_dir() and p.is_junction())


def forced_dir(p, root):
    return p.name in FORCED or p.name.endswith('蒙版') or (p.name == 'tools' and root != LIB)


def scan_tree(path):
    count = size = 0
    for base, dirs, files in os.walk(path, followlinks=False):
        for name in dirs + files:
            p = Path(base) / name
            need(not reparse(p), f'Reparse point prevents cleanup: {p}')
        count += len(files)
        size += sum((Path(base) / n).stat().st_size for n in files)
    return count, size


def main():
    inv = read(WORK / '透明视频完整盘点_子任务.json')
    # Archive small provenance/index documents before removing the duplicate staging tree.
    archived_documents = []
    for base, dirs, files in os.walk(STAGING, followlinks=False):
        dirs[:] = [d for d in dirs if d not in FORCED and not d.endswith('蒙版') and d != 'tools']
        for name in files:
            p = Path(base) / name
            need(not reparse(p), f'Unexpected link: {p}')
            if p.suffix.lower() not in DOCUMENT_EXTENSIONS:
                continue
            out = ARCHIVE / '工程清理前索引/暂存' / p.relative_to(STAGING)
            out.parent.mkdir(parents=True, exist_ok=True)
            digest = sha(p)
            if out.exists():
                need(sha(out) == digest, f'Existing index backup differs: {out}')
            else:
                shutil.copy2(p, out)
            need(sha(out) == digest, f'Index backup copy failed: {p}')
            archived_documents.append({'source': str(p), 'path': str(out), 'sha256': digest, 'bytes': out.stat().st_size})
    write(WORK / '暂存索引保全.json', {'status': 'passed', 'files': archived_documents})
    print(f'Archived {len(archived_documents)} index/provenance documents.', flush=True)

    operations = []
    protected = []
    kept_unknown = []

    def protect(p, reason):
        protected.append({'path': str(p), 'bytes': p.stat().st_size, 'reason': reason})

    def visit(directory, root):
        need(not reparse(directory), f'Unexpected directory link: {directory}')
        # Raw originals and reference images are explicitly outside the cleanup scope.
        if directory.name in {'原始视频', '命名视频', '参考'}:
            for base, dirs, files in os.walk(directory, followlinks=False):
                for name in dirs + files:
                    need(not reparse(Path(base) / name), f'Unexpected reference/original link: {name}')
                for name in files:
                    protect(Path(base) / name, 'original_or_reference')
            return
        if directory == STAGING or (directory != root and forced_dir(directory, root)):
            count, size = scan_tree(directory)
            operations.append({'path': str(directory), 'kind': 'tree', 'files': count, 'bytes': size,
                               'reason': 'task_staging' if directory == STAGING else 'working_cache_masks_or_recipes'})
            print(f'Planned tree: {directory} ({count} files, {size / 1e9:.2f} GB)', flush=True)
            return
        for p in directory.iterdir():
            need(not reparse(p), f'Unexpected link: {p}')
            if p.is_dir():
                visit(p, root)
                continue
            ext = p.suffix.lower()
            if ext in {'.webm', '.mov'}:
                protect(p, 'transparent_video')
            elif ext in DOCUMENT_EXTENSIONS or p.name == 'index.html' or p.name == '第01组.html':
                protect(p, 'index_metadata_or_record')
            elif p.name == '原始四视图.png':
                protect(p, 'original_reference')
            elif ext in DELETABLE_EXTENSIONS:
                operations.append({'path': str(p), 'kind': 'file', 'files': 1,
                                   'bytes': p.stat().st_size, 'reason': 'frames_review_images_or_preview'})
            else:
                protect(p, 'unclassified_preserved')
                kept_unknown.append(str(p))

    for root in ROOTS:
        need(root.is_dir() and root.resolve() == root, f'Unexpected root: {root}')
        print(f'Planning cleanup within {root}', flush=True)
        visit(root, root)

    trees = [Path(r['path']) for r in operations if r['kind'] == 'tree']
    files_to_delete = {r['path'] for r in operations if r['kind'] == 'file'}

    def deleted(p):
        return str(p) in files_to_delete or any(p.is_relative_to(t) for t in trees)

    retained_video_copies = [v for v in inv['files'] if not deleted(Path(v['path']))]
    retained_hashes = {v['sha256'] for v in retained_video_copies}
    need(retained_hashes == {v['sha256'] for v in inv['files']}, 'Cleanup would lose unique transparent video content')
    # Keep external final-video directories in the protected-content check too.
    present = {r['path'] for r in protected}
    for v in retained_video_copies:
        if v['path'] not in present:
            protected.append({'path': v['path'], 'bytes': int(v['bytes']), 'reason': 'external_transparent_video'})
            present.add(v['path'])
    for p in archived_documents:
        protected.append({'path': p['path'], 'bytes': p['bytes'], 'reason': 'archived_index'})

    def bind(row):
        row['sha256'] = sha(Path(row['path']))
        return row

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(bind, protected))
    for v in retained_video_copies:
        bound = next(r for r in protected if r['path'] == v['path'])
        need(bound['sha256'] == v['sha256'], f"Retained video changed: {v['path']}")
    # The latest v6 metadata must already have been rescued from its cache.
    v6 = LIB / '单段修正/LZ034/20261008_resume_v6/metadata.json'
    need(v6.is_file() and sha(v6) == 'fdd5d711b28011871c9b8438557080dc7b180154dc245ad70e4cda66d3901a09',
         'Latest LZ034 metadata has not been preserved outside cache')
    need(not any(deleted(Path(r['path'])) for r in protected), 'Protected path intersects deletion plan')
    plan = {'status': 'prepared', 'created_at': datetime.now(timezone.utc).isoformat(),
            'authorization': '用户要求保留所有透明视频和索引，删除中间工程；并确认删除PNG序列、蒙版、审阅截图、缓存和四组重复工程，保留原始视频/四视图/其他项目。',
            'allowed_roots': [str(p) for p in ROOTS], 'operations': operations,
            'protected_files': protected, 'retained_video_copies': retained_video_copies,
            'retained_unique_video_contents': len(retained_hashes),
            'delete_file_count': sum(r['files'] for r in operations),
            'delete_logical_bytes': sum(r['bytes'] for r in operations),
            'kept_unclassified_paths': kept_unknown,
            'latest_LZ034_v6_metadata': str(v6), 'drive_free_bytes_before': shutil.disk_usage(ROOT).free}
    write(WORK / '工程清理计划.json', plan)
    print(json.dumps({k: v for k, v in plan.items() if k not in {'operations','protected_files','retained_video_copies','kept_unclassified_paths'}}, ensure_ascii=False, indent=2), flush=True)
    print('Unclassified retained files:', json.dumps(kept_unknown, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
