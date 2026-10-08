"""Read-only final revision previews; visual acceptance is always a separate step."""
from pathlib import Path
import argparse
import hashlib
import json
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT/'丽兹素材库'
TARGET = LIB/'统一校色/v1'


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def read(p):
    return json.loads(Path(p).read_text(encoding='utf-8-sig'))


def bound(p):
    return {'path': p.relative_to(ROOT).as_posix(), 'sha256': sha(p)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--metadata-sha', required=True)
    ap.add_argument('--review-sha', required=True)
    ap.add_argument('--tag', required=True)
    args = ap.parse_args()
    assert args.tag.replace('_', '').isalnum()
    mp = TARGET/'人物透明序列/LZ033/metadata.json'
    rp = TARGET/'审阅/全帧/LZ033/manifest.json'
    assert sha(mp) == args.metadata_sha and sha(rp) == args.review_sha
    m, formal = read(mp), read(rp)
    assert formal['sample_metadata_sha256'] == args.metadata_sha
    olddir = TARGET/'审阅/人工复核工作/LZ033_independent_lz023_native_v17'
    oldrp = olddir/'v17_binding_snapshot/formal_manifest.json'
    oldnp = olddir/'manifest.json'
    oldformal, oldnative = read(oldrp), read(oldnp)
    oldpages = {p['path']: p for p in oldformal['pages']}
    unchanged, changed = [], []
    for row in formal['pages']:
        if row['view'] not in ('upper', 'lower'):
            continue
        assert sha(TARGET/row['path']) == row['sha256']
        old = oldpages[row['path']]
        archived = olddir/'v17_binding_snapshot'/row['view']/Path(row['path']).name
        assert sha(archived) == old['sha256']
        entry = {**row, 'old_sha256': old['sha256'], 'old_archived_path': archived.relative_to(ROOT).as_posix()}
        (unchanged if old['sha256'] == row['sha256'] else changed).append(entry)
    dest = TARGET/'审阅/人工复核工作'/('LZ033_independent_delta_'+args.tag)
    dest.mkdir(exist_ok=False)
    font = ImageFont.truetype('C:/Windows/Fonts/arial.ttf', 20)
    crops = {p['frame']: p for p in oldnative['frames'] if p['view'] == 'boots_all'}
    pages = []
    for n in range(53, 61):
        op = LIB/f'人物透明序列/LZ033/frame_{n:06}.png'
        np = TARGET/f'人物透明序列/LZ033/frame_{n:06}.png'
        f = m['frames'][n-1]
        assert sha(op) == f['source_rgba_sha256'] and sha(np) == f['output_rgba_sha256']
        a, b = Image.open(op).convert('RGBA'), Image.open(np).convert('RGBA')
        assert a.getchannel('A').tobytes() == b.getchannel('A').tobytes()
        box = crops[n]['normalized_crop']
        # Fixed old native bounds, expanded by twelve normalized pixels, retain
        # the actual Source geometry and cannot hide a changed boundary by moving.
        box = [max(0, box[0]-12), max(0, box[1]-12), min(a.width, box[2]+12), min(a.height, box[3]+12)]
        panels = []
        for im in (a,b):
            im = im.crop(box)
            bg = Image.new('RGB', im.size, (225,224,234))
            bg.paste(im, mask=im.getchannel('A'))
            panels.append(bg.resize((bg.width*2,bg.height*2), Image.Resampling.NEAREST))
        w,h = panels[0].size
        page = Image.new('RGB',(2*w+12,h+36),'white')
        ImageDraw.Draw(page).text((5,6),f'LZ033 #{n:03} original | final / fixed native crop x2',font=font,fill='black')
        page.paste(panels[0],(0,36));page.paste(panels[1],(w+12,36))
        pp = dest/f'boots_{n:03}.png';page.save(pp)
        pages.append({**bound(pp),'frame':n,'normalized_crop':box,'source_rgba_path':op.relative_to(ROOT).as_posix(),
                      'source_rgba_sha256':sha(op),'output_rgba_path':np.relative_to(ROOT).as_posix(),
                      'output_rgba_sha256':sha(np)})
    assert sha(mp) == args.metadata_sha and sha(rp) == args.review_sha
    record = {'clip_id':'LZ033','status':'rendered_pending_actual_review','metadata_sha256':args.metadata_sha,
              'review_manifest_sha256':args.review_sha,'old_formal_manifest':bound(oldrp),
              'old_native_manifest':bound(oldnp),'unchanged_formal_pages':unchanged,
              'changed_formal_pages':changed,'boot_pages':pages,'helper':bound(Path(__file__))}
    (dest/'manifest.json').write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'directory':str(dest),'formal_unchanged':len(unchanged),'formal_changed':len(changed),
                      'boots':len(pages),'manifest_sha256':sha(dest/'manifest.json')},ensure_ascii=False))


if __name__ == '__main__':
    main()
