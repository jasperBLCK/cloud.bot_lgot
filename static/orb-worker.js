importScripts('/static/orb.js');

const motion=orbitMotion();
let canvas, renderer, frame, dark=false, ready=false;
function draw(){
  renderer.draw(motion.time,motion.x,motion.y,dark);
  if(!ready){ ready=true; postMessage('ready'); }
}
function tick(now){
  motion.advance(now);
  draw();
  frame=requestAnimationFrame(tick);
}
onmessage=({data})=>{
  if(data.surface){
    canvas=data.surface;
    dark=data.dark;
    canvas.addEventListener('webglcontextlost',()=>postMessage('lost'));
    renderer=glassRenderer(canvas);
    if(!renderer)postMessage('lost');
    return;
  }
  if(!renderer)return;
  if(data.w){
    if(canvas.width!==data.w)canvas.width=data.w;
    if(canvas.height!==data.h)canvas.height=data.h;
    draw();
  }else if('running' in data){
    cancelAnimationFrame(frame);
    motion.pause();
    if(data.reduced)motion.reset();
    dark=data.dark;
    draw();
    if(data.running)frame=requestAnimationFrame(tick);
  }else if('tx' in data){
    motion.tx=data.tx;
    motion.ty=data.ty;
  }
};
