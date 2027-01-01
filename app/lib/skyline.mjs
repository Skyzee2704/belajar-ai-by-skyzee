// Pixel coordinates stay integral, including slopes and curves. The browser only
// scales the finished scene, keeping the outlines crisp at fractional zoom.
const ink = '#201936';
const cream = '#fff3c6';
const gold = '#ffc33e';
const orange = '#ff7826';
const red = '#dc3b32';

function brushes(ctx) {
  function rect(color, x, y, w, h) {
    ctx.fillStyle = color;
    ctx.fillRect(Math.round(x), Math.round(y), Math.round(w), Math.round(h));
  }
  function oval(color, x, y, rx, ry = rx) {
    for (let dy = -ry; dy <= ry; dy++) {
      const dx = Math.round(rx * Math.sqrt(1 - (dy / (ry + .3)) ** 2));
      rect(color, x - dx, y + dy, 2 * dx + 1, 1);
    }
  }
  function poly(color, ...points) {
    const ys = points.filter((_, i) => i % 2);
    const end = Math.max(...ys);
    for (let y = Math.min(...ys); y < end; y++) {
      const edges = [];
      for (let i = 0, j = points.length - 2; i < points.length; j = i, i += 2) {
        const a = points[i+1], b = points[j+1];
        if ((a > y) !== (b > y)) edges.push(Math.round(points[i] + (y-a)*(points[j]-points[i])/(b-a)));
      }
      edges.sort((a,b) => a-b);
      for (let i = 0; i < edges.length; i += 2) rect(color, edges[i], y, edges[i+1]-edges[i], 1);
    }
  }
  return {rect, oval, poly};
}

function layer(w, h, draw) {
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d');
  draw(brushes(ctx), ctx);
  return canvas;
}

// Skyzee's pilot portrait and the plane share the same sprite palette.
function pilot({rect:r, oval:o, poly:p}) {
  o(ink,68,30,23,22);
  o('#c5562a',68,29,21,20);
  o(ink,62,33,19,17);
  o('#ec935a',62,33,17,15);
  o('#ffcb87',61,32,16,14);
  o('#ffe0a3',59,30,14,13);
  r('#f7986a',46,37,5,2); r('#f7986a',65,37,6,2);
  r(ink,55,40,2,1); r(ink,57,41,3,1); r(ink,60,40,1,1);
  // Windswept hair, dark outline followed by midtone and highlights.
  p(ink,43,34,39,29,40,21,36,21,42,15,45,14,42,11,52,11,59,7,71,6,76,2,76,7,92,6,88,11,97,13,90,17,95,26,89,24,85,35,75,37,71,28,66,31,63,26,54,30,55,25,49,29,47,34);
  p(orange,44,31,41,28,43,19,41,19,46,15,50,15,47,13,53,13,60,9,71,8,74,6,73,10,88,8,83,12,92,14,86,16,91,23,85,21,83,30,76,33,72,24,67,28,65,23,58,27,60,20,50,24);
  p(gold,43,26,45,19,59,12,71,11,82,10,75,15,87,15,75,21,63,18,55,22,57,17,50,20);
  r(cream,49,17,4,2); r(cream,53,15,6,2);
  // Aviator goggles.
  p(ink,47,11,57,6,76,10,86,16,85,21,67,15,50,16);
  for (const [x,y] of [[53,11],[67,12]]) {
    o(ink,x,y,8,7); o('#975250',x,y,6,5); o('#382d61',x,y-1,5,4);
    r('#89d5f7',x-3,y-3,5,2); r('#fff7d5',x-3,y-3,2,2); r('#7167aa',x,y,4,2);
  }
  o(ink,82,34,9,10); o('#54496a',82,34,7,8); o(ink,83,34,5,6);
  r('#fab448',81,31,4,6); r(cream,81,31,3,2);
  p(ink,74,40,85,42,91,50,85,57,65,52,59,49);
  p('#f94436',72,44,83,44,87,49,80,52,65,49);
}

function airplane(b) {
  const {rect:r,oval:o,poly:p} = b;
  // Undercarriage, distant wing and striped tail.
  p(ink,34,70,40,72,38,88,33,88,31,74);
  o(ink,35,86,7); o('#554462',35,86,5); o('#ffb448',35,86,2);
  p(ink,28,55,38,39,50,39,68,59);
  p(orange,31,55,39,41,48,41,62,57);
  p(ink,98,59,115,34,128,34,132,38,130,65,116,68);
  p(red,101,59,116,36,127,36,130,39,128,63,116,65);
  p(orange,103,57,117,37,126,37,128,40,128,58);
  p(cream,113,42,129,42,129,46,110,46);
  p(cream,108,49,128,49,128,52,106,52);
  pilot(b);
  // Windshield and leather cockpit rim.
  p(ink,32,56,34,46,39,42,44,42,49,53,75,53,86,47,95,52,84,62,42,61);
  p('#8ce1f9',34,54,36,47,40,44,43,44,46,54);
  r('#fffbee',38,47,2,5);
  p('#965144',49,55,76,55,87,49,90,51,80,60,54,60);
  // Cowling, fuselage and a cream racing stripe.
  p(ink,18,53,24,49,40,49,53,56,74,56,88,51,126,54,136,57,136,62,122,67,75,79,52,81,30,79,18,73);
  p(red,20,55,25,51,40,51,53,58,74,58,88,53,125,56,134,58,134,61,120,65,76,77,52,79,30,77,20,72);
  p(orange,21,55,25,51,40,51,53,58,74,58,88,53,125,56,132,59,78,71,36,76,21,70);
  p(gold,23,56,27,51,39,51,53,58,75,58,89,53,124,56,89,58,75,61,45,61);
  p(cream,24,61,44,63,81,63,130,58,130,60,74,69,24,67);
  r(ink,25,51,3,25); r('#91412f',28,53,2,22); r('#ffdd73',31,53,9,2);
  for (let i=0;i<3;i++) r(ink,32+i*4,57,2,4);
  // Insignia and tailplane.
  o(ink,96,62,8); o('#fef4cd',96,62,6);
  p(red,96,57,98,61,101,61,98,63,99,67,96,65,93,67,94,63,91,61,95,61);
  p(ink,117,60,136,59,144,64,142,67,128,67);
  p(gold,122,62,136,61,141,65,129,65);
  // Near wing.
  p(ink,43,70,49,65,71,65,110,83,109,88,104,90,77,90,43,75);
  p(red,46,70,50,67,71,67,108,84,107,87,103,88,78,88,46,74);
  p(gold,46,70,50,67,70,67,106,84,78,84);
  p(orange,46,70,70,71,106,84,78,84);
  p(cream,71,80,96,79,100,81,76,82);
  r('#fff5ba',50,68,19,1);
  o(ink,18,63,7,11); o(red,18,63,5,9);
  r(gold,15,56,4,5);
}

function randomSequence(seed) {
  return () => ((seed = Math.imul(seed,1664525) + 1013904223 >>> 0) / 4294967296);
}

function cloud({rect:r},x,y,size,shade,light) {
  const q = v => Math.round(v*size);
  for (const [dx,ry] of [[-19,4],[-10,9],[0,13],[10,7],[18,5]]) {
    const radius = q(ry);
    for(let dy=0;dy<=radius;dy++){
      const half=Math.round(Math.sqrt(radius**2-dy**2)*1.25);
      r(light,x+q(dx)-half-2,y-dy-1,half*2+3,1);
      r(shade,x+q(dx)-half,y-dy,half*2+2,1);
    }
  }
  r(shade,x-q(30),y,q(58),2);
  r(shade,x-q(17),y+2,q(34),2);
  r(light,x-q(34),y+4,q(21),1);
  r(light,x+q(11),y+5,q(20),1);
}

const height = 192;
const water = 146;
function landscape(w, sun, mobile) {
  const random = randomSequence(491);
  return layer(w,height,(b,ctx)=>{
    const {rect:r,oval:o,poly:p} = b;
    const sky = ctx.createLinearGradient(0,0,0,height);
    for (const [at,color] of [[0,'#161314'],[.23,'#482629'],[.48,'#ad4325'],[.64,'#ef6623'],[.76,'#ffaf4f'],[.77,'#b74b27'],[1,'#391c20']]) {
      sky.addColorStop(at,color);
    }
    r(sky,0,0,w,height);
    const glow = ctx.createRadialGradient(sun,124,8,sun,124,98);
    glow.addColorStop(0,'#ffa636'); glow.addColorStop(1,'#ff772200');
    r(glow,0,0,w,water);
    o('#ffefa5',sun,125,19);
    o('#fff9c6',sun,125,17);
    r('#ffbd72',sun-22,135,44,1);r('#ffb366',sun-20,139,40,2);
    // Narrow sunlit cirrus and banks of cumulus on the horizon.
    for(let i=0;i<72;i++) {
      const y=90+Math.floor(random()*50);
      r('#ffdf903d',random()*w,y,random()*32+2,1);
    }
    cloud(b,sun-90,98,1.4,'#a84429','#ff9950');
    cloud(b,sun+58,103,1.6,'#af412a','#ff9950');
    cloud(b,sun+24,121,.56,'#ee7331','#ffc665');
    cloud(b,sun-32,130,.59,'#ee7331','#ffc665');
    for (let i=0;i<410;i++) {
      const y=water+Math.floor(random()*46);
      r(random()>.45?'#ffb38388':'#28182355',random()*w,y,random()*14+1,1);
    }
    // The central channel stays clear for the animated reflections.
    const coast = mobile ? 70 : 96;
    for(let x=0;x<w;x++){
      const d = Math.abs(x-sun);
      const far = 148 - Math.min(39,Math.max(0,(d-13)*.41)) + Math.sin(x*.21)*2 + Math.sin(x*.09)*4;
      if (far < water) r('#a34020',x,far,1,water-far+1);
      if (d<28) continue;
      const ridge = 153-Math.min(30,(d-22)*.29)+Math.sin(x*.15)*2+Math.sin(x*.045)*5+random()*2;
      if(ridge<151) r('#682b20',x,ridge,1,152-ridge);
      const h = 165-Math.min(28,(d-coast*.56)*.44)+Math.sin(x*.13)*2+random()*3;
      if(h<162) {
        r('#401e1a',x,h,1,163-h);
        if(random()<.26) r('#ffc876',x,h+2,1,1);
      }
    }
    // Balinese split roof silhouettes on the nearest headland.
    const hill = sun-(mobile?91:141);
    for(let x=0;x<w;x++){
      const y=161+Math.pow((x-hill)/8,2) + Math.sin(x*.22)*2+random()*3;
      if(y<height) r('#211616',x,y,1,height-y);
      if(y<178 && random()>.65) o('#211616',x,Math.floor(y),2);
    }
    for (const [x,y,tiers] of [[hill,133,4],[hill-16,140,3],[hill+15,146,2]]) {
      r('#211616',x-4,y+4,8,168-y);
      r('#211616',x-1,y-7,2,9);
      for(let i=0;i<tiers;i++){
        const a=y+7*i;
        p('#211616',x,a-4,x+6+i,a+2,x+8+i,a+2,x+6+i,a+4,x-6-i,a+4,x-8-i,a+2,x-6-i,a+2);
        r('#ffac6e',x+2,a+4,1,2);
      }
    }
    for(let i=0;i<90;i++) {
      const x = Math.floor(random()*w);
      const y = Math.floor(random()*90);
      r('#fff3e088',x,y,1,1);
    }
    if(!mobile) {
      const dusk = ctx.createLinearGradient(0,0,w,0);
      dusk.addColorStop(0,'#110f0f');dusk.addColorStop(.27,'#181211f7');
      dusk.addColorStop(.44,'#231313dc');dusk.addColorStop(.66,'#46180000');
      r(dusk,0,0,w,height);
    }
  });
}

function palm(b,x,y,size) {
  const {rect:r,poly:p}=b;
  const color='#140f10';
  p(color,x-1,y,x+2,y,x+18,192,x+10,192);
  for (const [dx,dy,bend] of [[-27,3,8],[-21,16,12],[-9,20,5],[-18,-10,4],[8,-17,3],[21,-8,6],[26,7,7],[18,17,7]]) {
    for(let i=0;i<=26;i++){
      const t=i/26, h=Math.sin(t*Math.PI);
      const length=1+Math.floor(size*h*(i%4===0?3:6));
      r(color,x+dx*t*size,y+size*(dy*t-bend*h),2,length);
    }
  }
}

export function makeScene(canvas) {
  const ctx=canvas.getContext('2d',{alpha:false});
  if (!ctx) return null;
  const {rect:r,oval:o,poly:p}=brushes(ctx);
  const plane=layer(146,95,airplane);
  const haze=layer(90,34,b=>cloud(b,42,18,1.12,'#9d4430','#eb7043'));
  const random=randomSequence(7531);
  const stars=Array.from({length:32},()=>[random(),random()*85,random()*6]);
  const flashes=Array.from({length:72},()=>[random()-.5,random()*42,random()*6]);
  let backdrop,foreground,w,sun,mobile,center;
  function resize() {
    const ratio=canvas.clientWidth/canvas.clientHeight;
    if(!Number.isFinite(ratio)||!ratio) return;
    mobile = window.matchMedia('(max-width:760px)').matches;
    w = Math.max(mobile?220:366, Math.round(height*ratio));
    canvas.width=w;canvas.height=height;
    center=Math.round(mobile?w*.47:w*.5+Math.min(w*.24,116));
    sun=Math.min(w-42,center+(mobile?65:79));
    backdrop=landscape(w,sun,mobile);
    foreground=layer(w,height,b=>{
      const x=Math.min(w-9,sun+58);
      const {rect:r,oval:o}=b;
      palm(b,x,123,1.27);
      palm(b,x-13,148,.8);
      for(let i=0;i<w;i++){
        const thick=i-x+50;
        if (thick<0) continue;
        const y=Math.round(195-Math.min(46,thick*.55)+Math.sin(i*.045)*4+Math.sin(i*.26)*2+Math.sin(i*.6)*2);
        if(y<194) {
          r('#140f10',i,y,1,196-y);
          o('#140f10',i,y,3);
          if(i%7===0) r('#78351f',i,y-2,2,2);
          if(i%13===2) r('#ffbe62',i,y+3,2,1);
        }
      }
    });
    ctx.imageSmoothingEnabled=false;
  }

  function draw(t) {
    if(!backdrop) return;
    ctx.drawImage(backdrop,0,0);
    for(const [x,y,phase] of stars){
      const a=Math.sin(t*1.7+phase);
      const len=a>.7?2:a>.1?1:0;
      ctx.globalAlpha=.55+.4*a;
      const px=Math.floor(x*w);
      if(!mobile && px<w*.52) continue;
      r('#fff5dc',px-len,y,len*2+1,1);
      r('#fff5dc',px,y-len,1,len*2+1);
    }
    for(const [u,v,phase] of flashes){
      ctx.globalAlpha=.6+.4*Math.sin(t*3.5+phase);
      r('#fff1a5',sun+u*(16+v*.95)-2,water+v,3+phase,1);
    }

    const start=mobile?-80:w*.5-24;
    const span=w-start+80;
    for(let i=0;i<3;i++){
      const x=start+(i*span/3+t*3)%span;
      ctx.globalAlpha=.46*Math.min(1,(x-start)/58);
      ctx.drawImage(haze,Math.round(x),[53,12,41][i]);
    }
    ctx.globalAlpha=1;
    // A short meteor pass leaves the reading area clear.
    const pass = (t % 15) - 5;
    if (pass >= 0 && pass < 1) {
      for (let i=0; i<30; i++) {
        ctx.globalAlpha=Math.sin(pass*Math.PI)*(30-i)/30;
        r(cream,center-43-pass*51+i,4+pass*31-i*.6,i<4?2:1,1);
      }
      ctx.globalAlpha=1;
    }
    // Two small birds over the horizon.
    for(let i=0;i<2;i++){
      const x=sun-26+i*12+Math.round(Math.sin(t*.28)*9);
      const y=111+i*4, wing=Math.round(2*Math.cos(t*3+i));
      r('#562418',x,y,2,1);
      for(let side of [-1,1]) {
        r('#562418',x+side*2,y-1,2,1);
        r('#562418',x+side*4,y-1+wing,2,1);
      }
    }
    ctx.drawImage(foreground,0,0);
    ctx.save();
    ctx.translate(center-69+Math.round(3*Math.sin(t*.8)), Math.round(22+4*Math.sin(t*1.6)));
    // Scarf and wake trail behind the cockpit.
    for(let x=83;x<117;x++){
      const offset=Math.round(44+3*Math.sin(t*6-x*.21)+(83-x)*.13);
      const len=x>111?3:6;
      r(ink,x,offset-1,1,len+2);r('#f63f32',x,offset,1,len);
      r('#ff9670',x,offset,1,1);
    }
    for(let i=0;i<3;i++){
      const x=142+Math.round((t*51+i*17)%52);
      r('#fff4c659',x,49+i*10,18-i*3,1);
    }
    ctx.drawImage(plane,0,0);
    for(const x of [50,63]) {
      const blink=t%4.7>4.51;
      r(ink,x,blink?35:31,3,blink?1:6);
      if(!blink) r(cream,x,31,1,1);
    }
    // A propeller spins around a horizontal axle, foreshortened edge-on.
    const phase=t*10;
    for(let i=-26;i<=26;i++){
      const x=10+Math.round(Math.cos(phase)*i*.135);
      const y=63+Math.round(Math.sin(phase)*i);
      r(ink,x-2,y-2,5,5);
    }
    for(let i=-26;i<=26;i++){
      const x=10+Math.round(Math.cos(phase)*i*.135);
      const y=63+Math.round(Math.sin(phase)*i);
      r(Math.abs(i)>21?gold:'#bdb9dc',x-1,y-1,3,3);
    }
    o(ink,10,63,7,6);o(gold,10,63,5,4);r(cream,7,61,4,2);
    ctx.restore();
  }
  return {resize,draw};
}
