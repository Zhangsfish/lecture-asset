// Deterministic frame sampler. Render the design at 1:1 for review and the master.
const fs=require('node:fs'), path=require('node:path'), crypto=require('node:crypto');
const {pathToFileURL}=require('node:url'), {spawn}=require('node:child_process');
const {once}=require('node:events');
const v2=path.resolve(__dirname,'../v2'), work=path.resolve(__dirname,'../../../.work');
const runtime=process.env.V2_RUNTIME||v2;
const tool=require('node:module').createRequire(path.join(runtime,'package.json'));
const [lang, mode='proof', ...requested]=process.argv.slice(2);
if(mode==='master'&&process.env.LA_CAPTURE_PATH)throw Error('Require new release captures');
if(!['zh','en'].includes(lang)||!['proof','warm','master'].includes(mode))throw Error('render.cjs zh|en [proof|warm|master]');
const assets=path.join(v2,'assets'), src=path.join(process.env.LA_CAPTURE_PATH||work,lang);
function digest(f){return crypto.createHash('sha256').update(fs.readFileSync(f)).digest('hex')}
function capture(tag){
 const f=fs.readdirSync(src,{recursive:true}).find(x=>x.endsWith('-'+tag+'.png'));
 if(!f)throw Error('Missing release capture '+lang+' '+tag);
 return path.join(src,f)
}
const sources={
 hall:path.join(__dirname,'hall.png'),life:path.join(assets,'life-atlas.png'), logo:path.join(assets,'app-icon.png'),
 provider:path.join(assets,'brands',lang==='zh'?'workbuddy.svg':'chatgpt.webp'),
 badge:path.join(assets,'brands','app-store-'+lang+'.svg'),qr:path.join(work,'qr-'+lang+'.png'),
 ...Object.fromEntries(['selection','review','ready'].map(k=>[k,capture(k)])),
 ...Object.fromEntries(Array.from({length:12},(_,i)=>['s'+i,path.join(assets,'lecture',String(i+1).padStart(4,'0')+'.jpg')]))
};
const faces={inter:'InterVariable.ttf',han:'SourceHanSansSC-Bold.otf',book:'SourceHanSansSC-Regular.otf'};
const fonts=Object.fromEntries(Object.entries(faces).map(([k,f])=>[k,path.join(runtime,'assets/fonts',f)]));
const href=f=>pathToFileURL(f).href;
const urls=o=>Object.fromEntries(Object.entries(o).map(([k,f])=>[k,href(f)]));
const tmp=path.join(work,'proof-'+lang);
fs.mkdirSync(tmp,{recursive:true});
const html=path.join(tmp,'stage.html');
fs.writeFileSync(html,'<!DOCTYPE html><meta charset="utf-8"><canvas width="1080" height="1920"></canvas>');
async function make(){
 const browser=await tool('puppeteer-core').launch({executablePath:process.env.CHROME||'C:/Program Files/Google/Chrome/Application/chrome.exe',
 headless:true,args:['--allow-file-access-from-files','--disable-dev-shm-usage','--disable-background-timer-throttling','--disable-renderer-backgrounding','--disable-gpu','--disable-extensions']});
 let encoder;
 try{
 const p=await browser.newPage();
 await p.goto(href(html)); p.on('pageerror',e=>console.error(e));
 await p.addScriptTag({path:tool.resolve('gsap/dist/gsap.min.js')});
 await p.addScriptTag({path:path.join(__dirname,'film.js')});
 const meta=await p.evaluate((...args)=>init(...args),lang,urls(sources),urls(fonts));
 const log={lang,meta,browser:await browser.version(),sha256:Object.fromEntries(Object.entries({...sources,...fonts}).map(([k,f])=>[k,digest(f)]))};
 console.log(meta);
 const still=async f=>Buffer.from(await p.evaluate(f=>render(f),f),'base64');
 // The pre-render cache is restricted to shots that contain no app surface.
 // Both live screens (and every transition touching them) always render from scratch.
 const mayCache=f=>f<198||(f>=323&&f<909)||f>=1090;
 const cacheKey=crypto.createHash('sha256').update(JSON.stringify([lang,log.browser,meta.gsap,
  digest(__filename),digest(path.join(__dirname,'film.js')),Object.entries(log.sha256).filter(([k])=>!['selection','review','ready'].includes(k))])).digest('hex').slice(0,18);
 const cache=path.join(work,'cache-'+lang+'-'+cacheKey);
 fs.mkdirSync(cache,{recursive:true});
 const frame=async f=>{
  if(!mayCache(f))return still(f);
  const file=path.join(cache,f+'.jpg');
  if(fs.existsSync(file))return fs.readFileSync(file);
  const raw=await still(f);
  fs.writeFileSync(file+'.part',raw);fs.renameSync(file+'.part',file);
  return raw
 };
 if(mode==='warm'){
  for(let f=0;f<1440;f++)if(mayCache(f)){await frame(f);if(f%240===0)console.log(lang,f)}
  return
 }
 const seek=[await still(247), await still(1261), await still(800), await still(247)];
 if(!seek[0].equals(seek.at(-1))) throw Error('Reverse seek changed the image');
 log.seek=true;
 fs.writeFileSync(path.join(work,'render-'+lang+'.json'),JSON.stringify(log,null,2)+'\n');
 if(mode==='proof'){
 const frames=requested.length?requested.map(Number):[10,73,148,224,280,365,465,562,715,807,900,965,1028,1102,1170,1424];
 for(const f of frames)fs.writeFileSync(path.join(tmp,String(f).padStart(4,'0')+'.jpg'),await still(f));
 return
 }
 encoder=spawn(process.env.FFMPEG||'ffmpeg',['-nostdin','-v','error','-y','-f','image2pipe','-vcodec','mjpeg','-framerate','60','-i','pipe:0','-i',path.join(work,'mix-'+lang+'.wav'),
 '-vf','scale=in_range=full:out_range=tv:in_color_matrix=bt601:out_color_matrix=bt709,format=yuv420p','-c:v','libx264','-crf','15','-preset','veryfast','-threads','4',
 '-colorspace','bt709','-color_trc','bt709','-color_primaries','bt709','-c:a','aac','-b:a','192k','-movflags','+faststart',path.join(work,'film-'+lang+'.mp4')],{stdio:['pipe','ignore','inherit'],windowsHide:true});
 const closed=once(encoder,'close');
 for(let f=0;f<1440;f++){
  if(!encoder.stdin.write(await frame(f)))await once(encoder.stdin,'drain');
  if(f%180===0)console.log(lang,f)
 }
 encoder.stdin.end();
 if((await closed)[0]!==0)throw Error('Encoder failed');
 } finally {
 if(encoder&&!encoder.stdin.writableEnded)encoder.stdin.end();
 await browser.close();
 }
}
make().catch(e=>{console.error(e);process.exitCode=1});
