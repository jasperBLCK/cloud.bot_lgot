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
      gl.uniform1f(night,Number(dark));
      gl.drawArrays(gl.TRIANGLES,0,3);
    },
    destroy(){
      gl.deleteBuffer(buffer);
      gl.deleteProgram(program);
      gl.getExtension('WEBGL_lose_context')?.loseContext();
    }
  };
}
