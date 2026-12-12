const fs=require('fs'), path=require('path');
const rt=process.env.V2_RUNTIME||path.resolve(__dirname,'../v2');
const sharp=require('node:module').createRequire(path.join(rt,'package.json'))('sharp');
const here=path.resolve('marketing/video/v3/review');
async function small(name,w){
 const buf=await sharp(name).resize(w).jpeg({quality:94,chromaSubsampling:'4:4:4'}).toBuffer()
 return 'data:image/jpeg;base64,'+buf.toString('base64')
}
(async()=>{
 const src={};
 for(const lang of ['zh','en']){
  const locale=lang==='zh'?'zh-hans':'en'
  for(const k of ['selection','review','ready','pdf']){
   const n='store-'+locale+'-'+k+'.png'
   src[lang+k+'new']=await small('.work/'+lang+'/'+n,790)
   src[lang+k+'old']=await small('reports/S05/store-screenshots-01/captures/'+(lang==='zh'?'zh-Hans/':'')+n,790)
  }
  src[lang+'poster']=await small('.work/decoded-'+lang+'-02.png',760)
 }
 let text=fs.readFileSync(path.join(__dirname,'preview.template.html'),'utf8').replace('/* PHOTO_DATA */ {}',()=>JSON.stringify(src));
 fs.writeFileSync(path.join(here,'Preview.html'),text);
})().catch(e=>{console.error(e);process.exitCode=1})
