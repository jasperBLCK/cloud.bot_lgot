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
          <h2 id="measures-heading">Меры поддержки</h2>
          <label class="measure-search">${icon('search')}<input type="search" id="measure-search" aria-label="Поиск по мерам поддержки" placeholder="Найти выплату или льготу"></label>
        </div>
        <div class="category-strip" role="group" aria-label="Темы"></div>
        <div class="directory-info">
          <span role="status" id="measure-count">Загружаем меры…</span>
          <span data-demo ${demoMode?'':'hidden'}>Учебные примеры. Условия ждут проверки экспертом фонда.</span>
        </div>
        <div class="directory-grid">
          <div class="list-pane">
            <div class="measure-list"></div>
            <button class="btn reveal-list" hidden></button>
          </div>
          <aside class="preview" aria-label="Кратко о выбранной мере" hidden></aside>
        </div>
      </div>
    </section>
    <section class="guide page-width">
      <div class="guide-call">
        <h2>С чего начать?</h2>
        <p>Расскажите о своей ситуации. Мы сопоставим ответы с условиями мер и составим план обращений.</p>
        <button class="btn btn-lg" id="guide-start">${label} ${icon('arrow')}</button>
        <div>${icon('shield')} Без регистрации и сканов документов</div>
      </div>
      <div class="guide-tips">
        <h2>Частые вопросы</h2>
        <details open><summary>Что будет в моём плане?${icon('plus')}</summary><p>Куда обратиться в первую очередь, какие документы взять и что сказать на приёме. Можно отмечать готовые документы и добавить напоминание в календарь.</p></details>
        <details><summary>Если я не знаю свой статус?${icon('plus')}</summary><p>Выберите «Не знаю» или пропустите вопрос. Мы отдельно покажем, какие условия нужно уточнить.</p><button class="text-btn" data-dialog="glossary">Посмотреть словарь ${icon('arrow')}</button></details>
        <details><summary>Если я живу в другом регионе?${icon('plus')}</summary><p>Укажите, где вы сейчас живёте. В каталоге есть федеральные меры и местные для Смоленской области. Подбор подскажет, когда важна регистрация.</p></details>
        <details><summary>Мне точно назначат выплату?${icon('plus')}</summary><p>Решение принимает ведомство. Здесь можно заранее проверить условия, уточнить сроки и найти официальный источник.</p></details>
        <details><summary>Где хранятся ответы?${icon('plus')}</summary><p>В этой вкладке браузера. Сервер сопоставляет ответы с правилами без сохранения анкеты. Чтобы очистить вкладку, нажмите «Стереть ответы».</p><button class="text-btn" data-dialog="how">Подробнее о данных ${icon("arrow")}</button></details>
      </div>
    </section>
  </div>`;
  const home=root.querySelector('.home');
  const find=s=>home.querySelector(s);
  mountOrbit(find('.stage'));
  find('.scroll-hint').onclick=()=>{
    find('#measures').scrollIntoView({behavior:document.documentElement.dataset.motion==='reduce'?'instant':'smooth'});
    find('#measure-search').focus({preventScroll:true});
  };
  find('#guide-start').onclick=()=>find('[data-action=start]').click();
  const search=find('#measure-search'),filters=find('.category-strip'),count=find('#measure-count');
  const list=find('.measure-list'),preview=find('.preview'),more=find('.reveal-list');
  let all=[],active='',selected=null,expanded=false;
  const narrow=matchMedia('(max-width: 860px)');
  function select(item) {
    selected=item;
    list.querySelectorAll('.measure-line').forEach(line=>line.setAttribute('aria-pressed',String(line.dataset.id===item?.measure.id)));
    preview.hidden=!item;
    if(!item)return;
    const m=item.measure;
    const imageIndex=Math.max(0,topics.findIndex(([title])=>title===m.category));
    preview.innerHTML=`<div class="preview-head">
      <span>${escapeHtml(m.category)}</span>
      <img width="140" height="140" alt="" loading="lazy" src="/static/img/glass-${imageIndex}.webp"></div>
      <h3>${escapeHtml(m.title)}</h3>
      <p>${escapeHtml(m.short_description)}</p>
      <div class="preview-first"><h4>Первый шаг</h4>
        <p>${escapeHtml(m.how_to_apply[0] || m.where_to_apply)}</p>
      </div>
      <button class="btn btn-primary">Условия и документы ${icon('diagonal')}</button>`;
    preview.querySelector('button').onclick=()=>openCardModal(item,true);
  }
  function renderList(keep=false) {
    const matches=filterMeasures(all,active,search.value);
    const shown=expanded?matches:matches.slice(0,5);
    count.textContent=`${matches.length} ${pluralRu(matches.length,'мера','меры','мер')} поддержки`;
    list.innerHTML=shown.map(({measure:m})=>`
      <button class="measure-line" data-id="${escapeHtml(m.id)}">
        <span><small>${escapeHtml(m.category)} · ${m.scope==='federal'?'Вся Россия':escapeHtml(m.regions.join(', '))}</small>
        <strong>${escapeHtml(m.title)}</strong></span>
        <i>${icon('arrow')}</i>
      </button>`).join('');
    more.hidden=matches.length<=5;
    more.innerHTML=expanded?`Свернуть ${icon('downArrow')}`:`Показать ещё ${matches.length-5} ${icon('downArrow')}`;
    more.setAttribute('aria-expanded',String(expanded));
    if(!shown.length) {
      list.innerHTML=`<div class="nothing"><h3>Такой меры пока нет</h3>
       <p>Попробуйте выбрать другую тему или сократить запрос.</p>
       <button class="text-btn">Сбросить фильтры ${icon('arrow')}</button></div>`;
      list.querySelector('button').onclick=()=>{
        search.value='';
        filters.firstElementChild.click();
        search.focus();
      };
    }
    select(keep && shown.includes(selected)?selected:shown[0]);
  }
  more.onclick=()=>{
    expanded=!expanded;
    renderList(true);
    if(!expanded)find('.directory').scrollIntoView({block:'start'});
  };
  list.onclick=e=>{
    const button=e.target.closest('.measure-line');
    if(!button)return;
    const item=all.find(i=>i.measure.id===button.dataset.id);
    if(narrow.matches || item===selected) openCardModal(item,true);
    else select(item);
  };
  filters.onclick=e=>{
    const tab=e.target.closest('button');
    if(!tab)return;
    active=tab.dataset.category;
    expanded=false;
    for(const child of filters.children)child.setAttribute('aria-pressed',String(child===tab));
    renderList();
  };
  search.oninput=()=>{ expanded=false;renderList() };
  search.onkeydown=e=>{
    if(e.key==='Enter' && selected)openCardModal(selected,true);
  };
  async function load(){
    count.textContent='Загружаем меры…';
    list.replaceChildren();
    try{
      const response=await fetch('/api/catalog');
      if(!response.ok)throw Error();
      all=(await response.json()).items;
      if(!home.isConnected)return;
      const categories=new Set([...topics.map(([name])=>name),...all.map(i=>i.measure.category)]);
      filters.innerHTML=['',...categories].map(name=>`<button data-category="${escapeHtml(name)}" aria-pressed="${!name}">${escapeHtml(name||'Все')}</button>`).join('');
      renderList();
    }catch{
      count.textContent='Не удалось загрузить каталог.';
      list.innerHTML='<button class="btn">Повторить</button>';
      list.firstElementChild.onclick=load;
    }
  }
  load();
}
