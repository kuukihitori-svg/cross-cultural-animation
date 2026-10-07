from pathlib import Path
import json
lib=Path('丽兹素材库').resolve()
D={1:([219,194,321,283],[[266,202],[248,237],[289,236],[260,256],[274,271]],[[270,181],[229,228],[306,242],[267,307],[334,266]]),31:([263,195,354,294],[[299,211],[296,238],[318,266],[334,269]],[[308,185],[277,221],[316,314],[359,259]]),61:([415,192,511,267],[[448,205],[454,232],[479,239],[492,250]],[[459,172],[437,231],[454,277],[513,260]]),91:([279,199,355,277],[[342,211],[298,254],[305,252]],[[316,180],[315,230],[332,281],[358,246]])};D[121]=D[1]
seeds=[]
for n,(box,pos,neg) in D.items():seeds.append({'frame':n,'object_id':9,'region':'true_visible_white_bow_collar_lapels','material':'protected_white_bow','box':box,'positive':pos,'negative':neg,'crop_pad':12})
out=lib/'.cache/sam2-local/owned016_white_bow_specs.json';out.write_text(json.dumps({'status':'explicit_true_source_bow_points_pending_image_candidates','clips':[{'clip_id':'LZ016','seeds':seeds}]},ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(out)
