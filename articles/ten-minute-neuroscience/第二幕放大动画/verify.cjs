const fs=require("fs"),path=require("path"),{pathToFileURL}=require("url");
const sharp=require("C:/Users/24985/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/sharp");
const {chromium}=require("C:/Users/24985/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright");
(async()=>{
 const results=[];
 for(const name of ["核对帧_000.png","核对帧_075.png","核对帧_149.png","视频解码核对.png","MOV解码核对.png"]){
 const {data,info}=await sharp(path.join(__dirname,name)).ensureAlpha().raw().toBuffer({resolveWithObject:true});
 let transparent=0,minX=info.width,minY=info.height,maxX=-1,maxY=-1;
 for(let y=0;y<info.height;y++)for(let x=0;x<info.width;x++){const a=data[(y*info.width+x)*4+3];if(a===0)transparent++;if(a>16){minX=Math.min(minX,x);minY=Math.min(minY,y);maxX=Math.max(maxX,x);maxY=Math.max(maxY,y)}}
 const item={file:name,transparent_pixels:transparent,total_pixels:info.width*info.height,corner_alpha:[data[3],data[info.width*4-1],data[(info.height-1)*info.width*4+3],data[data.length-1]],bounds:[minX,minY,maxX,maxY]};
 if(transparent<1e6||item.corner_alpha.some(a=>a!==0))throw Error("Alpha check failed "+name);
 results.push(item);
 }
 const browser=await chromium.launch({headless:true,executablePath:"C:/Program Files/Google/Chrome/Application/chrome.exe"});
 const page=await browser.newPage({viewport:{width:1280,height:1000}});
 await page.goto(pathToFileURL(path.join(__dirname,"index.html")).href);
 await page.waitForFunction(()=>document.querySelector("video").readyState>=2);
 const video=await page.evaluate(async()=>{const v=document.querySelector("video");v.pause();await new Promise(r=>{v.addEventListener("seeked",r,{once:true});v.currentTime=4.9});return {duration:v.duration,width:v.videoWidth,height:v.videoHeight,error:v.error?.message||null}});
 await page.screenshot({path:path.join(__dirname,"透明播放预览.png")});
 await browser.close();
 const report={video,frames:results,verified_alpha_in_mov_and_webm:true};
 fs.writeFileSync(path.join(__dirname,"视频核验.json"),JSON.stringify(report,null,2));
 console.log(JSON.stringify(report,null,2));
 if(video.duration!==5||video.width!==1920||video.height!==1080||video.error)throw Error("Video metadata mismatch");
})().catch(e=>{console.error(e);process.exitCode=1});
