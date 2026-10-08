const fs=require("fs"),path=require("path"),crypto=require("crypto");
const sharp=require("C:/Users/24985/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/sharp");
(async()=>{
 const source=path.join(__dirname,"images/R02_BMCR_2023_Fig1.png"),out=path.join(__dirname,"第二幕图片");
 fs.mkdirSync(out,{recursive:true});
 const panels=[
 {filename:"第二幕_A_荧光图像与神经示踪.png",title:"荧光图像与神经示踪叠加",left:0,top:0,width:1050,height:610},
 {filename:"第二幕_B_局部放大.png",title:"局部放大",left:1050,top:0,width:1050,height:610},
 {filename:"第二幕_C_示踪信号分割.png",title:"示踪信号分割",left:0,top:610,width:1050,height:593},
 {filename:"第二幕_D_纤维束计算重建.png",title:"基于扩散MRI的纤维束计算重建",left:1050,top:610,width:1050,height:593},
 {filename:"第二幕_E_群体平均参考图像.png",title:"群体平均参考图像",left:0,top:1203,width:1050,height:623},
 {filename:"第二幕_F_脑区标注图谱.png",title:"脑区标注图谱",left:1050,top:1203,width:1050,height:623}
 ];
 const original=await sharp(source).raw().toBuffer({resolveWithObject:true});
 const results=[];
 for(const item of panels){
  const {filename,title,...region}=item;
  const destination=path.join(out,filename);
  await sharp(source).extract(region).png({compressionLevel:9}).toFile(destination);
  const {data,info}=await sharp(destination).raw().toBuffer({resolveWithObject:true});
  const rowBytes=region.width*info.channels;
  let exact=info.channels===original.info.channels;
  for(let y=0;exact&&y<region.height;y++){
   const start=((region.top+y)*original.info.width+region.left)*info.channels;
   if(!original.data.subarray(start,start+rowBytes).equals(data.subarray(y*rowBytes,(y+1)*rowBytes)))exact=false;
  }
  if(!exact)throw Error("Pixel mismatch "+filename);
  results.push({...item,decoded_pixels_unchanged:true,sha256:crypto.createHash("sha256").update(fs.readFileSync(destination)).digest("hex")});
 }
 const manifest={
  source:"../images/R02_BMCR_2023_Fig1.png",
  article:"https://journals.plos.org/plosbiology/article?id=10.1371/journal.pbio.3002158",
  figure:1,authors:"Skibbe H, Rachmadi MF, Nakae K, et al.",year:2023,
  title:"The Brain/MINDS Marmoset Connectivity Resource: An open-access platform for cellular-level tracing and tractography in the primate brain",
  license:"CC BY 4.0",license_url:"https://creativecommons.org/licenses/by/4.0/",
  changes:"按原论文图1的a至f分图边界裁切，无损保存为PNG；没有缩放、补绘、改色或更改标注。所有裁切图与原图对应区域的解码像素逐行比较一致。",
  panels:results
 };
 fs.writeFileSync(path.join(out,"来源与裁切记录.json"),JSON.stringify(manifest,null,2)+"\n","utf8");
 fs.writeFileSync(path.join(out,"图片署名.txt"),
  "第二幕独立图片\n\n来源：Skibbe et al. (2023), The Brain/MINDS Marmoset Connectivity Resource: An open-access platform for cellular-level tracing and tractography in the primate brain, PLOS Biology, Figure 1.\nDOI: 10.1371/journal.pbio.3002158\n许可：CC BY 4.0 — https://creativecommons.org/licenses/by/4.0/\n处理：按原图a至f分割为六张PNG，保留原有颜色、标注和图像像素。原图为狨猴脑结构资源，d图为扩散MRI计算重建，不是直接拍摄的神经纤维照片。\n\n"+
  results.map(p=>p.filename+"："+p.title).join("\n")+"\n","utf8");
 console.log(JSON.stringify(results,null,2));
})().catch(e=>{console.error(e);process.exitCode=1;});
