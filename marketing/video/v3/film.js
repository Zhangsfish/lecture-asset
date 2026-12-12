// After class / 下课以后. Each print is placed from its original photo at the
// requested instant. A single paused clock drives shutters, page turns and type.
const c=document.querySelector('canvas'), g=c.getContext('2d',{alpha:false});
const W=1080,H=1920, paper='#faf7ed', white='#ffffff', ink='#111b2a', blue='#193ed0', sky='#aecafa', sun='#ffdb4d', coral='#f35530';
const im={}, gs=gsap.timeline({paused:true}), clock={s:0};
gs.to(clock,{duration:24,s:24,ease:'none'});
let cn,t,grain;
async function init(lang,files,fonts){
 cn=lang==='zh';
 await Promise.all(Object.entries(fonts).map(async([family,url])=>{
  const face=await new FontFace(family,'url("'+url+'")',{weight:family==='inter'?'100 900':family==='han'?'700':'400'}).load();
  document.fonts.add(face);
  if(face.status!=='loaded')throw Error(family)
 }));
 await document.fonts.ready;
 await Promise.all(Object.entries(files).map(async([key,url])=>{
  const i=new Image();i.src=url;await i.decode();im[key]=i;
 }));
 // Fixed dither for the uncoated stock. Repeated seeks produce identical frames.
 let seed=526;const buf=document.createElement('canvas');buf.width=buf.height=264;
 const ctx=buf.getContext('2d'), pixels=ctx.createImageData(264,264);
 for(let i=0;i<pixels.data.length;i+=4){
  seed=Math.imul(seed,1664525)+1013904223|0;
  pixels.data[i]=pixels.data[i+1]=pixels.data[i+2]=seed>0?255:0;pixels.data[i+3]=Math.abs(seed)%13;
 }
 ctx.putImageData(pixels,0,0);grain=g.createPattern(buf,'repeat');
 return {fonts:[...document.fonts].map(f=>[f.family,f.status]),sizes:[im.selection.width,im.selection.height],gsap:gsap.version}
}
const L=(z,e)=>cn?z:e,cl=v=>Math.max(0,Math.min(1,v)),lerp=(a,b,p)=>a+(b-a)*p;
const u=(a,b)=>cl((t-a)/(b-a)),out=(a,b)=>1-(1-u(a,b))**4,smooth=(a,b)=>{let p=u(a,b);return p*p*(3-2*p)};
const rad=a=>a*Math.PI/180;
function at(x,y,r,s,fn,alpha=1){
 if(alpha<=0||s<=0)return;
 g.save();g.translate(x,y);g.rotate(rad(r));g.scale(s,s);g.globalAlpha*=cl(alpha);fn();g.restore()
}
function box(x,y,w,h,fill,r=0){
 if(w<=0||h<=0)return;
 g.fillStyle=fill;
 if(!r)g.fillRect(x,y,w,h);
 else {g.beginPath();g.roundRect(x,y,w,h,r);g.fill()}
}
function dot(x,y,r,color){g.fillStyle=color;g.beginPath();g.arc(x,y,r,0,Math.PI*2);g.fill()}
function rule(x,y,X,Y,color,w=2){
 g.beginPath();g.moveTo(x,y);g.lineTo(X,Y);g.strokeStyle=color;g.lineWidth=w;g.stroke()
}
function path(d,color,w=0){
 const a=new Path2D(d);if(w){g.strokeStyle=color;g.lineWidth=w;g.lineCap='round';g.lineJoin='round';g.stroke(a)}
 else {g.fillStyle=color;g.fill(a)}
}
function bg(color){box(-50,-30,W+100,H+60,color);box(0,0,W,H,grain)}
function cut(x,y,w,h,r,fn){g.save();g.beginPath();g.roundRect(x,y,w,h,r);g.clip();fn();g.restore()}
function type(str,x,y,size,color=ink,weight=730,align='left',space=-.045){
 g.font=weight+' '+size+'px inter, '+(weight>=600?'han':'book');
 g.textAlign=align;g.textBaseline='alphabetic';g.fillStyle=color;g.letterSpacing=(size*space)+'px';
 g.fillText(str,x,y);
 return g.measureText(str).width
}
function overline(str,x,y,col=ink,size=26){type(str,x,y,size,col,690,'left',.065)}
function stock(x,y,w,h,col=paper,r=3,blur=23){
 g.save();g.shadowColor='rgba(13,17,28,.27)';g.shadowOffsetY=blur*.64;g.shadowBlur=blur;
 box(x,y,w,h,col,r);g.restore();box(x,y,w,h,grain,r)
}
function image(key,x,y,w,h,r=0){
 const f=im[key];h=h??f.naturalHeight*w/f.naturalWidth;
 if(r)cut(x,y,w,h,r,()=>g.drawImage(f,x,y,w,h));else g.drawImage(f,x,y,w,h)
}
function stroke(x,y,w,p=1,col=coral){
 if(!p)return;
 at(x,y,-1,w/600,()=>cut(-10,-26,650*p,70,0,()=>path('M0 9 Q208 -12 594 4 L598 13 Q256 4 14 27Z',col)))
}
function tape(x,y,w,r=-4,col='rgba(255,222,82,.84)'){
 at(x,y,r,1,()=>{box(-w/2,-32,w,64,col);box(-w/2,-32,w,64,grain);
 for(let i=-30;i<30;i+=7){rule(-w/2-2,i,-w/2+2,i-2,col,6);rule(w/2-2,i,w/2+2,i+1,col,5)}})
}
function life(n,x,y,w,h=w){
 const iw=im.life.width/2,ih=im.life.height/4,sw=Math.min(iw-6,(ih-6)*w/h),sh=sw*h/w;
 g.drawImage(im.life,(n%2+.5)*iw-sw/2,(Math.floor(n/2)+.5)*ih-sh/2,sw,sh,x,y,w,h)
}
function photo(n,x,y,r,w,ratio=1){
 at(x,y,r,w/600,()=>{
  const h=600*ratio;
  stock(-300,-h/2,600,h+16,paper,2,21);life(n,-284,16-h/2,568,h-32)
 })
}
// Reuse precisely these eight prints in the introduction, cleanup and download lockup.
const memories=[[0,173,235,635,-9],[1,802,257,667,8],[5,549,948,542,6],[2,84,1140,500,-13],[3,950,905,617,9],[6,931,1680,618,-5],[7,211,1612,677,7],[4,349,799,707,-8]];
function wall(amount=0,portrait=0){
 at(540,940,2*amount,1+amount*.11,()=>{g.translate(-540,-940);
 for(const [n,x,y,w,r] of memories){
  if(n!==4)photo(n,x,y,r,w);
  else{
   photo(n,lerp(x,535,portrait),lerp(y,931,portrait),lerp(r,-2,portrait),lerp(w,1070,portrait));
   tape(lerp(278,461,portrait),lerp(444,392,portrait),193,-12)
  }
 }
 if(!portrait)tape(866,1380,206,7)
 })
}
function slide(i,x,y,r,w,actual=false){
 at(x,y,r,w/800,()=>{
  stock(-400,-234,800,468,white,2,20);
  if(actual && i%3!==1){
   // Only the neutral introduction and idea-map panels of the fictional set.
   const a=im.hall,h=a.height/2,wide=a.width/2;
   g.drawImage(a,3,(i%2)*h+3,wide-6,h-6,-388,-220,776,437)
  }else image('s'+i,-388,-220,776,437);
 })
}
const pile=[[155,64,-18],[900,174,15],[959,1635,9],[79,1676,-18],[291,1455,9],[818,1224,-13],[63,982,-12],[297,385,11],[814,650,21],[357,1233,-15],[717,923,-3],[402,685,-8]];
function opening(){
 bg(ink);
 wall(.28-.5*t);
 let drift=smooth(1.44,2.62);
 for(let i=0;i<12;i++){
  let [x,y,r]=pile[i],p=out(.26+i*.117,.74+i*.117);
  let slideIn=smooth(2.72+i*.024,3.47+i*.022);
  let scale=730+110*Math.sin(i*31);
  if(!p)continue;
  x+=(x-540)*(.13*drift+2.9*(1-p));y+=(y-960)*(.12*drift+3.4*(1-p));
  const k=11-i;
  slide(i,lerp(x,540+k*2,slideIn),lerp(y,960-k*9,slideIn),
   lerp(r*(2-p)-drift*4,(-5+k*.85),slideIn),lerp(scale,781,slideIn),true)
 }
 const first=L(1.59,1.99);
 const rise=smooth(L(3.19,3.39),L(3.59,3.8));
 at(538,1070+30*Math.cos(t*3)-rise*1550,-6+drift*11,1-.07*rise,()=>{
  let v=out(.16,.44);
  if(t<first){
   cut(-600,-225,1200*v,590,0,()=>{
    stock(-482,-175,L(773,950),184,blue,0,12);stock(-440,4,L(683,857),181,blue,0,12);
    type(L('相册塞满了','Lecture photos'),-443,-31,L(137,111),paper,790);
    type(L('讲座照片','everywhere'),-400,153,L(150,131),sun,790);
   })
  } else {
   let a=out(first,first+.22);
   at(-1060*(1-a),0,0,1,()=>{
    stock(-459,-200,L(626,838),180,ink,1,12);stock(-376,-24,L(686,497),204,sun,1,14);
    type(L('交给 AI','Too scattered'),-415,-57,L(146,107),paper,790);
    type(L('又太麻烦','for AI'),-344,132,L(147,164),ink,790);
    stroke(-313,153,L(529,356),out(first+.14,first+.4))
   })
  }
 })
 const swipe=smooth(L(3.41,3.62),L(3.78,3.98));
 if(swipe){at(0,2050*(1-swipe),-6,1,()=>box(-220,-16,1650,2400,blue))}
}
function device(key,x,y,w,r){
 const a=im[key],h=w*a.height/a.width;
 at(x,y,r,1,()=>{
  stock(-w/2-14,-h/2-14,w+28,h+28,'#131b26',w*.149,34);
  image(key,-w/2,-h/2,w,h,w*.132)
 })
}
function selection(){
 bg(blue);
 const q=out(L(3.52,3.68),4.27),z=smooth(4.04,5.24);
 at(520,950,0,1,()=>{
  type('12',-521,106,L(1010,1000),'#3458de',790);
 });
 device('selection',192+136*(1-q)-z*195,1210+1570*(1-q)+31*z,559,-17+z*4);
 device('review',646-91*z,1160+1560*(1-q)+z*38,651+125*z,9-9*z);
 at(58,178-(1-q)*380,-4,1,()=>{
  image('logo',0,0,112,112,25);type('Lecture Asset',145,93,105,white,740);
  box(133,134,L(540,671),102,sun);
  type(L('按拍摄时间排好','In capture order'),157,211,L(69,77),ink,760)
 });
}
// The loose printed sheets turn into a bound volume and a zipped folder.
function pdf(x,y,r,scale){
 at(x,y,r,scale,()=>{
  stock(-312,-407,624,841,ink,6,22);
  for(let j=6;j>=0;j--)box(-317+j*2,-420+j*3,620,840,j%2?'#cbc7b7':paper,3);
  box(-317,-420,64,840,blue);box(-254,-420,5,840,sky);
  overline('LECTURE ASSET',-216,-341,ink,24);
  type('PDF',-224,-104,222,ink,780);
  image('s7',-214,-20,470,265);
  rule(-214,300,260,300,ink,3);type('01 — 12',-211,376,42);dot(228,354,29,sun)
 })
}
function packet(x,y,r,scale,open=0){
 at(x,y,r,scale,()=>{
  stock(-365,-249,730,553,'#c79518',29);
  box(-365,-305,306,147,'#f5ba28',30);
  for(let i=0;i<4;i++)at(0,-20-i*19-open*(i+1)*28,-4+i*3-open*(i-1)*5,1,()=>{
   stock(-325,-220,650,410,paper,10,9);image('s'+i,-311,-198,622,350)
  });
  stock(-365,-157,730,462,sun,28,16);
  box(-365,-123,730,54,ink);
  const zip=out(6.59,7.11);
  for(let j=0;j<43;j++){
   let center=-351+16.6*j;
   box(center,-121,11,center<zip*618-280?33:19,sun,2);
   box(center+6,-87,11,19,sun,2)
  }
  at(-310+613*zip,-99,17,1,()=>{
   stock(-26,-34,54,65,'#e5ebf4',12,5);box(-18,2,36,100,'#bccbdc',12);box(-8,57,16,32,ink,8)
  });
  type('AI ZIP',-329,153,186,ink,800);
  overline('LECTURE ASSET',-321,251,ink,27);type('× 12',312,257,50,ink,700,'right');
 })
}
function output(){
 bg(paper);
 const a=out(5,5.67),b=out(6.44,7.17),expand=smooth(7.79,8.46);
 for(let i=0;i<4;i++)slide(i,182+290*i,1160+i*123+1050*b+88*u(5.2,6.6),-12+i*11+6*u(5.2,6.6),694);
 pdf(518-202*b-1140*expand,930-268*b,-7-5*b,1.05+.06*smooth(5.24,6.42)-.35*b);
 if(b>0)packet(1276-654*b-84*expand,1736-563*b-119*expand,-30+22*b+8*expand,.95+.142*b+.128*expand,expand);
 at(67,248,-3,1,()=>{
  if(b<.25){type(L('留给自己','For later'),0,50,L(143,164),ink,760);stroke(18,88,522,out(5.51,5.82),blue)}
  else {box(-22,-100,L(524,460),163,blue);type(L('交给 AI','For AI'),6,22,145,white,780)}
 },a*(1-expand));
 at(66,1686,2,1,()=>{
  if(b>.4){type(L('同一场讲座','One lecture'),0,0,L(85,88),ink,760);type(L('随时回看或提问','Read it or ask about it'),0,113,L(97,81),blue,770)}
 },b*(1-expand))
}
function instructions(){
 bg(blue);
 const expand=out(7.84,8.63);
 at(54,270-200*(1-expand),-3,1,()=>{
  type(L('连怎么读','How to read it'),0,0,L(132,118),paper,770);
  type(L('都准备好了','is in the ZIP'),0,158,L(131,119),sun,780);
 },expand);
 for(let i=0;i<4;i++){
  const p=out(7.93+i*.07,8.61+i*.07);
  slide(8-i,lerp(540,193+241*i,p),lerp(995,753-43*(i%2),p),-19+i*10,518)
 }
 const q=out(8.03,8.72);
 at(537,1065+(1-q)*380+Math.sin(t*3)*9,-4+3*smooth(8.8,10.41),q*(.95+.1*u(8.48,10.65)),()=>{
  stock(-441,-226,882,580,paper,2,21);
  overline('README.md',-373,-142,blue,34);rule(-373,-109,377,-109,ink);
  const rows=cn?['全部页图','文字仅作索引','图表和公式回原图核对']:['Read every slide','Use text as an index','Check charts in the images'];
  rows.forEach((s,i)=>{
   const z=out(8.43+i*.22,8.67+i*.22),y=-25+i*101;
   if(i===2)box(-288,y-52,644*z,68,sun);
   type('0'+(i+1),-375,y,37,blue,690);
   type(s,-276,y,L(58,47),ink,690)
  });
  for(let j=0;j<12;j++)dot(-391+j*70,302,11,blue)
 });
 packet(540,lerp(1100,1993,expand)-600*smooth(10.04,10.65),-6*smooth(10.04,10.65),1.22-.11*expand,.98-.93*smooth(9.86,10.48))
}
function providerBadge(x,y,s){
 at(x,y,0,s,()=>{
  stock(-56,-56,112,112,white,28,12);
  const w=cn?81:104;image('provider',-w/2,-w/2,w,w,24)
 })
}
function handoff(){
 bg(paper);
 const send=out(10.26,11.3),receive=out(11.23,11.99),reply=out(12.14,12.93);
 type(L('交给','Share with'),75,240,L(89,87),ink,730);
 type(L('WorkBuddy','ChatGPT'),64,418,L(157,191),blue,790);
 stroke(116,450,775,out(10.81,11.32));
 // Tracked outgoing packet, then left-origin response, on one continuous sheet.
 const zipx=lerp(570,723,send),zipy=lerp(1282,728,send);
 // A grease-pencil handoff mark is drawn from the package to the reply.
 const flight=out(11.02,11.79);
 at(0,0,0,1,()=>cut(95,500,394,572*flight,0,()=>{
  path('M393 653 C181 688 110 789 228 818 C360 858 263 688 181 839 Q141 905 140 994 M93 929 L140 1003 L207 940',blue,16)
 }),send);
 if(receive>0){
  at(71,1482+200*(1-receive),0,1,()=>{
   for(let i=0;i<3;i++)slide([4,7,2][i],180+275*i,88+(i%2)*36+24*Math.sin(t*10+i),-14+9*i,416);
  },receive*(1-reply))
 }
 packet(zipx,zipy,-10+send*14,1.22-.56*send);
 at(132,1103+38*(1-receive),0,1,()=>{
  const p=out(10.64,11.07);
  providerBadge(0,0,p);
  type(L('外部 AI 示例','External AI example'),94,14,L(40,37),ink,640,'left',0);
  rule(-54,94,874,94,ink,2)
 },out(10.45,11));
 at(73,1282,0,1,()=>{
  for(let i=0;i<3;i++)dot(23+53*i,-Math.sin(t*11-i)*12,14,blue)
 },receive*(1-reply));
 if(reply){
  at(531,1557+247*(1-reply),2*(1-reply),.97,()=>{
   stock(-465,-288,932,667,white,2,31);
   overline('01     /     12',-385,-181,blue,30);
   type(L('怎么学得更好','Learning that lasts'),-390,-67,L(85,79),ink,750);
   stroke(-387,-26,475,reply,sun);
   type(L('先问清楚，再举个例子','Ask a question. Find an example.'),-384,103,L(48,44),ink,590);
   type(L('过几天，再试一次','Come back with a new question.'),-384,182,L(48,44),ink,590)
  },reply)
 }
}
function report(){
 bg(sun);
 const a=out(12.43,13.12),b=out(13.94,14.65);
 for(let i=0;i<3;i++)slide([7,4,2][i],143+i*388,1637-i*47-122*b,6-i*13,670);
 at(543,lerp(768,1796,b)+684*(1-a),7*b+4*(1-a),1-.22*b,()=>{
  stock(-460,-534,920,1113,white,1,22);
  providerBadge(-335,-404,.86);overline(L('外部 AI 示例','EXTERNAL AI EXAMPLE'),-248,-389,ink,29);
  rule(-388,-294,385,-294,ink,3);
  type(L('讲座总结','Summary'),-389,-125,L(126,143),blue,780);
  type(L('怎么学得更好','Learning that lasts'),-378,13,L(79,72),ink,700);
  stroke(-363,35,531,a,sun);
  [L('把问题问得更具体','Ask a sharper question'),L('找一个具体的例子','Find a concrete example'),L('带着新问题再复习','Return with a new question')].forEach((s,i)=>{
   let p=out(12.81+i*.157,13.1+i*.157);if(!p)return;
   dot(-347,158+i*100,15*p,blue);
   at(0,0,0,1,()=>type(s,-293+68*(1-p),174+i*100,L(58,45),ink,610),p)
  })
 });
 at(537,2770-1920*b-38*smooth(14.45,15.59),-13+10*b,.88+.106*b+.035*smooth(14.45,15.62),()=>{
  stock(-457,-656,914,1374,paper,0,31);
  tape(232,-628,260,8);
  overline(L('外部 AI 示例','EXTERNAL AI EXAMPLE'),-378,-533,blue,30);
  type(L('学习报告','Report'),-387,-331,L(146,169),ink,770);
  rule(-378,-266,371,-266,ink,4);
  type(L('从提问到验证','From question to evidence'),-379,-135,L(72,56),ink,750);
  const rows=[[4,'问得更具体','Ask a better question'],[7,'用例子解释','Use one example'],[2,'再回头看证据','Review the evidence']];
  for(let i=0;i<3;i++){
   let [k,z,e]=rows[i],y=i*231;
   image('s'+k,-378,y-36,266,151);
   overline('P. '+String(k+1).padStart(2,'0'),-58,y+4,blue,32);
   if(i===1)box(-67,y+31,L(320,376)*out(14.44,14.83),68,sun);
   type(L(z,e),-62,y+84,L(52,39),ink,695);
   rule(-378,y+160,377,y+160,'#b2b6b2',2)
  }
 })
}
function cleanup(){
 const rise=out(15.25,15.94),stay=smooth(16.69,17.57),lift=smooth(16.61,17.63);
 bg(ink);wall(.55-stay*.72,out(18.19,19.31));
 for(let i=0;i<12;i++){
  const [x,y,r]=pile[i],p=smooth(16.83+i*.049,17.92+i*.05);
  if(p<1)slide(i,x+Math.sin(i*14)*p*690,y-2400*p,r+40*p,788,true)
 }
 at(538+1400*lift,1081-(1-rise)*1700,6+6*lift,.98,()=>{
  device('ready',0,0,622,0)
 });
 let label=t>=L(16.53,16.67);
 at(532,347-520*(1-rise)-630*smooth(18,18.49),-5+4*lift,1,()=>{
  stock(-462,-171,925,205,label?sun:blue,1,20);
  type(label?L('再安心清理','Then clear up'):L('先保存 ZIP','Save the ZIP'),-422,-20,L(131,116),label?ink:white,780);
  if(label){
   stock(-376,29,L(743,824),101,paper,0,7);
   type(L('删除原片由你确认','You choose what to delete'),-340,99,L(59,54),ink,680)
  }
 });
}
function end(){
 bg(blue);
 const d=smooth(19.5,24);
 photo(0,179,556+18*d,-12+d*2,638);
 photo(1,886,437-16*d,11-2*d,618);
 photo(4,560,476+12*d,-4+2*d,638);
 tape(494,180,220,-9);
 at(540,1340,-2,1,()=>{
  stock(-634,-598,1268,1330,paper,1,23);
  box(-634,-597,1268,18,sun)
 });
 image('logo',86,834,106,106,23);type('Lecture Asset',219,915,77,ink,735);
 type(L('把讲座交给 AI','Hand the lecture to AI'),78,1104,L(126,86),ink,774);
 type(L('把相册还给自己','Take back your'),78,L(1268,1216),L(126,105),blue,774);
 if(!cn)type('photo library',78,1329,110,blue,774);
 stroke(91,L(1298,1357),L(734,623),1,sun);
 rule(84,1410,994,1410,ink,3);
 image('badge',84,1484,397);
 type(L('在 App Store 搜索 Lecture Asset','Search the App Store for Lecture Asset'),86,1725,L(36,33),ink,640,'left',-.02);
 g.imageSmoothingEnabled=false;image('qr',705,1448,287,287);g.imageSmoothingEnabled=true;
}
function render(frame){
 if(!Number.isInteger(frame)||frame<0||frame>=1440)throw Error('Invalid sample');
 gs.seek(frame/60);t=clock.s;
 g.reset();g.imageSmoothingQuality='high';
 // A moving cut line passes across the two adjacent sets. Neither is a raster movie.
 const scenes=[[0,opening],[L(3.49,3.68),selection],[4.98,output],[7.84,instructions],[10.28,handoff],[12.48,report],[15.29,cleanup],[19.5,end]];
 const index=scenes.findLastIndex(([a])=>a<=t);
 const [begin,draw]=scenes[index],p=smooth(begin,begin+.29);
 const f=(end)=>{g.save();end();g.restore()};
 // Cut on paper edges. A page fills the frame at the PDF and cleanup
 // beats. The report rises directly out of the lower reply.
 if((index===2||index===6)&&p<1){
  f(p<.5?scenes[index-1][1]:draw);
  at(540,lerp(3660,-1740,p),-9+18*p,1,()=>{
   stock(-925,-1630,1850,3260,paper,12,60);
   image('s7',-880,-1320,1760,990);
   rule(-788,1400,788,1400,blue,60);
  });
  return c.toDataURL('image/jpeg',.97).split(',')[1]
 }
 if(index===5&&p<1){
  f(handoff);
  cut(0,1920*(1-p),1080,1920,0,()=>f(draw));
  return c.toDataURL('image/jpeg',.97).split(',')[1]
 }
 if(index&&index<7&&p<1){
  f(scenes[index-1][1]);
  const reverse=index%2===0;
  at(reverse?1080:0,0,0,1,()=>{
   if(reverse)g.scale(-1,1);
   g.beginPath();let x=1450*p-178;
   g.moveTo(-1,0);g.lineTo(x+140,0);g.lineTo(x-140,H);g.lineTo(-1,H);g.closePath();g.clip();
   if(reverse){g.scale(-1,1);g.translate(-1080,0)}
   f(draw);if(reverse){g.translate(1080,0);g.scale(-1,1)}
   rule(x+140,0,x-140,H,index===3?paper:sun,16)
  })
 }else f(draw);
 return c.toDataURL('image/jpeg',.97).split(',')[1]
}
