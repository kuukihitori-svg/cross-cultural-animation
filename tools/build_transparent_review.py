#!/usr/bin/env python3
"""Every final RGBA frame: full canvas plus complete-alpha close-up, on dark gray."""
import argparse
import json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps

def build(root, ids):
    manifest = json.loads((root/'索引'/'manifest.json').read_text(encoding='utf-8-sig'))
    font = ImageFont.truetype('C:/Windows/Fonts/arial.ttf', 17)
    title_font = ImageFont.truetype('C:/Windows/Fonts/arial.ttf', 24)
    results = []
    for clip in manifest['clips']:
        cid = clip['id']
        if ids and cid not in ids:
            continue
        mp = root/'人物透明序列'/cid/'metadata.json'
        if not mp.exists():
            continue
        meta = json.loads(mp.read_text(encoding='utf-8-sig'))
        if meta.get('status')!='complete' or meta.get('version', 0)<4 or not meta.get('transform',{}).get('reference_frame'):
            print(f'SKIP {cid}: final reference export pending', flush=True)
            continue
        directory = root/'审阅'/'透明全帧'/cid
        directory.mkdir(parents=True,exist_ok=True)
        fingerprint = {'layout_version': 4, 'export_version': meta['version'],
                       'completed_at': meta.get('completed_at'), 'transform': meta['transform'],
                       'frame_count': clip['frame_count'], 'detail_method': 'all alpha>=1 components bbox plus 10px margin'}
        stamp = directory/'review_manifest.json'
        if stamp.exists() and json.loads(stamp.read_text(encoding='utf-8-sig')).get('fingerprint')==fingerprint:
            print(f'SKIP {cid}: sheets current',flush=True)
            continue
        canvas_pages, detail_pages, empty_frames = [], [], []
        for start in range(0,clip['frame_count'],30):
            sheet=Image.new('RGB',(1116,1524),(237,241,246))
            draw=ImageDraw.Draw(sheet)
            detail_sheet=Image.new('RGB',(1416,1824),(237,241,246))
            detail_draw=ImageDraw.Draw(detail_sheet)
            draw.text((16,12),f'{cid} ALPHA ALL FRAMES | {start//30+1}/{(clip["frame_count"]+29)//30}',font=title_font,fill=(24,30,40))
            detail_draw.text((16,12),f'{cid} ALPHA DETAIL ALL FRAMES | {start//30+1}/{(clip["frame_count"]+29)//30}',font=title_font,fill=(24,30,40))
            detail_draw.text((16,46),'Complete nonzero-alpha bbox | QA zoom only; delivered PNG unchanged',font=font,fill=(55,62,75))
            canvas_width, canvas_height = meta['transform']['canvas_size']
            draw.text((16,46),f'{canvas_width} x {canvas_height} | fixed 840 px reference height | dark background for edge QA',font=font,fill=(55,62,75))
            for j,item in enumerate(clip['frames'][start:start+30]):
                number=item['frame']
                x,y=16+(j%5)*220,80+(j//5)*240
                dx,dy=16+(j%5)*280,80+(j//5)*290
                with Image.open(root/'人物透明序列'/cid/f'frame_{number:06d}.png') as source:
                    if list(source.size)!=meta['transform']['canvas_size']:
                        raise ValueError(f'{cid} #{number}: PNG canvas differs from metadata')
                    source=source.convert('RGBA')
                    rgba=ImageOps.contain(source,(212,212),Image.Resampling.LANCZOS)
                    bg=Image.new('RGBA',(212,212),(30,34,42,255))
                    bg.alpha_composite(rgba,((212-rgba.width)//2,(212-rgba.height)//2))
                    sheet.paste(bg.convert('RGB'),(x,y))
                    bbox=source.getchannel('A').getbbox()
                    detail_bg=Image.new('RGBA',(256,256),(30,34,42,255))
                    if bbox:
                        left,top,right,bottom=bbox
                        crop=(max(0,left-10),max(0,top-10),min(source.width,right+10),min(source.height,bottom+10))
                        close=ImageOps.contain(source.crop(crop),(256,256),Image.Resampling.LANCZOS)
                        detail_bg.alpha_composite(close,((256-close.width)//2,(256-close.height)//2))
                    else:
                        empty_frames.append(number)
                    detail_sheet.paste(detail_bg.convert('RGB'),(dx,dy))
                draw.text((x,y+214),f'#{number:06d} {item["time_sec"]:.3f}s',font=font,fill=(30,38,50))
                detail_draw.text((dx,dy+258),f'#{number:06d} {item["time_sec"]:.3f}s'+(' EMPTY' if not bbox else ''),font=font,fill=(30,38,50))
            path=directory/f'page_{start//30+1:03d}.jpg'
            sheet.save(path,quality=93,subsampling=0)
            canvas_pages.append(path.relative_to(root).as_posix())
            detail_path=directory/f'detail_{start//30+1:03d}.jpg'
            detail_sheet.save(detail_path,quality=94,subsampling=0)
            detail_pages.append(detail_path.relative_to(root).as_posix())
        current=json.loads(mp.read_text(encoding='utf-8-sig'))
        if (current.get('status')!='complete' or current.get('completed_at')!=meta.get('completed_at') or
                current.get('transform')!=meta.get('transform') or current.get('version')!=meta.get('version')):
            raise RuntimeError(f'{cid}: export changed during contact-sheet generation; rerun after it finishes')
        pages=canvas_pages+detail_pages
        record={'id':cid,'fingerprint':fingerprint,'pages':pages,'canvas_pages':canvas_pages,'detail_pages':detail_pages,
                'frame_count':clip['frame_count'],'empty_frames':empty_frames,
                'background':'dark gray; not part of delivered transparent frames',
                'detail_purpose':'QA only; every alpha>=1 component is included without changing final PNGs'}
        stamp.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        results.append(record)
        print(f'BUILT {cid}: {len(canvas_pages)} canvas + {len(detail_pages)} detail pages / {clip["frame_count"]} frames',flush=True)
    return results

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--out',default='丽兹素材库')
    parser.add_argument('--ids',nargs='*')
    args=parser.parse_args()
    build(Path(args.out).resolve(),set(args.ids) if args.ids else None)
