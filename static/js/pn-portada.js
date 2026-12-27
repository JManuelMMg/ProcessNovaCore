// Escenas en canvas de la portada y de Empresa. Sin librerías.
(()=>{
const still=matchMedia('(prefers-reduced-motion: reduce)').matches;
const P={ink:'#1D242C',mute:'#8FA0AC',line:'#35414D',surf:'#FFFFFF',act:'#0A7D74',on:'#fff',sun:'#FBD171',pink:'#E8836B',soft:'#D9F3EF'};
let dir='a';
let g,W,H;
const box=(x,y,w,h,f,r=8,s)=>{g.beginPath();g.roundRect(x,y,w,h,r);if(f){g.fillStyle=f;g.fill()}if(s||dir=='c'){g.strokeStyle=s||P.ink;g.lineWidth=2;g.stroke()}};
const dot=(x,y,r,f)=>{g.beginPath();g.arc(x,y,r,0,7);g.fillStyle=f;g.fill();if(dir=='c'){g.strokeStyle=P.ink;g.lineWidth=2;g.stroke()}};
const txt=(t,x,y,s=14,c=P.ink,a='center',wt=600)=>{g.font=`${wt} ${s}px "Segoe UI",system-ui,sans-serif`;g.fillStyle=c;g.textAlign=a;g.textBaseline='middle';g.fillText(t,x,y)};
const line=(a,b,c,d,col=P.line,w=2)=>{g.beginPath();g.moveTo(a,b);g.lineTo(c,d);g.strokeStyle=col;g.lineWidth=w;g.stroke()};
const clamp=v=>Math.max(0,Math.min(1,v)),ease=v=>1-Math.pow(1-clamp(v),3),mix=(a,b,t)=>a+(b-a)*t;

const shade=(c,k)=>{const n=parseInt(c.slice(1).replace(/^(.)(.)(.)$/,'$1$1$2$2$3$3'),16),f=v=>Math.round(k<0?v*(1+k):v+(255-v)*k);return`rgb(${f(n>>16)},${f(n>>8&255)},${f(n&255)})`};
const vol=(x,w,c)=>{const q=g.createLinearGradient(x,0,x+w,0);q.addColorStop(0,shade(c,-.12));q.addColorStop(.35,shade(c,.28));q.addColorStop(1,shade(c,-.28));return q};
const floor=(x,y,rx,a=.2)=>{const q=g.createRadialGradient(0,0,0,0,0,1);q.addColorStop(0,`rgba(10,20,30,${a})`);q.addColorStop(1,'rgba(10,20,30,0)');g.save();g.translate(x,y);g.scale(rx,rx*.22);g.beginPath();g.arc(0,0,1,0,7);g.fillStyle=q;g.fill();g.restore()};
const spring=v=>{v=clamp(v);return v==1?1:1-Math.exp(-6*v)*Math.cos(11*v)};

// Objetos con volumen. (x,y) es el centro de la base; h es la altura.
function bottle(x,y,h,c){const w=h*.4;box(x-w/2,y-h*.72,w,h*.72,vol(x-w/2,w,c),w*.28);box(x-w*.2,y-h*.92,w*.4,h*.24,vol(x-w*.2,w*.4,c),3);box(x-w*.24,y-h,w*.48,h*.1,'#E9EEF0',2);box(x-w/2,y-h*.48,w,h*.22,'#FFFFFFE0',1)}
function can(x,y,h,c){const w=h*.7;box(x-w/2,y-h,w,h,vol(x-w/2,w,'#B9C4CA'),4);box(x-w/2,y-h*.82,w,h*.62,vol(x-w/2,w,c),1);box(x-w*.25,y-h*.63,w*.5,h*.22,'#FFFFFFD0',3)}
function carton(x,y,h,c){const w=h*.56;box(x-w/2,y-h*.76,w,h*.76,vol(x-w/2,w,'#F4F7F8'),3);g.beginPath();g.moveTo(x-w/2,y-h*.76);g.lineTo(x-w*.3,y-h);g.lineTo(x+w*.3,y-h);g.lineTo(x+w/2,y-h*.76);g.closePath();g.fillStyle=shade(c,.1);g.fill();box(x-w/2,y-h*.5,w,h*.3,c,1)}
function sack(x,y,h,c){const w=h*.8;g.beginPath();g.moveTo(x-w*.22,y-h*.8);g.bezierCurveTo(x-w*.62,y-h*.5,x-w*.6,y,x-w*.4,y);g.lineTo(x+w*.4,y);g.bezierCurveTo(x+w*.6,y,x+w*.62,y-h*.5,x+w*.22,y-h*.8);g.lineTo(x+w*.3,y-h);g.lineTo(x-w*.3,y-h);g.closePath();g.fillStyle=vol(x-w/2,w,c);g.fill();line(x-w*.22,y-h*.8,x+w*.22,y-h*.8,shade(c,-.45),3);box(x-w*.22,y-h*.48,w*.44,h*.24,'#FFFFFFD8',3)}
function egg(x,y,r,a=0,sq=1){g.save();g.translate(x,y);g.rotate(a);g.scale(2-sq,sq);const q=g.createRadialGradient(-r*.35,-r*.5,1,0,0,r*1.3);q.addColorStop(0,'#FFF4E2');q.addColorStop(.55,'#EBC696');q.addColorStop(1,'#B9844F');g.beginPath();g.moveTo(0,-r*1.2);g.bezierCurveTo(r*.65,-r*1.2,r,-r*.25,r,r*.18);g.bezierCurveTo(r,r*.75,r*.55,r,0,r);g.bezierCurveTo(-r*.55,r,-r,r*.75,-r,r*.18);g.bezierCurveTo(-r,-r*.25,-r*.65,-r*1.2,0,-r*1.2);g.fillStyle=q;g.fill();g.restore()}
function cheese(x,y,h){const w=h*1.3;g.beginPath();g.moveTo(x-w/2,y);g.lineTo(x-w/2,y-h*.45);g.lineTo(x+w/2,y-h);g.lineTo(x+w/2,y);g.closePath();g.fillStyle=vol(x-w/2,w,'#F6C443');g.fill();[[-.22,.2,.09],[.14,.45,.12],[.3,.16,.07]].forEach(([a,b,r])=>{g.beginPath();g.arc(x+a*w,y-b*h,r*h,0,7);g.fillStyle='#C9921D';g.fill()})}

function store(x,y,s,name,hi){floor(x,y+s*.82,s*1.7,.28);box(x-s,y-s*.5,s*2,s*1.3,vol(x-s,s*2,dir=='b'?'#33454F':'#F1F5F6'),5,hi?P.act:P.mute);
 box(x-s*.82,y-s*.02,s*.45,s*.42,'#FBE7A6',2);box(x+s*.37,y-s*.02,s*.45,s*.42,'#FBE7A6',2);
 box(x-s*.26,y+s*.1,s*.52,s*.7,vol(x-s*.26,s*.52,'#0A7D74'),3);dot(x+s*.12,y+s*.48,s*.05,'#FBD171');
 for(let i=0;i<5;i++){const c=i%2?'#0A7D74':'#FBD171';g.fillStyle=vol(x-s*1.15,s*2.3,c);g.fillRect(x-s*1.15+i*s*.46,y-s*.8,s*.46,s*.34);g.beginPath();g.arc(x-s*.92+i*s*.46,y-s*.46,s*.23,0,Math.PI);g.fillStyle=shade(c,-.08);g.fill()}
 box(x-s*1.15,y-s*.94,s*2.3,s*.17,shade('#0A7D74',-.25),3);txt(name,x,y+s*1.2,12,P.mute)}


function ham(x,y,a){g.save();g.translate(x,y);g.rotate(a);box(-23,-7,46,14,'#E58E8A',7,'#B4534F');box(-12,-3,9,5,'#F6C9C2',3);box(6,-2,10,4,'#F6C9C2',2);g.restore()}
function bean(x,y,a){g.save();g.translate(x,y);g.rotate(a);g.beginPath();g.ellipse(0,0,8,5.5,0,0,7);g.fillStyle=vol(-8,16,'#5A3426');g.fill();g.restore()}
const goods=[{n:8,w:29,row:5,h:22,d:(x,y,a)=>egg(x,y,13,a)},{n:9,w:40,row:3,h:11,d:(x,y,a)=>ham(x,y+6,a*.3)},
 {n:5,w:46,row:3,h:28,d:(x,y)=>cheese(x,y+14,30)},{n:60,w:12,row:14,h:7,d:(x,y,a,i)=>bean(x+(i%3-1)*2,y+8,i*1.7)}];
let dropped=performance.now(),product=0,amount=20;
const SC={
 bascula(now){const t=still?9:(now-dropped)/1000,G=goods[product],base=H-52,cx=W/2;
  g.fillStyle='#EAF3F2';g.fillRect(0,0,W,H);
  for(let i=0;i*44<W-30;i++){const x=28+i*44;floor(x,62,17,.2);[bottle,can,carton,sack][i%4](x,62,30+(i*7)%14,['#0A7D74','#E8836B','#3E7CB1','#D9A441'][(i*3)%4])}
  box(8,62,W-16,7,vol(8,W-16,'#A9774B'),3);g.fillStyle='rgba(234,243,242,.5)';g.fillRect(0,0,W,72);
  g.fillStyle='#B98458';g.fillRect(0,base+36,W,H);g.fillStyle='#E0B484';g.fillRect(0,base+36,W,5);
  floor(cx,base+38,125,.36);box(cx-84,base-2,168,40,vol(cx-84,168,'#0A7D74'),11);box(cx-12,base-13,24,13,vol(cx-12,24,'#9AA7AD'),2);box(cx-100,base-20,200,9,vol(cx-100,200,'#C9D3D8'),4);
  const share={10:.5,20:1,50:1.5,100:2}[amount],n=Math.max(2,Math.round(G.n*share));
  for(let i=0;i<n;i++){const k=clamp((t-i*(.6/n))/.34);if(!k)continue;const row=Math.floor(i/G.row),col=i%G.row,inRow=Math.min(G.row,n-row*G.row);
   const x=cx+(col-(inRow-1)/2)*G.w,y=mix(-25,base-32-row*G.h,k*k);G.d(x,y,(i%3-1)*.15+(1-k),i)}
  const kg=Number(products[product].kilos[amount])*ease(t/.8);box(cx-52,base+6,104,25,'#12262B',6);txt(kg.toFixed(3)+' kg',cx,base+19,16,'#7DF0DF','center',700)},
 sync(now){const t=still?6.5:clock,c=(t%10)/10,off=c>.3&&c<.62,cx=W/2,cy=H/2;
  const S=[[W*.13,H*.25,'Matriz'],[W*.87,H*.25,'Centro'],[W*.13,H*.73,'Mercado'],[W*.87,H*.73,'Terminal']],s=Math.min(28,W/15);
  S.forEach(([x,y,n],i)=>{const down=off&&i==3;g.setLineDash(down?[5,8]:[]);line(x,y,cx,cy,down?P.pink:P.line,2);g.setLineDash([]);
   if(!down){const k=(t*.28+i*.27)%1;g.globalAlpha=Math.sin(k*3.14);box(mix(x,cx,k)-14,mix(y,cy,k)-9,28,18,'#fff',4);txt('$',mix(x,cx,k),mix(y,cy,k)+1,12,'#0A7D74','center',700);g.globalAlpha=1}
   store(x,y,s,n,!down);
   if(down){box(Math.min(x,W-78)-72,y-s-34,144,23,'#FBECC9',11);txt('sin internet, guardando',Math.min(x,W-78),y-s-22,11,'#6B4700')}
   if(i==3&&c>=.62&&c<.85)for(let j=0;j<4;j++){const k=clamp((c-.62)/.16-j*.14);if(k&&k<1)dot(mix(x,cx,k),mix(y,cy,k),6,'#FBD171')}});
  g.shadowColor='rgba(0,0,0,.45)';g.shadowBlur=24;g.shadowOffsetY=10;box(cx-58,cy-40,116,80,'#fff',14);g.shadowColor='transparent';
  txt('Tu cuenta',cx,cy-19,12,'#5C6772');txt('$'+(1280+Math.floor(t*1.4)%200*4).toLocaleString('es-MX'),cx,cy+7,23,'#0A7D74','center',700);txt('ejemplo',cx,cy+28,10,'#5C6772')},
region(t){[[.12,.9,170],[.6,1.02,240],[.93,.85,150],[.3,1.05,190]].forEach(([a,b,R],i)=>{g.beginPath();g.ellipse(a*W,b*H,R,R*.42,0,Math.PI,7);g.fillStyle=`rgba(10,125,116,${.07+i*.025})`;g.fill()});
   const N=[['San Felipe del Progreso',.42,.55],['Ixtlahuaca',.68,.7],['Atlacomulco',.73,.38],['Temascalcingo',.5,.15],['Acambay',.82,.13]],
   small=W<560,[sx,sy]=[N[0][1]*W,N[0][2]*H];
  N.forEach(([n,px,py],i)=>{const x=px*W,y=py*H;if(i){g.setLineDash([6,8]);g.lineDashOffset=-t*20;line(sx,sy,x,y,P.act,2);g.setLineDash([])}
   else{const k=(t%2)/2;g.globalAlpha=1-k;dot(x,y,12+k*40,P.soft);g.globalAlpha=1}
   store(x,y,small?11:17,small&&i?'':n,!i)});
  txt('Zona que queremos atender · esquema, no a escala',12,H-12,11,P.mute,'left')},
 camino(t){const S=[['Estudio de mercado','Hecho'],['Primera versión','En curso'],['Más módulos','Sigue'],['Toluca y alrededores','Meta']],
   v=W<600,k=ease((t%8)/5),pos=i=>v?[24,30+i*(H-60)/3]:[W*(i+.5)/4,H/2];
  line(...pos(0),...pos(3),P.line,8);const e=pos(0).map((a,i)=>mix(a,pos(3)[i],k/3));line(...pos(0),...e,P.act,8);
  S.forEach(([n,s],i)=>{const [x,y]=pos(i),on=i<2&&k>=i/3;dot(x,y,14,on?P.act:P.surf);if(!on)dot(x,y,6,P.line);
   if(v){txt(n,x+28,y-8,14,P.ink,'left');txt(s,x+28,y+11,12,P.mute,'left')}else{txt(n,x,y-38,14);txt(s,x,y+36,12,P.mute)}})}
};
const data=document.getElementById('bascula'),products=data?JSON.parse(data.textContent):[];
let paused=still,clock=0,last=0;
function frame(now){if(!paused)clock+=Math.min(now-last,100)/1000;last=now;
 for(const c of document.querySelectorAll('canvas')){const r=c.getBoundingClientRect();if(!r.width||r.bottom<0||r.top>innerHeight)continue;
  const d=devicePixelRatio||1;if(c.width!=Math.round(r.width*d)||c.height!=Math.round(r.height*d)){c.width=Math.round(r.width*d);c.height=Math.round(r.height*d)}
  g=c.getContext('2d');g.setTransform(d,0,0,d,0,0);W=r.width;H=r.height;g.clearRect(0,0,W,H);
  if(c.dataset.s=='bascula')SC.bascula(now);else if(c.dataset.s=='sync')SC.sync(now);
  else{const keep=[P.ink,P.mute,P.line];if(c.dataset.s=='camino')[P.ink,P.mute,P.line]=['#1D242C','#5C6772','#D7E0E1'];SC[c.dataset.s](still?6:clock);[P.ink,P.mute,P.line]=keep}}
 requestAnimationFrame(frame)}
requestAnimationFrame(frame);
for(const [id,key] of [['products','product'],['amounts','amount']])document.getElementById(id)?.addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;
 if(key=='product')product=+b.dataset.product;else amount=+b.dataset.amount;dropped=performance.now()});
const pause=document.getElementById('pause'),label=()=>pause.textContent=paused?'Reanudar animación':'Pausar animación';if(pause){label();pause.onclick=()=>{paused=!paused;label()}}
})();
