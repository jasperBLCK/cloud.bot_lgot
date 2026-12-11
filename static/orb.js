// Orthographic ray / sphere intersection, polished flutes and moving studio lights.
function glassRenderer(canvas, full = false) {
  const gl = canvas.getContext("webgl", {
    antialias:false, alpha:true, premultipliedAlpha:false, preserveDrawingBuffer:full
  });
  if (!gl) return null;
  const program = gl.createProgram();
  function addShader(type, source) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(shader));
    gl.deleteShader(shader);
  }
  addShader(gl.VERTEX_SHADER, 'attribute vec2 pos;void main(){gl_Position=vec4(pos,0.,1.);}');
  addShader(gl.FRAGMENT_SHADER, `
  precision highp float;
  uniform vec2 size, cursor;
  uniform float t, night;
  const vec3 white = vec3(1.);
  float peak(float x, float w) { return exp(-x*x*w*w); }
  float shine(float x, float w) {return 1./(1.+x*x*w*w);}
  void main(){
    vec2 p = vec2(gl_FragCoord.x,size.y-gl_FragCoord.y)*2./size.x-1.;
    p.y = -p.y;
    float r = length(p);
    if (r >= 1.) {gl_FragColor=vec4(0.);return;}
    float z = sqrt(max(0.,1.-r*r));
    vec3 n = vec3(p,z);
    float tilt = .31+.12*sin(t*.31)+.115*cursor.x;
    float bend = .40+.12*sin(t*.27)+.14*cursor.y;
    vec3 axis = normalize(vec3(tilt,1.,-bend));
    float latitude = asin(dot(n,axis));
    float ring = latitude*3.82 + .05*sin(t*.5) + .12;
    float d = fract(ring+.5)-.5;
    float glass = sin(6.283*ring);
    float cut = peak(d,16.)-.46*peak(d+.066,12.);
    vec3 m = normalize(n + axis*(.024*glass + .14*cut));
    vec3 ray = reflect(vec3(0.,0.,-1.),m);
    float az = atan(p.y,p.x+.00001);
    float roll = az+.12*sin(.33*t)+cursor.x*.15;
    float shimmer=cos(roll*6.+1.1*t);
    float noise=sin(roll*32.+1.4*t)*.085 + .07*cos(roll*18.-.3*t);
    float view = clamp(m.z,0.,1.);
    float edge = smoothstep(.60,1.,r);
    float k = .50+.30*sin(5.*roll+2.*r+.6*t)+.18*shimmer;
    float rim = peak(view-.435-.035*shimmer,6.)*(.25+.75*k)
              + peak(view-.16,11.)*(.6-.4*shimmer);
    vec3 lightIce = mix(vec3(.847,.984,.997),vec3(.46,.886,.938),.61*r*r+.22*sin(3.*p.x-3.*p.y+t*.4)+.065*glass);
    vec3 color=mix(lightIce,vec3(.158,.651,.746),rim*.66);
    color=mix(color,vec3(.035,.313,.39),peak(view-.32-.035*noise,19.)*edge*max(0.,cos(roll*5.-.1*t)));
    float darkArc = peak(view-.195-.04*shimmer,45.)*(.4+.28*cos(roll*7.+t*.55));
    color=mix(color,vec3(.055,.455,.54),darkArc);
    color=mix(color,vec3(.01,.205,.28)+vec3(.01,.235,.25)*k,night*.78);
    // Wide softbox, narrow strips reflected at grazing angles, and inner caustic.
    float soft = peak(ray.x*.63+ray.y-.81+.06*sin(t*.4),5.)*.38;
    float arc = view-.26-.05*cos(3.*roll+t*.33)-.014*noise;
    float gloss = shine(arc,115.)*.69+shine(arc-.055,68.)*.46+
         peak(view-.478-.064*shimmer,20.)*k*.72 +
         peak(view-.07,15.)*.89;
    float streak = peak(ray.x+.18*ray.y-.47*sin(.35*t),6.) * edge;
    float spot = peak(roll-1.42-.45*sin(.47*t),6.)*peak(view-.28,5.);
    float spot2 = peak(roll-2.67-.19*cos(.5*t),11.)*peak(view-.32,3.);
    float lumen=gloss*(.45+.50*k)+soft+spot*.88+spot2+streak*.56;
    color = mix(color,white,clamp(lumen*(1.-night*.38),0.,1.));
    float line = shine(d,75.)+.56*shine(d+.054,125.)+.38*shine(d-.048,170.);
    float power = .50+.41*edge+.23*cos(10.*p.x+latitude*6.+t*.54);
    color=mix(color,vec3(.015,.565,.67),power*(.35*peak(d+.025,43.)+.14*peak(d-.081,32.)));
    color+=vec3(.08,.035,.01)*power*cut;
    color=mix(color,white,clamp((line+.25*peak(d,12.))*power,0.,1.)*(1.-night*.48));
    float halo = shine(r-.984,490.)*.86 + shine(r-.94+.007*shimmer,310.)*.38;
    color=mix(color,white,halo);
    color=mix(color,mix(vec3(.75,.963,.989),vec3(.01,.17,.23),night),.56*(1.-smoothstep(.15,.80,r)));
    color=mix(color,vec3(.014,.116,.16),.54*night*(1.-smoothstep(.41,.84,r)));
    gl_FragColor=vec4(color,1.);
  }`);
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program,gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(program));
  gl.useProgram(program);
  const buffer=gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
  gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);
  const pos=gl.getAttribLocation(program,"pos");
  gl.enableVertexAttribArray(pos);
  gl.vertexAttribPointer(pos,2,gl.FLOAT,false,0,0);
  const [size, cursor, t, night]=['size','cursor','t','night'].map(k=>gl.getUniformLocation(program,k));
  return {
    draw(time=0,x=0,y=0,dark=false){
      gl.viewport(0,0,canvas.width,canvas.height);
      gl.uniform2f(size,canvas.width,canvas.height);
      gl.uniform2f(cursor,x,y);
      gl.uniform1f(t,time);
      gl.uniform1f(night,dark?1:0);
      gl.drawArrays(gl.TRIANGLES,0,3);
    },
    destroy(){
      gl.deleteBuffer(buffer);
      gl.deleteProgram(program);
      gl.getExtension('WEBGL_lose_context')?.loseContext();
    }
  };
}

// Two-stage smoothing keeps the surface moving when the pointer abruptly stops.
function orbitMotion() {
  let previous=null, step=0, sx=0, sy=0;
  return {
    x:0,y:0,time:0,tx:0,ty:0,
    pause(){ previous=null; step=0; },
    reset(){ this.pause(); this.time=this.x=this.y=this.tx=this.ty=sx=sy=0; },
    advance(now){
      if(previous!==null){
        const dt=Math.max(0, Math.min(.05,(now-previous)/1000));
        step=step?step+.25*(dt-step):dt;
        this.time+=step*1.16;
        const follow=1-Math.exp(-step*9);
        sx+=(this.tx-sx)*follow;
        sy+=(this.ty-sy)*follow;
        this.x+=(sx-this.x)*follow;
        this.y+=(sy-this.y)*follow;
      }
      previous=now;
    }
  };
}

// The upper hemisphere is the only visible part on wide screens.
function mountOrbit(stage) {
  const globe=stage.querySelector('.globe');
  const canvas=globe.querySelector('canvas');
  const toggle=stage.querySelector('.pause');
  const root=document.documentElement;
  const controller=new AbortController();
  const options={signal:controller.signal};
  let renderer=null, worker=null, frame=0, visible=false, paused=false;
  const motion=orbitMotion();
  let reduced=root.dataset.motion==='reduce';
  const compact=matchMedia("(max-width:740px)");
  const lowPower=matchMedia('(pointer:coarse)').matches;

  const pieces=[...globe.querySelectorAll('.topic')];
  const wideAngles=pieces.map(piece=>Number(piece.dataset.angle));
  const narrowAngles=[-28,28,-151,151];
  let radius=0, angles=wideAngles, dark=root.dataset.theme==='dark';
  // With OffscreenCanvas the GL loop runs independently of form rendering and scrolling.
  function poster(){
    worker?.terminate();
    worker=null;
    renderer=null;
    globe.classList.remove('rendered');
  }
  try {
    if(window.Worker && canvas.transferControlToOffscreen && window.OffscreenCanvas) {
      worker=new Worker('/static/orb-worker.js');
      worker.onmessage=({data})=>{
        if(data==='ready')globe.classList.add('rendered');
        else if(data==='lost')poster();
      };
      worker.onerror=poster;
      const surface=canvas.transferControlToOffscreen();
      worker.postMessage({surface,dark},[surface]);
    } else {
      renderer=glassRenderer(canvas);
      globe.classList.toggle('rendered',!!renderer);
    }
  } catch { poster(); }
  function resize(){
    const width=canvas.clientWidth;
    if(!width)return;
    radius=width/2;
    angles=compact.matches?narrowAngles:wideAngles;
    if(renderer||worker){
      const w=Math.round(Math.min(width*devicePixelRatio,lowPower?860:1400));
      const h=Math.round(w*canvas.clientHeight/width);
      if(worker) worker.postMessage({w,h});
      else if(canvas.width!==w || canvas.height!==h) {
        canvas.width=w;
        canvas.height=h;
      }
    }
    draw();
  }
  function draw(){
    const {time,x,y}=motion;
    renderer?.draw(time,x,y,dark);
    pieces.forEach((piece,i)=>{
      const phi=angles[i]+(reduced?0:1.75*Math.sin(.51*time+i*1.52)+x*1.9);
      const a=phi*Math.PI/180;
      const tilt=reduced?0:3*Math.sin(time*.6+i)+y*4;
      piece.style.transform=`translate3d(${radius*Math.sin(a)}px,${-radius*Math.cos(a)}px,0) rotate(${tilt}deg)`;
    });
  }
  function tick(now){
    motion.advance(now);
    draw();
    frame=requestAnimationFrame(tick);
  }
  function resume(){
    cancelAnimationFrame(frame);
    motion.pause();
    const running=!document.hidden && visible && !reduced && !paused && !document.querySelector('.modal-backdrop.open');
    worker?.postMessage({running,dark,reduced});
    if(running)frame=requestAnimationFrame(tick);
  }
  function update(){
    reduced=root.dataset.motion==='reduce';
    dark=root.dataset.theme==='dark';
    toggle.hidden=reduced;
    toggle.setAttribute('aria-label',paused?'Включить анимацию':'Приостановить анимацию');
    toggle.title=toggle.getAttribute('aria-label');
    toggle.innerHTML=icon(paused?'play':'pause');
    if(reduced)motion.reset();
    draw();
    resume();
  }
  toggle.addEventListener('click',()=>{paused=!paused;update()},options);
  stage.addEventListener('pointermove',ev=>{
    if(paused || reduced || ev.pointerType==='touch')return;
    const rect=stage.getBoundingClientRect();
    motion.tx=2*(ev.clientX-rect.left)/rect.width-1;
    motion.ty=2*(ev.clientY-rect.top)/rect.height-1;
    worker?.postMessage({tx:motion.tx,ty:motion.ty});
  },options);
  stage.addEventListener('pointerleave',()=>{
    motion.tx=motion.ty=0;
    worker?.postMessage({tx:0,ty:0});
  },options);
  canvas.addEventListener('webglcontextlost',poster,options);
  document.addEventListener('visibilitychange',resume,options);
  window.addEventListener('displaychange',update,options);
  compact.addEventListener("change",resize,options);
  const sizes=new ResizeObserver(resize);
  sizes.observe(canvas);
  const observation=new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;resume()});
  observation.observe(stage);
  const changes=new MutationObserver(()=>{
    if(stage.isConnected) return resume();
    controller.abort();
    cancelAnimationFrame(frame);
    changes.disconnect();
    sizes.disconnect();
    observation.disconnect();
    worker?.terminate();
    renderer?.destroy();
  });
  changes.observe(byId('nav-root'),{childList:true});
  document.querySelectorAll('.modal-backdrop').forEach(node=>changes.observe(node,{attributes:true,attributeFilter:['class']}));
  resize();
  update();
}
