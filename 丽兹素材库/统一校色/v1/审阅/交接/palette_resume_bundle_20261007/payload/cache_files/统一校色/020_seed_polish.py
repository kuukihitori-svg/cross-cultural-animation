from pathlib import Path
import sys,json,hashlib,copy,cv2,numpy as np
from PIL import Image,ImageDraw
L=Path('丽兹素材库').resolve();I=L/'.cache/sam2-local/prompts/LZ020/image_10df3613e1cd';O=L/'.cache/sam2-local/prompts/LZ020/polished';O.mkdir(parents=True,exist_ok=True);M=json.loads((I/'prompts.json').read_text(encoding='utf8'));H=lambda p:hashlib.sha256(p.read_bytes()).hexdigest();N=[1,12,24,36,48,60,73,84,97]
# These source-native boundaries follow the actually viewed arm/head grids.
# They remain candidates until all regenerated native pairs are inspected.
CF={1:[[[794,333],[805,335],[821,341],[832,350],[830,363],[824,377],[820,374],[813,369],[800,363],[792,361],[788,362],[789,346]],[[981,347],[991,341],[1006,336],[1014,337],[1019,347],[1020,362],[1012,370],[1003,374],[996,378],[991,372],[984,366],[976,366],[974,358]]],12:[[[715,332],[725,327],[741,332],[755,339],[768,347],[766,359],[757,373],[750,369],[742,365],[728,358],[716,352]],[[935,348],[947,339],[959,334],[967,335],[973,347],[973,362],[963,369],[953,378],[947,379],[942,370],[931,365],[928,357]]],24:[[[612,336],[620,337],[635,345],[645,353],[642,367],[636,379],[633,380],[628,375],[619,370],[609,367],[604,369],[601,365],[603,348]]],36:[[[386,340],[399,335],[416,336],[426,340],[429,350],[429,365],[422,369],[416,368],[408,370],[402,375],[396,377],[390,371],[382,366],[379,358],[379,349]]],48:[[[142,331],[148,336],[158,341],[174,347],[182,348],[181,360],[173,374],[170,377],[166,373],[158,368],[144,362],[139,358],[136,352],[137,340]],[[336,351],[349,344],[363,336],[371,333],[375,339],[382,352],[381,364],[376,368],[369,368],[359,374],[355,377],[347,378],[342,371],[333,366],[332,359]]],60:[[[391,338],[397,341],[405,349],[421,356],[432,357],[431,371],[425,381],[412,383],[400,378],[392,373],[387,364],[387,349]],[[501,355],[514,344],[526,338],[535,338],[541,348],[545,362],[538,370],[529,373],[521,382],[515,387],[509,383],[501,374],[495,364]]],73:[[[701,336],[718,337],[736,340],[744,349],[742,364],[736,379],[730,382],[724,377],[716,374],[704,372],[696,367],[694,356],[695,345]]],84:[[[811,337],[824,339],[840,347],[849,355],[846,369],[838,380],[834,379],[830,374],[822,370],[811,367],[805,361],[806,349]],[[995,337],[1009,329],[1024,326],[1032,330],[1038,342],[1041,355],[1038,358],[1032,360],[1024,362],[1018,370],[1014,375],[1007,372],[1000,367],[991,359],[989,350]]]};CF[97]=CF[1]
FROI={1:(866,108,945,194),12:(803,111,889,198),24:(557,118,630,195),36:(308,116,382,195),48:(281,131,300,174),60:(461,118,525,199),73:(741,105,820,195),84:(880,106,953,195),97:(866,108,945,194)}
EYES={1:[(887,144,9,8),(918,144,10,8)],12:[(825,149,8,8),(853,149,9,8)],24:[(586,149,8,8)],36:[(332,148,8,9)],48:[],60:[(506,149,8,9)],73:[(789,142,10,9)],84:[(901,143,9,8),(933,143,10,8)],97:[(887,144,9,8),(918,144,10,8)]}
KROI={1:[(836,537,889,617),(913,538,964,617)],12:[(790,533,853,614),(846,538,918,621)],24:[(509,535,574,615),(585,542,660,626)],36:[(260,533,320,616),(328,545,415,627)],48:[],60:[(417,569,477,626),(517,530,572,612)],73:[(763,533,809,614),(801,534,844,611)],84:[(851,535,907,616),(933,534,985,617)],97:[(836,537,889,617),(913,538,964,617)]}
HROI={1:[(1028,431,1075,478)],12:[(985,432,1034,485)],24:[(543,428,596,483)],36:[(410,439,455,486)],48:[],60:[],73:[(838,429,883,487)],84:[(1067,421,1112,477)],97:[(1028,431,1075,478)]}
COLLAR={1:[[[879,181],[890,190],[901,194],[918,183],[921,201],[920,210],[910,214],[895,211],[879,209],[877,198]]],12:[[[817,187],[826,195],[840,201],[859,188],[860,205],[854,216],[836,220],[820,214],[816,203]]],24:[[[590,185],[599,190],[617,184],[617,198],[606,210],[594,217],[583,210],[586,195]]],36:[[[347,182],[359,188],[375,183],[376,195],[362,205],[348,215],[341,211],[342,198]]],48:[],60:[[[469,186],[479,193],[480,204],[486,209],[483,211],[471,198]]],73:[[[758,180],[771,187],[782,185],[778,200],[779,214],[768,213],[756,206],[751,194]]],84:[[[893,181],[908,193],[926,190],[933,181],[935,200],[931,213],[909,217],[895,210],[891,197]]],97:[[[879,181],[890,190],[901,194],[918,183],[921,201],[920,210],[910,214],[895,211],[879,209],[877,198]]]}
BBOUND={1:[[[886,205],[902,208],[918,203],[929,219],[941,235],[952,249],[947,259],[928,269],[904,281],[884,273],[865,257],[855,248],[864,235],[880,225]]],12:[[[822,207],[842,213],[855,205],[869,222],[880,247],[887,263],[875,275],[854,286],[827,282],[807,270],[788,260],[780,248],[792,232],[811,225]]],24:[[[587,206],[592,216],[589,226],[589,240],[600,245],[585,251],[567,260],[547,271],[531,281],[529,263],[536,247],[557,231],[574,220]]],36:[[[341,207],[347,216],[342,231],[346,242],[360,248],[342,254],[320,264],[297,275],[293,263],[301,246],[320,230],[334,219]]],48:[],60:[[[494,222],[503,231],[516,236],[526,236],[536,243],[539,247],[536,253],[523,255],[523,260],[516,256],[508,250],[501,244]],[[480,205],[487,211],[499,222],[501,228],[496,226],[489,217],[482,213]]],73:[[[771,207],[781,215],[789,232],[805,239],[822,254],[833,269],[829,280],[812,273],[793,262],[773,256],[756,248],[758,236],[769,227]]],84:[[[905,204],[924,207],[939,205],[951,222],[968,244],[965,259],[947,269],[923,282],[905,277],[880,262],[867,249],[877,234],[895,224]]],97:[[[886,205],[902,208],[918,203],[929,219],[941,235],[952,249],[947,259],[928,269],[904,281],[884,273],[865,257],[855,248],[864,235],[880,225]]]}
# Real upper coat patches missing from several initial SAM proposals.
COAT_POS={1:[],12:[],24:[(614,240),(631,247)],36:[(381,232),(397,244)],48:[(168,247),(325,248)],60:[(475,232),(451,226),(529,263)],73:[(742,236),(754,242),(796,274)],84:[],97:[]}
SK_ENV={1:[[835,383],[972,383],[1073,641],[745,641]],12:[[775,388],[914,388],[1042,642],[742,642]],24:[[540,381],[644,381],[836,630],[489,630]],36:[[286,383],[431,383],[591,630],[246,630]],48:[[187,365],[330,365],[395,636],[91,636]],60:[[418,386],[548,386],[595,638],[250,638]],73:[[704,389],[822,389],[866,627],[556,627]],84:[[859,384],[985,384],[1045,627],[738,627]],97:[[835,383],[972,383],[1073,641],[745,641]]}
def poly(polys,shape):
 m=np.zeros(shape,np.uint8)
 if polys:cv2.fillPoly(m,[np.asarray(p,np.int32) for p in polys],1)
 return m>0
def fill(m):
 cs,_=cv2.findContours(m.astype(np.uint8),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE);o=np.zeros_like(m,np.uint8);cv2.fillPoly(o,cs,1);return o>0
def skin_local(rgb,roi):
 x0,y0,x1,y1=roi;im=rgb[y0:y1,x0:x1];r,g,b=[im[...,i].astype(float) for i in range(3)];v=im.max(-1);train=(r>105)&(r>g+25)&(r>b+28)&(g>b-5);neg=((b>r-2)&(b>g+6))|((v>170)&((r-g)<23))|(v<40)
 gc=np.full(im.shape[:2],cv2.GC_PR_FGD,np.uint8);gc[neg]=cv2.GC_BGD;gc[train]=cv2.GC_FGD;gc[:1]=gc[-1:]=gc[:,:1]=gc[:,-1:]=cv2.GC_BGD
 if not train.any():return np.zeros(im.shape[:2],bool)
 cv2.grabCut(cv2.cvtColor(im,cv2.COLOR_RGB2BGR),gc,None,np.zeros((1,65)),np.zeros((1,65)),5,cv2.GC_INIT_WITH_MASK);sel=(gc==cv2.GC_FGD)|(gc==cv2.GC_PR_FGD);K,C,st,_=cv2.connectedComponentsWithStats(sel.astype(np.uint8));ks={int(k) for k in np.unique(C[train]) if k and st[k,4]>=5};return np.isin(C,list(ks))
def expand(rgb,alpha,seed,exclude,box,points=(),pad=41):
 x0,y0,x1,y1=box;x0=max(0,x0);y0=max(0,y0);x1=min(rgb.shape[1],x1);y1=min(rgb.shape[0],y1);im=rgb[y0:y1,x0:x1];sm=seed[y0:y1,x0:x1];scope=cv2.dilate(sm.astype(np.uint8),np.ones((pad,pad),np.uint8))>0;gc=np.full(sm.shape,cv2.GC_BGD,np.uint8);gc[scope]=cv2.GC_PR_FGD;gc[sm]=cv2.GC_FGD
 for x,y in points:
  if x0<=x<x1 and y0<=y<y1:cv2.circle(gc,(x-x0,y-y0),3,cv2.GC_FGD,-1)
 gc[(alpha[y0:y1,x0:x1]<30)|exclude[y0:y1,x0:x1]]=cv2.GC_BGD;gc[:1]=gc[-1:]=gc[:,:1]=gc[:,-1:]=cv2.GC_BGD
 if not np.any(gc==cv2.GC_FGD):return seed
 cv2.grabCut(cv2.cvtColor(im,cv2.COLOR_RGB2BGR),gc,None,np.zeros((1,65)),np.zeros((1,65)),5,cv2.GC_INIT_WITH_MASK);out=seed.copy();out[y0:y1,x0:x1]=(gc==cv2.GC_FGD)|(gc==cv2.GC_PR_FGD);return out
def bow_local(rgb,bound):
 m=poly(bound,rgb.shape[:2]);yy,xx=np.where(m)
 if not len(xx):return m
 box=(int(xx.min())-5,int(yy.min())-5,int(xx.max())+6,int(yy.max())+6);x0,y0,x1,y1=box;im=rgb[y0:y1,x0:x1];scope=m[y0:y1,x0:x1];r,g,b=[im[...,i].astype(float) for i in range(3)];v=im.max(-1);train=scope&(v>169)&(abs(r-b)<28)&(r-g<52);neg=~scope|((b>r+25)&(v<202))|(v<75);gc=np.full(scope.shape,cv2.GC_PR_FGD,np.uint8);gc[neg]=cv2.GC_BGD;gc[train]=cv2.GC_FGD;gc[:1]=gc[-1:]=gc[:,:1]=gc[:,-1:]=cv2.GC_BGD
 if train.any():cv2.grabCut(cv2.cvtColor(im,cv2.COLOR_RGB2BGR),gc,None,np.zeros((1,65)),np.zeros((1,65)),5,cv2.GC_INIT_WITH_MASK)
 out=np.zeros_like(m);out[y0:y1,x0:x1]=(gc==cv2.GC_FGD)|(gc==cv2.GC_PR_FGD);return fill(out)
objs=copy.deepcopy(M['objects']);records=[]
for o in objs:o['prompts']=[]
names=[o['region'] for o in objs]
for n in N:
 src=L/f'.cache/frames/LZ020/frame_{n:06}.png';rgb=np.array(Image.open(src).convert('RGB'));alpha=np.array(Image.open(L/f'.cache/alpha/LZ020/frame_{n:06}.png'));shape=alpha.shape;yy=np.arange(shape[0])[:,None];P={name:(np.array(Image.open(I/f'{n:06}_{name}.png'))>127 if (I/f'{n:06}_{name}.png').exists() else np.zeros(shape,bool)) for name in names}
 fr=np.zeros(shape,bool);x0,y0,x1,y1=FROI[n];fr[y0:y1,x0:x1]=skin_local(rgb,FROI[n]);P['face']=(fill(P['face'])|fr)&(alpha>20)
 for x,y,rx,ry in EYES[n]:cv2.ellipse(P['face'].view(np.uint8),(x,y),(rx,ry),0,0,360,1,-1)
 if n==48:P['face']=poly([[[291,136],[294,138],[293,148],[293,157],[291,165],[288,168],[287,157],[288,147],[289,140]]],shape)&(alpha>20)
 P['bow']=bow_local(rgb,BBOUND[n])|poly(COLLAR[n],shape);P['cuffs']=poly(CF[n],shape)&(alpha>20)
 knees=np.zeros(shape,bool);fingers=np.zeros(shape,bool)
 for roi in KROI[n]:x0,y0,x1,y1=roi;knees[y0:y1,x0:x1]|=skin_local(rgb,roi)
 for roi in HROI[n]:x0,y0,x1,y1=roi;fingers[y0:y1,x0:x1]|=skin_local(rgb,roi)
 P['knees']=knees&(alpha>20);P['fingers']=fingers&(alpha>20)
 for name in ['brown_boot','navy_boot']:
  p=next(q for o in M['objects'] if o['region']==name for q in o['prompts'] if q['frame']==n);seed=fill(P[name]);pts=p['actual_source_spec']['positive'];ex=P['knees']|P['navy_boot' if name=='brown_boot' else 'brown_boot'];P[name]=expand(rgb,alpha,seed,ex,p['source_crop'],pts,71)&(alpha>20)&~ex
 P['gloves']&=~P['cuffs']&~P['fingers'];p=next(q for o in M['objects'] if o['region']=='gloves' for q in o['prompts'] if q['frame']==n);pts=p['actual_source_spec']['positive'];gseed=fill(P['gloves'])
 if n==36:
  # The far hand is visible in the actual source, though SAM missed it.
  for x,y in [(273,429),(265,445),(260,457)]:cv2.circle(gseed.view(np.uint8),(x,y),4,1,-1)
 P['gloves']=expand(rgb,alpha,gseed,P['cuffs']|P['fingers'],p['source_crop'],pts,61)&(alpha>20)&~P['cuffs']&~P['fingers']
 # Above the neck, the explicitly observed alpha silhouette is head/hair;
 # actual face/eye/collar supports remove those distinct source surfaces.
 P['hair']=(fill(P['hair'])|((alpha>20)&(yy<185 if n!=48 else yy<195)))&~P['face']&~P['bow']
 p=next(q for o in M['objects'] if o['region']=='jacket' for q in o['prompts'] if q['frame']==n);P['jacket']=expand(rgb,alpha,fill(P['jacket']),P['hair']|P['bow']|P['face']|P['cuffs'],p['source_crop'],p['actual_source_spec']['positive']+COAT_POS[n],101)&~P['hair']&~P['bow']&~P['cuffs']
 p=next(q for o in M['objects'] if o['region']=='hair' for q in o['prompts'] if q['frame']==n);P['hair']=expand(rgb,alpha,P['hair'],P['jacket']|P['face']|P['bow']|P['cuffs'],p['source_crop'],p['actual_source_spec']['positive'],65)&~P['jacket']&~P['face']&~P['bow']
 # The physical lower cloth envelope was explicitly identified in each
 # original pose. It retains real rear cloth beyond the missed cold SAM
 # patches, subtracting independent true hand/knee/boot source supports.
 cloth=fill(P['skirt'])|(poly([SK_ENV[n]],shape)&(alpha>20));P['skirt']=cloth&~P['jacket']&~P['cuffs']&~P['gloves']&~P['fingers']&~P['knees']&~P['brown_boot']&~P['navy_boot']
 P['jacket']&=~P['hair']&~P['bow']&~P['face']&~P['cuffs'];P['hair']&=~P['face']&~P['bow']&~P['cuffs']
 for o in objs:
  name=o['region'];mp=O/f'{n:06}_{name}.png';Image.fromarray(P[name].astype(np.uint8)*255).save(mp);oldp=next((q for oldo in M['objects'] if oldo['region']==name for q in oldo['prompts'] if q['frame']==n),None)
  if oldp:b=oldp['source_crop']
  elif name=='bow' and n==60:b=[455,178,563,282]
  elif n==48 and name=='bow':b=[215,185,330,269]
  elif n==48 and name=='knees':b=[145,563,361,656]
  else:raise ValueError((n,name))
  crop=rgb[b[1]:b[3],b[0]:b[2]];overlay=crop.copy();eligible=P[name][b[1]:b[3],b[0]:b[2]];overlay[eligible]=(overlay[eligible]*.55+np.array([20,230,130])*.45).astype(np.uint8);w,h=crop.shape[1]*3,crop.shape[0]*3;page=Image.new('RGB',(w*2+12,h+24),'white');page.paste(Image.fromarray(crop).resize((w,h),Image.Resampling.NEAREST),(0,24));page.paste(Image.fromarray(overlay).resize((w,h),Image.Resampling.NEAREST),(w+12,24));ImageDraw.Draw(page).text((3,3),f'LZ020 #{n} {name} native original / refined source candidate',fill='black');pp=O/f'{n:06}_{name}_inspect.png';page.save(pp);records.append({'frame':n,'region':name,'mask_sha256':H(mp),'inspect_path':str(pp),'inspect_sha256':H(pp),'source_sha256':H(src),'source_crop':b})
  o['prompts'].append({'frame':n,'mask_path':str(mp),'sha256':H(mp),'source_sha256':H(src),'source_crop':b,'source_annotation':'Refined from actual native original and initial proposed mask. Explicit material ROI, actual CF/ear/white collar/visibility polygons; requires actual final seed visual review.'})
 print(n,'refined source seeds prepared',flush=True)
out={'clip_id':'LZ020','status':'refined_source_candidates_pending_actual_all_90_inspection','objects':objs,'initial_prompt_manifest_sha256':H(I/'prompts.json'),'source_frames_actual_viewed':N,'tool_sha256':H(Path(__file__)),'records':records};(O/'prompts.json').write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf8');print(O)
