const fs=require("fs"),path=require("path"),crypto=require("crypto");
const sharp=require("C:/Users/24985/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/sharp");
(async()=>{
 const root=__dirname, source=path.join(root,"images/R06_BETA_2020_Fig2.webp"),out=path.join(root,"第一幕图片");
 fs.mkdirSync(out,{recursive:true});
 const sections=[
 {filename:"第一幕_A_时间波形.png",title:"时间波形",left:0,top:0,width:2008,height:500},
 {filename:"第一幕_B_头皮分布.png",title:"头皮空间分布",left:0,top:500,width:2008,height:375},
 {filename:"第一幕_C_频谱.png",title:"频谱",left:0,top:875,width:2008,height:465}
 ];
 const original=await sharp(source).raw().toBuffer({resolveWithObject:true});
 const verification=[];
 for(const item of sections){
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
  verification.push({...item,decoded_pixels_unchanged:true,sha256:crypto.createHash("sha256").update(fs.readFileSync(destination)).digest("hex")});
 }
 const manifest={source:"../images/R06_BETA_2020_Fig2.webp",article:"https://www.frontiersin.org/journals/neuroscience/articles/10.3389/fnins.2020.00627/full",figure:2,authors:"Liu B, Huang X, Wang Y, Chen X, Gao X",year:2020,license:"CC BY 4.0",license_url:"https://creativecommons.org/licenses/by/4.0/",changes:"只按原论文A、B、C子图的空白边界分割并无损保存为PNG；没有缩放、补绘、改色或更改坐标与数据。",panels:verification};
 fs.writeFileSync(path.join(out,"来源与裁切记录.json"),JSON.stringify(manifest,null,2)+"\n","utf8");
 fs.writeFileSync(path.join(out,"图片署名.txt"),"第一幕独立图片\n\n来源：Liu et al. (2020), BETA: A Large Benchmark Database Toward SSVEP-BCI Application, Frontiers in Neuroscience, Figure 2.\nDOI: 10.3389/fnins.2020.00627\n许可：CC BY 4.0 — https://creativecommons.org/licenses/by/4.0/\n处理：按原图A、B、C空白边界分割为三张PNG，坐标、数据、色标及原标注保留。全部导出图与原图对应区域的解码像素逐行比较一致。\n\nA：时间波形\nB：头皮空间分布\nC：频谱\n","utf8");
 console.log(JSON.stringify(verification,null,2));
})().catch(e=>{console.error(e);process.exitCode=1;});
