'use strict';

const slides=[...document.querySelectorAll('section')];
const $=selector=>document.querySelector(selector);
const prev=$('#prev'), next=$('#next'), full=$('#full'), pause=$('#motion');
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
let current=0, paused=false, startTouch=null;
const buttons=slides.map((slide,i)=>{
  const button=document.createElement('button');
  button.title=(i+1)+'. '+slide.getAttribute('aria-label');
  button.setAttribute('aria-label',button.title);
  button.onclick=()=>go(i);
  $('nav').append(button);
  return button;
});

function go(index) {
  const page=Math.min(slides.length-1,Math.max(0,index));
  const title=slides[page].getAttribute('aria-label');
  const focusInFrame=slides[current].contains(document.activeElement);
  document.body.style.setProperty('--dir',page>=current?1:-1);
  document.body.dataset.scene=String(page+1);
  slides.forEach((s,i)=>{
    s.hidden=page!==i;
    s.classList.toggle('current',i===page);
    if(i===page) buttons[i].setAttribute('aria-current','page');
    else buttons[i].removeAttribute('aria-current');
  });
  prev.disabled=page===0;
  next.title=page===slides.length-1?'В начало':'Дальше (→)';
  next.setAttribute('aria-label',page===slides.length-1?'В начало':'Дальше');
  next.textContent=page===slides.length-1?'↺':'→';
  $('output').textContent=(page+1)+' / '+slides.length;
  $('output').setAttribute('aria-label','Слайд '+(page+1)+' из '+slides.length+'. '+title);
  document.title=title+' · Сфе́ра';
  current=page;
  if(focusInFrame){slides[current].tabIndex=-1;slides[current].focus({preventScroll:true});}
  if(location.hash!=='#'+(current+1)) {
    const url=new URL(location.href);
    url.hash=String(current+1);
    try{history.replaceState(null,'',url);}catch{location.hash=current+1;}
  }
  scrollTo(0,0);
}
function readHash(){
  const n=Number(location.hash.slice(1));
  go(Number.isInteger(n)&&n>0?n-1:0);
}
prev.onclick=()=>go(current-1);
next.onclick=()=>go((current+1)%slides.length);
window.addEventListener('hashchange',readHash);
$('.logo').onclick=e=>{e.preventDefault();go(0);};
document.addEventListener('keydown',e=>{
  if(e.ctrlKey||e.altKey||e.metaKey||e.target.matches('input'))return;
  if(e.target.closest('button,a') && ['Enter',' '].includes(e.key))return;
  if(e.code==='KeyF') full.click();
  else if(['ArrowRight','ArrowDown',' ','PageDown','Enter'].includes(e.key))go(current+1);
  else if(['ArrowLeft','ArrowUp','PageUp'].includes(e.key))go(current-1);
  else if(e.key==='Home')go(0);
  else if(e.key==='End')go(slides.length-1);
  else return;
  e.preventDefault();
});
let swipeTime=0;
$('main').addEventListener('click',e=>{
  if(e.target.closest('button,a,label,input') || window.getSelection()?.toString() || performance.now()-swipeTime<380)return;
  go(current+1);
});
document.addEventListener('touchstart',e=>{
  startTouch=e.touches.length===1 ? e.touches[0] : null;
},{passive:true});
document.addEventListener('touchend',e=>{
  if(!startTouch)return;
  const dx=e.changedTouches[0].clientX-startTouch.clientX;
  const dy=e.changedTouches[0].clientY-startTouch.clientY;
  if(Math.abs(dx)>50 && Math.abs(dx)>Math.abs(dy)*1.6){
    swipeTime=performance.now();
    go(current+(dx<0?1:-1));
  }
  startTouch=null;
},{passive:true});

full.hidden=!document.fullscreenEnabled;
full.onclick=async()=>{
  try{
    if(document.fullscreenElement)await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
  }catch{full.hidden=true;}
};
document.addEventListener('fullscreenchange',()=>{
  const text=document.fullscreenElement?'Выйти из полноэкранного режима':'Во весь экран';
  full.title=text+' (F)';
  full.setAttribute('aria-label',text);
});

function animateChange(node) {
  if(paused||reduced.matches)return;
  node.animate([{opacity:.3,transform:'translateY(12px) scale(.96)'},{opacity:1,transform:'none'}],
    {duration:420,easing:'cubic-bezier(.16,1,.3,1)'});
}
const phrases=[$('blockquote').textContent,'Каких документов не хватает? Подскажите, где их получить и до какого числа нужно принести.'];
const examples={
  work:'Пособие при первом поиске работы',
  home:'Жильё по договору найма',
  legal:'Бесплатная юридическая помощь'
};
const field=$('.search input');
const prompts=[...document.querySelectorAll('[data-file]')];
const patterns={work:/работ|трудоустро|занятост|ваканс/,home:/жить|квартир|жиль|жилищ|найм|дома/,legal:/правов|юри|адвокат|консультац/};
function pickTicket(name){
  const img=$('.ticket img');
  $('.ticket').hidden=!name;
  $('#save').hidden=!name;
  $('#missing').hidden=!!name;
  for(const button of prompts)button.setAttribute('aria-pressed',String(button.dataset.file===name));
  if(!name)return;
  img.alt='Учебный пример. '+examples[name];
  if(img.getAttribute('src')===tickets[name])return;
  img.src=tickets[name];
  $('#save').href=img.src;
  animateChange(img);
}
for(const button of prompts){
  button.onclick=()=>{
    field.value=button.textContent;
    pickTicket(button.dataset.file);
  };
}
field.addEventListener('focus',()=>field.select());
field.addEventListener('input',()=>{
  const text=field.value.toLowerCase();
  pickTicket(Object.keys(patterns).find(key=>patterns[key].test(text)));
});
// Сохранённый результат /api/simulate для учебного профиля Артёма.
const routes=[...document.querySelectorAll('.plan [data-case]')];
const shots=[...document.querySelectorAll('.plan .phones img')];
const summary=$('.scenario');
const initialSummary=summary.innerHTML;
routes.forEach((button,index)=>{
  button.onclick=()=>{
    routes.forEach(b=>b.setAttribute('aria-pressed',String(b===button)));
    summary.innerHTML=index
      ? '<strong>4 меры в подборе</strong><p>Стипендия выйдет из списка. Появится пособие при поиске работы, условия нужно уточнить.</p>'
      : initialSummary;
    shots.forEach((shot,i)=>shot.hidden=i<index || i>index+1);
    animateChange(summary);
    animateChange(shots[index+1]);
  };
});

$('#calendar').onclick=()=>{
  const tomorrow=new Date();
  tomorrow.setDate(tomorrow.getDate()+1);
  const day=[tomorrow.getFullYear(),tomorrow.getMonth()+1,tomorrow.getDate()].map(n=>String(n).padStart(2,'0')).join('');
  const stamp=new Date().toISOString().replace(/[-:]|\.\d+/g,'');
  const lines=[
    'BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//Sfera//Visit//RU','BEGIN:VEVENT',
    'UID:'+crypto.getRandomValues(new Uint32Array(4)).join('-')+'@sfera.local',
    'DTSTAMP:'+stamp,'DTSTART;VALUE=DATE:'+day,'SUMMARY:Подготовиться к визиту',
    'BEGIN:VALARM','TRIGGER:PT9H','ACTION:DISPLAY','DESCRIPTION:Проверить план визита',
    'END:VALARM','END:VEVENT','END:VCALENDAR',''
  ];
  const link=document.createElement('a');
  link.download='visit.ics';
  link.href=URL.createObjectURL(new Blob([lines.join('\r\n')],{type:'text/calendar;charset=utf-8'}));
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),30000);
  $('#calendar-note').textContent='Откройте visit.ics и сохраните событие на завтра.';
};
const choices=[...document.querySelectorAll('.visit .topics button')];
choices.forEach((button,index)=>{
  button.onclick=()=>{
    choices.forEach(b=>b.setAttribute('aria-pressed',String(b===button)));
    $('blockquote').textContent=phrases[index];
    animateChange($('blockquote'));
  };
});

// Keep the WebGL surface alive through transitions. The poster works offline without GL.
const canvas=$('canvas');
let renderer, frame, last=0, time=0, tx=0, ty=0, x=0, y=0, darkness=0;
function draw(now) {
  const dt=last?Math.min(.04,(now-last)/1000):0;
  last=now;
  time+=dt*1.16;
  const amount=1-Math.exp(-dt*5);
  x+=(tx-x)*amount; y+=(ty-y)*amount;
  darkness+=((current===3?1:0)-darkness)*amount;
  renderer.draw(time,x,y,darkness);
  frame=requestAnimationFrame(draw);
}
function motionState(){
  cancelAnimationFrame(frame);
  document.body.classList.toggle('paused',paused);
  pause.hidden=reduced.matches;
  pause.title=paused?'Включить анимацию':'Остановить анимацию';
  pause.setAttribute('aria-label',pause.title);
  pause.textContent=paused?'▷':'Ⅱ';
  if(document.hidden||reduced.matches||paused){
    canvas.hidden=reduced.matches;
    return;
  }
  if(!renderer){
    try{renderer=glassRenderer(canvas,true);}catch{renderer=null;}
  }
  canvas.hidden=!renderer;
  last=0;
  if(renderer)frame=requestAnimationFrame(draw);
}
document.addEventListener('pointermove',e=>{
  tx=e.clientX/innerWidth*2-1;
  ty=e.clientY/innerHeight*2-1;
});
canvas.addEventListener('webglcontextlost',()=>{cancelAnimationFrame(frame);canvas.hidden=true;});
pause.onclick=()=>{paused=!paused;motionState();};
reduced.addEventListener('change',motionState);
document.addEventListener('visibilitychange',motionState);
pickTicket('work');
readHash();
motionState();

document.querySelectorAll('.fund-menu button').forEach(button=>{
  button.addEventListener('click',()=>{
    for(const choice of document.querySelectorAll('.fund-menu button')){
      const active=choice===button;
      choice.setAttribute('aria-pressed',String(active));
      document.getElementById(choice.getAttribute('aria-controls')).hidden=!active;
    }
  });
});
