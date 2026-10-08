const fs=require("fs"),path=require("path"),{spawn}=require("child_process");
const sharp=require("C:/Users/24985/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/sharp");
const ffmpeg="D:/文嗡嗡嗡/跨文化动画/.venv/Lib/site-packages/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v7.1.exe";
(async()=>{
 const root=__dirname,source=path.resolve(root,"../images/R02_BMCR_2023_Fig1.png");
 const {data,info}=await sharp(source).ensureAlpha().raw().toBuffer({resolveWithObject:true});
 const bg=[246,236,215],bands=[[83,607],[675,1200],[1268,1791]];
 let removed=0;
 for(let y=0;y<info.height;y++)for(let x=0;x<info.width;x++){
  const p=(y*info.width+x)*4;
  if(x>=32&&x<=2068&&bands.some(([a,b])=>y>=a&&y<=b))continue;
  if(x<20||x>2080||y<15||y>1805){data[p+3]=0;removed++;continue;}
  const strength=Math.max(0,Math.min(1,1-Math.max(data[p]/bg[0],data[p+1]/bg[1],data[p+2]/bg[2])));
  data[p]=0;data[p+1]=0;data[p+2]=0;data[p+3]=strength<.025?0:Math.round(strength*255);
  if(!data[p+3])removed++;
 }
 const cutout=await sharp(data,{raw:info}).png().toBuffer();
 fs.writeFileSync(path.join(root,"第二幕_透明图.png"),cutout);
 const W=1920,H=1080,fps=30,count=150;
 const mov=path.join(root,"第二幕_从小到大_透明.mov"),webm=path.join(root,"第二幕_从小到大_透明.webm");
 const args=["-hide_banner","-y","-f","rawvideo","-pixel_format","rgba","-video_size",W+"x"+H,"-framerate",String(fps),"-i","pipe:0","-an",
 "-c:v","prores_ks","-profile:v","4","-pix_fmt","yuva444p10le","-alpha_bits","16","-qscale:v","11","-threads","2",mov,
 "-an","-c:v","libvpx-vp9","-pix_fmt","yuva420p","-b:v","0","-crf","22","-deadline","good","-cpu-used","4","-row-mt","1","-auto-alt-ref","0","-threads","2",webm];
 const proc=spawn(ffmpeg,args,{windowsHide:true,stdio:["pipe","ignore","pipe"]});
 let log="";proc.stderr.on("data",d=>{log+=d.toString()});
 const done=new Promise((resolve,reject)=>{proc.on("error",reject);proc.on("close",c=>c===0?resolve():reject(Error(log.slice(-5000))))});
 proc.stdin.on("error",()=>{});
 const checkpoints=[];
 for(let n=0;n<count;n++){
  const t=Math.min(1,n/134),e=t*t*(3-2*t),height=Math.round(260+700*e),width=Math.round(height*info.width/info.height);
  const scaled=await sharp(cutout).resize(width,height,{kernel:"lanczos3"}).png().toBuffer();
  const frame=await sharp({create:{width:W,height:H,channels:4,background:{r:0,g:0,b:0,alpha:0}}}).composite([{input:scaled,left:Math.floor((W-width)/2),top:Math.floor((H-height)/2)}]).raw().toBuffer();
  if([0,75,149].includes(n)){const filename="核对帧_"+String(n).padStart(3,"0")+".png";await sharp(frame,{raw:{width:W,height:H,channels:4}}).png().toFile(path.join(root,filename));checkpoints.push({frame:n,width,height,file:filename});}
  if(!proc.stdin.write(frame))await require("events").once(proc.stdin,"drain");
  if(n%30===0)console.log("Encoded input frame "+n+"/"+count);
 }
 proc.stdin.end();await done;
 fs.writeFileSync(path.join(root,"render.log"),log,"utf8");
 const metadata={duration_seconds:5,width:W,height:H,fps,frames:count,animation:"centered smoothstep scale, image height 260 to 960 px over 4.5 s; final 0.5 s hold",background:"transparent alpha; beige outer frame removed, six research panels preserved",source:"../images/R02_BMCR_2023_Fig1.png",attribution:"Skibbe et al., PLOS Biology (2023), Fig. 1. DOI: 10.1371/journal.pbio.3002158. CC BY 4.0.",changes:"Original montage matte removed outside the six scientific panels; labels preserved; image scaled and centered in a video.",removed_background_pixels:removed,checkpoints,files:[mov,webm].map(f=>({name:path.basename(f),bytes:fs.statSync(f).size}))};
 fs.writeFileSync(path.join(root,"制作参数与署名.json"),JSON.stringify(metadata,null,2)+"\n","utf8");
 console.log(JSON.stringify(metadata,null,2));
})().catch(e=>{console.error(e);process.exitCode=1;});
