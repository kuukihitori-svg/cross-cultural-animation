"""Render an existing independent source-mask pack without altering any masks."""
from pathlib import Path
import argparse,json,hashlib,numpy as np
from PIL import Image,ImageDraw,ImageFont
ap=argparse.ArgumentParser();ap.add_argument('tracking');ap.add_argument('kind');args=ap.parse_args()
lib=Path('丽兹素材库').resolve();sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
out=Path(args.tracking).resolve();raw=out;md=json.loads((out/'manifest.json').read_text(encoding='utf8'));cid=md['clip_id']
pd={'objects':[{'object_id':x} for x in sorted(set(e['object_id'] for e in md['candidates']))]}
helper=lib/'.cache/render_own_source_tracks.py'
tail='ins=out/'+helper.read_text(encoding='utf8').split('ins=out/',1)[1]
count=json.loads((lib/f'人物透明序列/{cid}/metadata.json').read_text(encoding='utf8'))['frame_count']
tail=tail.replace('range(1,122)',f'range(1,{count+1})')
exec(compile(tail,str(helper),'exec'))
