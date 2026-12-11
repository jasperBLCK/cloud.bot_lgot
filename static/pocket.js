// В памятку попадают только данные открытой карточки. Ответов анкеты здесь нет.
function openPocket(measure) {
  const documents = measure.documents?.filter(doc=>doc.trim()) || [];
  const note = {
    title:measure.title,
    category:measure.category,
    date:new Date().toLocaleDateString('ru-RU'),
    demo:measure.is_demo ? 'Учебный пример без проверки экспертом' : '',
    rows:[
      {label:'Куда обратиться', text:measure.where_to_apply, symbol:'pin'},
      {label:'Первый шаг', text:measure.how_to_apply?.[0], symbol:'arrow'},
      {label:'Что может понадобиться', docs:documents, symbol:'check'}
    ].filter(row=>row.text || row.docs?.length)
  };
  const host=byId('pocket-body');
  host.innerHTML=`
    <div class="pocket-scroll" tabindex="0" role="region" aria-label="Содержание памятки">
      <article class="pocket-ticket">
        <header>
          <div class="pocket-stamp">
            <img src="/static/img/mark.svg?v=6" width="32" height="32" alt="Сфера">
            <span>${escapeHtml(note.category)}</span>
            <time aria-label="Дата создания памятки ${note.date}">${note.date}</time>
          </div>
          <h4>${escapeHtml(note.title)}</h4>
        </header>
        <div class="pocket-items">
          ${note.demo?`<p class="pocket-demo">${note.demo}</p>`:''}
          ${note.rows.map(row=>`
            <section>
              <h5>${icon(row.symbol)}${row.label}</h5>
              ${row.docs ? '<ul>'+row.docs.map(doc=>'<li>'+escapeHtml(doc)+'</li>').join('')+'</ul>'
                : '<p>'+escapeHtml(row.text)+'</p>'}
            </section>`).join('')}
        </div>
      </article>
    </div>
    <div class="pocket-actions">
      <button class="btn btn-primary" id="pocket-save">${icon('downArrow')}Скачать картинку</button>
      <p class="muted-text" role="status">PNG без ответов анкеты. Доступен офлайн.</p>
    </div>`;
  showDialog('pocket');
  const save=host.querySelector('#pocket-save');
  const status=host.querySelector('[role=status]');
  save.onclick=async()=>{
    save.disabled=true;
    status.textContent='Готовим файл…';
    try {
      const file=await pocketImage(note,host.querySelector('img'));
      if (!file || !save.isConnected || !byId('modal-pocket').classList.contains('open')) return;
      const link=document.createElement('a');
      link.href=URL.createObjectURL(file);
      link.download='sfera.png';
      link.click();
      setTimeout(()=>URL.revokeObjectURL(link.href),30000);
      status.textContent='Ищите sfera.png в загрузках браузера.';
    } catch {
      status.textContent='Не удалось сохранить картинку. Повторите попытку или сделайте снимок экрана.';
    } finally {save.disabled=false;}
  };
}

// Размер картинки не зависит от окна браузера. Сначала вычисляем переносы строк
// и высоту талона, чтобы на маленьком экране не обрезать длинные названия.
async function pocketImage(note,logo) {
  await Promise.all([document.fonts.ready,logo.decode().catch(()=>{})]);
  const paper=document.createElement('canvas');
  const ctx=paper.getContext('2d');
  const width=1000, inset=86, ink='#102b33', teal='#006f80';
  const lines=[];
  let y=95;
  function text(value,size,weight,color=ink,x=inset,right=width-inset) {
    ctx.font=weight+' '+size+'px "Golos Text", Arial, sans-serif';
    const lineHeight=Math.ceil(size*1.3);
    const write=line=>{
      if(y>7700) throw new RangeError('Текст слишком длинный для одной картинки');
      lines.push({line,color,x,y,font:ctx.font});
      y+=lineHeight;
    };
    let line='';
    for(const word of value.trim().split(/\s+/)) {
      const merged=line?line+' '+word:word;
      if(ctx.measureText(merged).width<=right-x) { line=merged;continue; }
      if(line)write(line);
      line='';
      for(const char of word) {
        if(ctx.measureText(line+char).width>right-x){write(line);line='';}
        line+=char;
      }
    }
    if(line)write(line);
  }
  text('Сфера',37,680,ink,inset+92);
  y=98;
  text('Создано '+note.date,32,500,teal,width-inset-330);
  y=205;
  text(note.category,34,550,teal);
  y+=8;
  text(note.title,56,690);
  const cut=y+43;
  y=cut+44;
  if(note.demo) {text(note.demo,31,550,'#824600');y+=28;}
  for(const row of note.rows) {
    text(row.label,38,640,teal);
    y+=12;
    if(row.docs) {
      for(const doc of row.docs){
        lines.push({box:true,x:inset,y:y+8});
        text(doc,37,430,ink,inset+52);
        y+=12;
      }
    } else text(row.text,37,430);
    y+=38;
  }
  paper.width=width;
  paper.height=y+52;
  ctx.fillStyle='#caeff4';
  ctx.fillRect(0,0,width,paper.height);
  ctx.beginPath();
  ctx.roundRect(32,32,width-64,paper.height-64,46);
  ctx.save();
  ctx.clip();
  ctx.fillStyle='white';
  ctx.fillRect(0,0,width,paper.height);
  const sky=ctx.createLinearGradient(0,0,width,cut);
  sky.addColorStop(0,'#e7fbfc');
  sky.addColorStop(1,'#a4edf4');
  ctx.fillStyle=sky;
  ctx.fillRect(0,0,width,cut);
  ctx.strokeStyle='#6ebbc4';
  ctx.lineWidth=3;
  ctx.setLineDash([12,12]);
  ctx.beginPath();ctx.moveTo(32,cut);ctx.lineTo(width-32,cut);ctx.stroke();
  ctx.restore();
  ctx.fillStyle='#caeff4';
  for(const x of [32,width-32]) {
    ctx.beginPath();ctx.arc(x,cut,25,0,Math.PI*2);ctx.fill();
  }
  if(logo.naturalWidth) ctx.drawImage(logo,inset,80,68,68);
  ctx.textBaseline='top';
  for(const entry of lines) {
    if(entry.box) {
      ctx.strokeStyle=teal;ctx.lineWidth=3;
      ctx.beginPath();ctx.roundRect(entry.x,entry.y,28,28,6);ctx.stroke();
    } else {
      ctx.fillStyle=entry.color;
      ctx.font=entry.font;
      ctx.fillText(entry.line,entry.x,entry.y);
    }
  }
  return new Promise((resolve,reject)=>paper.toBlob(file=>file?resolve(file):reject(),'image/png'));
}
