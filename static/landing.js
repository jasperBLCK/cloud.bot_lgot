function mountHome(root,label) {
  const angles=[-24,28,-61,64];
  root.innerHTML=`
  <div class="home">
    <section class="stage" aria-label="Подбор поддержки">
      <div class="globe">
        <canvas aria-hidden="true"></canvas>
        ${topics.map(([title],i)=>`
          <button class="topic topic-${i}" data-angle="${angles[i]}" data-catalog="${title}" aria-label="${title} — показать меры">
            <img src="/static/img/glass-${i}.webp" width="120" height="120" alt="" draggable="false">
            <span>${title} ${icon('diagonal')}</span>
          </button>`).join("")}
      </div>
      <div class="hero-copy">
        <h1 aria-label="Сфера"><span>сф</span><span class="accent">е</span>ра</h1>
        <p>Льготы и выплаты <span>для выпускников</span></p>
        <button class="btn btn-primary btn-lg" data-action="start">${label} ${icon('arrow')}</button>
      </div>
      <button class="pause" aria-label="Приостановить анимацию">${icon('pause')}</button>
      <button class="scroll-hint">Листайте вниз ${icon('downArrow')}</button>
    </section>
    <section class="directory" id="measures" aria-labelledby="measures-heading">
      <div class="page-width">
        <div class="directory-top">
          <h2 id="measures-heading">С чем помочь?</h2>
          <label class="measure-search">
            ${icon('search')}<input type="search" autocomplete="off" id="measure-search" aria-label="Поиск по мерам поддержки" placeholder="Например, «ищу работу»">
          </label>
          <button class="reveal-list" aria-controls="measure-results" aria-expanded="false" disabled>Все меры ${icon('down')}</button>
        </div>
        <div class="category-strip" role="group" aria-label="Темы">
          ${topics.map(([title],i)=>`
            <button type="button" class="choice choice-${i}" data-category="${title}" aria-pressed="false" aria-controls="measure-results" disabled>
              <span class="model"><img src="/static/img/glass-${i}.webp" width="144" height="144" alt="" draggable="false"></span>
              <span class="choice-caption">${i===3?'Юрист':title}<i>${icon('arrow')}</i></span>
            </button>`).join("")}
        </div>
        <div id="measure-results">
          <div class="directory-info">
            <span role="status" id="measure-count">Загружаем меры…</span>
            <span data-demo ${hasExamples?'':'hidden'}>Учебные примеры. Условия ждут проверки экспертом фонда.</span>
            <button type="button" class="text-btn" id="reset-search" hidden>Сбросить ${icon('plus')}</button>
          </div>
          <div class="measure-list"></div>
        </div>
      </div>
    </section>
    <div class="guide page-width">
      <section class="wallet" aria-labelledby="wallet-title" hidden>
        <div class="wallet-copy">
          <h2 id="wallet-title">Памятка с собой</h2>
          <p>Куда идти и что взять. Сохраните картинку на телефон и откройте без интернета.</p>
          <button class="btn" id="open-pass">Открыть памятку ${icon('diagonal')}</button>
        </div>
        <div class="wallet-show">
          <div class="deck">
            <span class="back-pass" aria-hidden="true"></span>
            <span class="back-pass" aria-hidden="true"></span>
            <button class="ticket" type="button" aria-haspopup="dialog"></button>
          </div>
          <div class="flipper">
            <button aria-label="Предыдущая памятка">${icon('next')}</button>
            <span id="ticket-index"></span>
            <button aria-label="Следующая памятка">${icon('next')}</button>
          </div>
        </div>
        <span class="visually-hidden" role="status" id="ticket-name"></span>
      </section>
      <section class="guide-tips" aria-labelledby="faq-title">
        <h2 id="faq-title">Частые вопросы</h2>
        <details name="help"><summary>Что будет в моём плане?${icon('plus')}</summary><p>Куда обратиться, какие документы взять и что сказать на приёме. Можно отмечать готовые документы и добавлять напоминания в календарь.</p></details>
        <details name="help"><summary>Если я не знаю свой статус?${icon('plus')}</summary><p>Выберите «Не знаю» или пропустите вопрос. Мы покажем, что важно уточнить.</p><button class="text-btn" data-dialog="glossary">Словарь терминов ${icon('arrow')}</button></details>
        <details name="help"><summary>А если я из другого региона?${icon('plus')}</summary><p>Укажите, где живёте. В каталоге есть федеральные меры и местные для Смоленской области. Подбор подскажет, когда важна регистрация.</p></details>
        <details name="help"><summary>Мне точно назначат выплату?${icon('plus')}</summary><p>Решение принимает ведомство. Здесь можно заранее проверить условия, уточнить сроки и найти официальный источник.</p></details>
        <details name="help"><summary>Где хранятся ответы?${icon('plus')}</summary><p>В этой вкладке браузера. Сервер сопоставляет ответы с правилами без сохранения анкеты. Чтобы очистить вкладку, нажмите «Стереть ответы».</p><button class="text-btn" data-dialog="how">Подробнее о данных ${icon('arrow')}</button></details>
      </section>
    </div>
  </div>`;
  const home=root.querySelector('.home');
  const find=s=>home.querySelector(s);
  mountOrbit(find('.stage'));
  const search=find('#measure-search');
  const reduced=()=>document.documentElement.dataset.motion==='reduce';
  const scrollToTopics=()=>find('#measures').scrollIntoView({behavior:reduced()?'instant':'smooth'});
  find('.scroll-hint').onclick=()=>{
    scrollToTopics();
    search.focus({preventScroll:true});
  };

  const choices=[...home.querySelectorAll('.choice')];
  const count=find('#measure-count'), list=find('.measure-list'), more=find('.reveal-list');
  const results=find('#measure-results'), reset=find('#reset-search');
  const wallet=mountWallet(find('.wallet'));
  let all=[],matches=[],active='',expanded=false;

  function renderList() {
    const query=search.value.trim();
    const isOpen=expanded || !!(active || query) || !all.length;
    results.hidden=!isOpen;
    more.setAttribute('aria-expanded',String(expanded));
    more.innerHTML=expanded?`Свернуть ${icon('down')}`:`Все меры ${icon('down')}`;
    choices.forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.category===active)));
    matches=isOpen?filterMeasures(all,active,query):all;
    reset.hidden=!(active || query);
    count.textContent=`${matches.length} ${pluralRu(matches.length,'мера','меры','мер')} поддержки`;
    list.innerHTML=(isOpen?matches:[]).map(({measure:m})=>`
      <button class="measure-line" data-id="${escapeHtml(m.id)}">
        <span>${escapeHtml(m.title)}${m.scope!=='federal'?`<small>${escapeHtml(m.regions.join(', '))}</small>`:''}</span>
        ${icon('next')}
      </button>`).join('');
    if(isOpen&&!matches.length){
      list.innerHTML=all.length?`<div class="nothing"><h3>Ничего не нашли</h3>
        <p>Попробуйте «проезд» или «нужен юрист».</p>
        <button class="text-btn">Сбросить поиск ${icon('arrow')}</button></div>`:
        '<div class="nothing"><h3>В каталоге пока нет мер</h3></div>';
      if(all.length)list.querySelector('button').onclick=clear;
      reset.hidden=true;
    }
    wallet.setItems(matches.length?matches:all);
  }
  function clear(){
    search.value=active='';
    expanded=false;
    renderList();
    search.focus({preventScroll:true});
    if(search.getBoundingClientRect().top<0)scrollToTopics();
  }
  function openItem(item){
    wallet.select(item);
    openCardModal(item,true);
  }
  reset.onclick=clear;
  more.onclick=()=>{
    search.value=active='';
    expanded=!expanded;
    renderList();
    if(expanded)scrollToTopics();
  };
  list.onclick=e=>{
    const button=e.target.closest('.measure-line');
    if(button)openItem(matches.find(i=>i.measure.id===button.dataset.id));
  };
  choices.forEach(button=>button.onclick=()=>{
    active=button.dataset.category===active?'':button.dataset.category;
    expanded=false;
    search.value='';
    renderList();
    if(active && results.getBoundingClientRect().top>window.innerHeight-145)scrollToTopics();
  });
  search.oninput=()=>{
    if(!all.length)return;
    expanded=false;
    active='';
    renderList();
  };
  search.onkeydown=e=>{
    if(e.key==='Enter' && !e.isComposing){
      if(results.hidden)more.click();
      else if(matches.length)openItem(matches[0]);
    }
    if(e.key==='Escape')clear();
  };
  async function load(){
    count.textContent='Загружаем меры…';
    list.replaceChildren();
    try{
      const response=await fetch('/api/catalog');
      if(!response.ok)throw Error();
      const data=await response.json();
      if(!home.isConnected)return;
      all=data.items;
    } catch {
      count.textContent='Не удалось загрузить каталог.';
      list.innerHTML='<button class="btn">Повторить</button>';
      list.firstElementChild.onclick=load;
      return;
    }
    more.disabled=!all.length;
    for(const button of choices)button.disabled=!all.length;
    renderList();
  }
  load();
  revealHome(home);
}

// The ticket uses the same catalog as the search, with no profile or server-side state.
function mountWallet(wallet){
  const ticket=wallet.querySelector('.ticket');
  const prev=wallet.querySelector('.flipper button:first-child');
  const next=wallet.querySelector('.flipper button:last-child');
  let items=[],index=0,origin=null;
  function show(i,direction=0){
    index=(i+items.length)%items.length;
    const m=items[index].measure;
    const category=m.category==='Повседневные расходы'?'Учёба':m.category;
    const image=topics.findIndex(([title])=>title===category);
    const n=m.documents.length;
    const name=`${m.title}, ${index+1} из ${items.length}`;
    wallet.querySelector('#ticket-name').textContent=name;
    ticket.innerHTML=`<span class="visually-hidden">Открыть памятку</span><span class="ticket-top">
      <img src="/static/img/mark.svg?v=6" width="26" height="26" alt="">
      <span>${m.is_demo?'Пример':escapeHtml(category)}</span>
    </span>
    <strong>${escapeHtml(m.title)}</strong>
    ${image>=0?`<img class="ticket-art" src="/static/img/glass-${image}.webp" width="74" height="74" alt="">`:''}
    <span class="perforation"></span>
    <span class="ticket-foot">${n} ${pluralRu(n,'документ','документа','документов')}${icon('diagonal')}</span>`;
    wallet.querySelector('#ticket-index').textContent=`${index+1} / ${items.length}`;
    next.disabled=prev.disabled=items.length===1;
    if(direction && document.documentElement.dataset.motion!=='reduce'){
      ticket.getAnimations().forEach(a=>a.cancel());
      ticket.animate([
        {transform:`translate(${direction*30}%, 9%) rotate(${direction*13}deg)`,opacity:0},
        {transform:'translate(-2%, -1.5%) rotate(-2deg)',opacity:1,offset:.7},
        {transform:'none',opacity:1}
      ],{duration:480,easing:'cubic-bezier(.2,.8,.2,1)'});
    }
  }
  function open(){ if(items.length)openPocket(items[index].measure); }
  wallet.querySelector('#open-pass').onclick=open;
  ticket.onclick=open;
  prev.onclick=()=>show(index-1,-1);
  next.onclick=()=>show(index+1,1);
  wallet.onkeydown=e=>{
    if(e.key==='ArrowRight')next.click();
    if(e.key==='ArrowLeft')prev.click();
  };
  // Capture a horizontal swipe without interfering with vertical page scrolling.
  ticket.ontouchstart=e=>{origin=e.touches.length===1?e.touches[0]:null};
  ticket.ontouchcancel=()=>{origin=null};
  ticket.ontouchend=e=>{
    if(!origin)return;
    const touch=e.changedTouches[0], dx=touch.clientX-origin.clientX, dy=touch.clientY-origin.clientY;
    if(Math.abs(dx)>36 && Math.abs(dx)>Math.abs(dy)){
      if(e.cancelable)e.preventDefault();
      (dx<0?next:prev).click();
    }else if(e.cancelable && Math.hypot(dx,dy)<8){
      e.preventDefault();
      ticket.focus({preventScroll:true});
      open();
    }
    origin=null;
  };
  return {
    setItems(newItems){
      items=newItems;
      wallet.hidden=!items.length;
      if(items.length)show(0);
    },
    select(item){
      const i=items.indexOf(item);
      if(i>=0)show(i);
    }
  };
}

function revealHome(home){
  // Let offscreen sections enter once. Keep all content visible without animation support.
  const sections=[...home.querySelectorAll('.category-strip,.guide')];
  if(!('IntersectionObserver' in window))return;
  const observer=new IntersectionObserver(entries=>{
    for(const {target,isIntersecting} of entries){
      if(!isIntersecting)continue;
      target.classList.add('present');
      observer.unobserve(target);
    }
  },{threshold:.08});
  for(const section of sections)observer.observe(section);
  const changes=new MutationObserver(()=>{
    if(home.isConnected)return;
    observer.disconnect();
    changes.disconnect();
  });
  changes.observe(byId('nav-root'),{childList:true});
}
