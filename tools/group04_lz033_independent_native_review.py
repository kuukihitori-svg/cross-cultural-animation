"""Read-only LZ033 final native RGB crops for an independent reviewer.

Requires the producer's final metadata SHA. Creates review previews/evidence only;
never edits Source, masks, canonical, output frames, or acceptance.
"""
from pathlib import Path
import argparse
import hashlib
import json
import math
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT/'丽兹素材库'
TARGET = LIB/'统一校色/v1'


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def read(p):
    return json.loads(Path(p).read_text(encoding='utf8'))


def flat(im):
    bg = Image.new('RGB', im.size, (225, 224, 234))
    bg.paste(im, mask=im.getchannel('A'))
    return bg


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--metadata-sha', required=True)
    ap.add_argument('--semantic', default='source_semantic_v17')
    ap.add_argument('--tag', default='v17')
    args = ap.parse_args()
    assert args.tag.replace('_', '').isalnum() and args.semantic.startswith('source_semantic_v')
    assert '/' not in args.semantic and '\\' not in args.semantic
    mp = TARGET/'人物透明序列/LZ033/metadata.json'
    assert sha(mp) == args.metadata_sha, 'Output still changing / wrong version'
    m = read(mp)
    assert m['frame_count'] == m['source_frame_count'] == 121
    assert [r['frame'] for r in m['frames']] == list(range(1, 122))
    config = TARGET/m['config_path']
    assert sha(config) == m['config_sha256']
    semantic = LIB/'.cache/sam2-local/config_candidates/LZ033'/args.semantic
    cfg = read(config)['clips']['LZ033']
    bound = cfg['native_source_material_tracking']
    assert sha(semantic/'manifest.json') == bound['semantic_manifest_sha256']
    dest = TARGET/'审阅/人工复核工作'/('LZ033_independent_lz023_native_'+args.tag)
    dest.mkdir(exist_ok=False)
    font = ImageFont.truetype('C:/Windows/Fonts/arial.ttf', 17)
    scale = m['transform']['scale']; tx, ty = m['transform']['translation']
    rows, pages = [], []
    groups = {k: [] for k in ('gold_upper', 'boots_all', 'risk_native', 'turning_whole')}

    def normalized(box):
        return (math.floor(box[0]*scale+tx), math.floor(box[1]*scale+ty),
                math.ceil(box[2]*scale+tx), math.ceil(box[3]*scale+ty))

    def draw_pair(n, view, box, source_box=None, crop_mask_bindings=None):
        oldp = LIB/f'人物透明序列/LZ033/frame_{n:06}.png'
        newp = TARGET/f'人物透明序列/LZ033/frame_{n:06}.png'
        assert sha(oldp) == m['frames'][n-1]['source_rgba_sha256']
        assert sha(newp) == m['frames'][n-1]['output_rgba_sha256']
        a = Image.open(oldp).convert('RGBA'); b = Image.open(newp).convert('RGBA')
        assert a.getchannel('A').tobytes() == b.getchannel('A').tobytes()
        w,h = box[2]-box[0],box[3]-box[1]
        pair = Image.new('RGB', (w*2+12,h+30), 'white')
        ImageDraw.Draw(pair).text((4,5),f'LZ033 #{n:03} {view} native 1:1 | original / final',font=font,fill='black')
        pair.paste(flat(a.crop(box)),(0,30));pair.paste(flat(b.crop(box)),(w+12,30))
        row = {'frame': n, 'view': view, 'normalized_crop': list(box), 'source_crop': source_box,
               'source_rgba_sha256': sha(oldp), 'output_rgba_sha256': sha(newp),
               'source_frame_sha256': sha(LIB/f'.cache/frames/LZ033/frame_{n:06}.png'),
               'crop_mask_bindings': crop_mask_bindings or []}
        rows.append(row);groups[view].append((n,pair))

    for n in range(1,122):
        for view, materials, padding in [('gold_upper', ['jacket'], 14),
                                          ('boots_all', ['brown_boot','navy_boot'], 12)]:
            masks = []; bindings = []
            for name in materials:
                p = semantic/f'{name}_{n:06}.png';masks.append(np.asarray(Image.open(p))>127)
                bindings.append({'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p)})
            y,x = np.where(np.logical_or.reduce(masks))
            box = [max(0,int(x.min())-padding),max(0,int(y.min())-padding),
                   min(1280,int(x.max())+padding+1),min(720,int(y.max())+padding+1)]
            draw_pair(n,view,normalized(box),box,bindings)
        if n%30==0:print(n,'/121 native crops',flush=True)
    risks = [(51,(558,267,649,374)),(50,(552,265,650,377)),(52,(552,265,650,377)),
             (71,(430,180,520,326)),(70,(430,180,525,330)),(72,(425,180,525,330)),
             (91,(402,235,522,348)),(90,(402,235,522,348)),(92,(402,235,522,348))]
    for n,box in risks:draw_pair(n,'risk_native',normalized(box),list(box))
    for n in (1,16,31,36,41,46,56,61,66,76,81,86,96,101,111,121):
        a=np.asarray(Image.open(LIB/f'人物透明序列/LZ033/frame_{n:06}.png'))[...,3]>8
        y,x=np.where(a);box=(max(0,int(x.min())-12),max(0,int(y.min())-12),
                            min(a.shape[1],int(x.max())+13),min(a.shape[0],int(y.max())+13))
        draw_pair(n,'turning_whole',box)
    for view,cards in groups.items():
        folder=dest/view;folder.mkdir()
        # All crops retain native normalized pixels. Fixed grid padding never scales.
        perpage=4 if view in ('gold_upper','boots_all') else 1
        cols=2 if perpage==4 else 1
        for i in range(0,len(cards),perpage):
            batch=cards[i:i+perpage];cw=max(im.width for _,im in batch);ch=max(im.height for _,im in batch)
            sheet=Image.new('RGB',(cw*cols,ch*math.ceil(len(batch)/cols)),(250,250,252))
            for j,(n,im) in enumerate(batch):sheet.paste(im,((j%cols)*cw,(j//cols)*ch))
            p=folder/f'page_{i//perpage+1:03}.png';sheet.save(p)
            pages.append({'view':view,'frames':[n for n,_ in batch],'path':p.relative_to(ROOT).as_posix(),'sha256':sha(p)})
    assert sha(mp)==args.metadata_sha and sha(config)==m['config_sha256'], 'Version changed during render'
    data={'clip_id':'LZ033','status':'rendered_pending_actual_independent_review',
          'metadata_sha256':sha(mp),'recipe_sha256':m['config_sha256'],
          'source_metadata_sha256':m['source_metadata_sha256'],
          'semantic_manifest_sha256':sha(semantic/'manifest.json'),'helper_sha256':sha(__file__),
          'method':'1:1 normalized pixel crops, no rescaling; old/final RGBA on same gray background. Masks set crop extent only and are not proof of actual material correctness.',
          'frames':rows,'pages':pages}
    (dest/'manifest.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print(dest,len(pages),'pages rendered; actual review still pending',flush=True)


if __name__=='__main__':main()
