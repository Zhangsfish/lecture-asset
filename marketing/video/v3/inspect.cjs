// Build proof sheets from decoded movie frames and verified simulator PNGs.
// The owner-facing MP4 files stay local. No credentials or library assets.
const fs=require('node:fs'),path=require('node:path'),{execFileSync}=require('node:child_process');
const root=path.resolve(__dirname,'../../..'),work=path.join(root,'.work');
const runtime=process.env.V2_RUNTIME||path.resolve(__dirname,'../v2');
const sharp=require('node:module').createRequire(path.join(runtime,'package.json'))('sharp');
const here=path.join(__dirname,'review'), audit=path.join(root,'reports/0.2.0');
const ff=process.env.FFMPEG||'ffmpeg';
async function sheet(pictures, cols, width, height, name, border=8){
 const images=[];
 for(const [i,pic] of pictures.entries()){
  images.push({input:await sharp(pic).resize(width,height,{fit:'contain',background:'#ffffff'}).png().toBuffer(),
   left:border+(width+border)*(i%cols),top:border+(height+border)*Math.floor(i/cols)})
 }
 return sharp({create:{width:cols*(width+border)+border,height:Math.ceil(pictures.length/cols)*(height+border)+border,channels:3,background:'#e3e8ed'}})
   .composite(images).jpeg({quality:94,chromaSubsampling:'4:4:4'}).toFile(name)
}
async function run(){
 fs.mkdirSync(here,{recursive:true});
 const checks=['film-checks.json','music-checks.json'];
 for(const name of checks){
  const proof=JSON.parse(fs.readFileSync(path.join(work,name)));
  if(proof.status!=='PASS')throw Error('Verify encoded films before exporting');
  for(const {file,sha256} of Object.values(proof.films)){
   if(require('node:crypto').createHash('sha256').update(fs.readFileSync(path.join(work,file))).digest('hex')!==sha256)
    throw Error('Verification is stale for '+file);
  }
 }
 for(const lang of ['zh','en']){
  const dir=path.join(work,lang);
  const frames=[0,63,146,267,360,453,567,716,808,902,974,1008,1062,1148,1170];
  const master=path.join(work,'film-'+lang+'.mp4');
  const params=['-nostdin','-v','error','-y','-i',master,'-vf',"select='"+frames.map(k=>'eq(n,'+k+')').join('+')+"'",'-fps_mode','vfr',path.join(work,'decoded-'+lang+'-%02d.png')];
  execFileSync(ff,params,{windowsHide:true});
  const read=frames.map((_,i)=>path.join(work,'decoded-'+lang+'-'+String(i+1).padStart(2,'0')+'.png'));
  await sheet(read,5,324,576,path.join(here,'contact-'+lang+'.jpg'));
  const ui=['selection','review','ready','pdf'].map(k=>path.join(dir,fs.readdirSync(dir).find(n=>n.endsWith('-'+k+'.png'))));
  await sheet(ui,4,440,956,path.join(audit,'UI-'+lang+'.jpg'),16);
  fs.copyFileSync(master,path.join(here,'Lecture-Asset-0.2.0-'+lang+'.mp4'));
  fs.copyFileSync(path.join(work,'film-'+lang+'-music.mp4'),path.join(here,'Lecture-Asset-0.2.0-'+lang+'-music.mp4'));
  fs.copyFileSync(path.join(work,'render-'+lang+'.json'),path.join(here,'assets-'+lang+'.json'));
 }
 for(const name of checks)fs.copyFileSync(path.join(work,name),path.join(here,name));
}
run().catch(e=>{console.error(e);process.exitCode=1});
