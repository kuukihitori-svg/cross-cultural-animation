from pathlib import Path
import json,hashlib
L=Path('丽兹素材库');I=L/'.cache/sam2-local/prompts/LZ020/image_10df3613e1cd';H=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();M=json.loads((I/'prompts.json').read_text(encoding='utf8'));pages=[]
for o in M['objects']:
 for p in o['prompts']:
  q=I/f'{p["frame"]:06}_{o["region"]}_inspect.png';pages.append({'frame':p['frame'],'region':o['region'],'path':q.relative_to(L).as_posix(),'sha256':H(q)})
assert len(pages)==87
j={'clip_id':'LZ020','status':'source_candidates_need_correction','actual_source_frames_viewed':[1,12,24,36,48,60,73,84,97],'prompt_manifest_sha256':H(I/'prompts.json'),'all_87_raw_source_candidate_pages_actually_viewed':pages,'issues':['1/84/97脸部眉上额头与眼区域漏保护，36耳颈漏保护；48真实耳以源坐标289150为准，耳下面发片不能作肤色。','转侧24/36/73蓬袖上部漏选，48背肩及60肩领边漏选，需要源真实上衣正点/轮廓修复。','1/97袖口外灰紫侧、24整体袖口、36灰侧存在漏选，全部实际手描亮面/回折面。','白领蝴蝶结候选常误包含邻接前发，同时漏立领；背向48无领结，60仅露细白边须独立手绘，不能从正面复制。','36远侧垂手候选全漏，1/12/73/84/97手套候选混入裸指；源真手/裸指分开。','36棕靴角色漏蓝色靴筒，48棕靴暗侧、60棕靴尖、73后靴上缘漏支持，按实际肢体/轮廓补齐，不用原色定角色。','1/36/60/73/84/97裸膝暗影或高光漏；真实后裙及蓝色裙内层多处漏选，要保留实际分离布片。'],'pixel_engine_changed':False}
(L/'.cache/统一校色/020_actual_raw_source_review.json').write_text(json.dumps(j,ensure_ascii=False,indent=2)+'\n',encoding='utf8');print('87 actual raw source pages bound')
