// Общие элементы навигатора. Все пиктограммы и иллюстрации локальные.
const paths = {
  diagonal: '<path d="M5 19 19 5M6 5h13v13"/>',
  adjust: '<path d="M3 7h4m4 0h10M3 17h10m4 0h4"/><circle cx="9" cy="7" r="2.5"/><circle cx="15" cy="17" r="2.5"/>',
  book: '<path d="M12 6Q8 3 2 4v15q6-1 10 2 4-3 10-2V4q-6-1-10 2v15"/>',
  pause: '<path stroke-width="3" d="M8 5v14m8-14v14"/>',
  play: '<path d="M6 4v16l13-8Z" fill="currentColor"/>',
  search: '<circle cx="10.5" cy="10.5" r="7.5"/><path d="M16 16l5.5 5.5"/>',
  downArrow: '<path d="M12 3v18m-7-7 7 7 7-7"/>',
  plus: '<path d="M12 4v16M4 12h16"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3.3"/>',
  arrow: '<path d="M3 12h17m-7-7 7 7-7 7"/>',
  next: '<path d="m9 6 6 6-6 6"/>',
  down: '<path d="m6 9 6 6 6-6"/>',
  menu: '<path d="M3 6h18M3 12h18M3 18h18"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  shield: '<path d="m12 2 8 3v6q0 7-8 11-8-4-8-11V5Z"/><path d="m9 12 2 2 4-5"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M3 10h18M7 3v4m10-4v4M8 15h4"/>',
  chat: '<path d="M4 20v-6a9 8 0 1 1 5 5Z"/><path d="M9 10h6m-6 4h3"/>',
  check: '<path d="m4 12 5 5L20 6"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-9v.4"/>',
  pin: '<path d="M20 10q0 5-8 12Q4 15 4 10a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="3"/>',
};
const icon = (name) => '<svg class="icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round">'+paths[name]+'</svg>';
const byId = id => document.getElementById(id);
const topics = [
  ["Учёба", "Стипендии и проезд"],
  ["Жильё", "Квартира и выплаты"],
  ["Работа", "Поиск первой работы"],
  ["Правовая помощь", "Консультация юриста"],
];
let demoMode = false;
let hasExamples = false;
document.querySelectorAll("[data-icon]").forEach(el => {el.innerHTML = icon(el.dataset.icon)});
function menuState(id, open) {
  const button = byId(id);
  const target = byId(button.getAttribute('aria-controls'));
  button.setAttribute('aria-expanded', String(open));
  if (id === 'staff-button') target.hidden = !open;
  else target.classList.toggle('show', open);
}
function closeMenus() {
  menuState('staff-button', false);
  menuState('show-nav', false);
}
document.querySelectorAll('[data-pref] button').forEach(button => {
  button.onclick = () => displayPrefs.set(button.parentElement.dataset.pref,button.value);
});
byId("motion-check").onchange = e=>displayPrefs.set("reduce",e.target.checked);
displayPrefs.apply();

const showDialog = id => byId('modal-' + id).classList.add('open');
const closeDialogs = () => document.querySelectorAll('.modal-backdrop.open').forEach(el=>el.classList.remove('open'));
const activeDialog = () => document.querySelector('.modal-backdrop.open:not([inert])');
const stack = [];
document.querySelectorAll('.modal-backdrop').forEach(el => {
  const modal = el.querySelector('.modal');
  modal.tabIndex = -1;
  modal.role = 'dialog';
  modal.setAttribute('aria-modal','true');
  modal.setAttribute('aria-labelledby',el.querySelector('.modal-header').id = el.id+'-heading');
  new MutationObserver(() => {
    let restore = null;
    const index = stack.findIndex(entry => entry.el === el);
    if(el.classList.contains('open') && index === -1) {
      const trigger = document.activeElement;
      stack.push({el, trigger: trigger.closest('#staff-menu') ? byId('staff-button') :
        trigger.closest('#nav-tabs') && byId('show-nav').offsetWidth ? byId('show-nav') : trigger});
      el.style.zIndex=String(40+stack.length);
      modal.scrollTop = 0;
    } else if(!el.classList.contains('open') && index !== -1) {
      const [{trigger}] = stack.splice(index,1);
      const parent = stack.at(-1)?.el;
      if(parent) parent.inert = false;
      if(!parent || parent.contains(trigger)) restore = trigger;
    }
    const current = stack.at(-1)?.el;
    document.querySelectorAll('body>header,body>main,body>footer,.skip-link').forEach(node => node.inert = !!current);
    for(const entry of stack) entry.el.inert = entry.el !== current;
    el.inert = !!current && current!==el;
    if (restore?.isConnected) restore.focus({preventScroll:true});
    if(current === el) (el.id==="modal-catalog"?byId('catalog-search'):modal).focus({preventScroll:true});
    if(!current && document.activeElement===document.body) byId("main").focus({preventScroll:true});
  }).observe(el, { attributes:true, attributeFilter:['class'] });
});
byId('main').tabIndex=-1;
document.addEventListener('keydown', e => {
  const modal = activeDialog();
  if (e.key === 'Escape') {
    if(modal) modal.classList.remove('open');
    else closeMenus();
  } else if(e.key==='Tab' && modal) {
    const focusable = [...modal.querySelectorAll('button:not(:disabled),input:not(:disabled),select,textarea,summary,a[href]')].filter(n => n.getClientRects().length);
    if(e.shiftKey && (document.activeElement === focusable[0] || document.activeElement === modal.firstElementChild)) {
      e.preventDefault(); focusable.at(-1)?.focus();
    } else if(!e.shiftKey && document.activeElement===focusable.at(-1)) {
      e.preventDefault(); focusable[0]?.focus();
    }
  }
});
document.addEventListener('click', e => {
  const btn = e.target.closest('button');
  const menu = btn?.matches('#staff-button,#show-nav') ? btn : null;
  const open = menu?.getAttribute('aria-expanded') === 'true';
  closeMenus();
  if(menu) return menuState(menu.id,!open);
  if(!btn) return;
  if(btn.dataset.dialog) showDialog(btn.dataset.dialog);
  if(btn.dataset.catalog !== undefined) openCatalog(btn.dataset.catalog);
  if(btn.hasAttribute('data-home')) {
    selectTab("chat");
    editing = false;
    goTo('intro');
  }
});
let catalog = [], topic = '';

// Сопоставляем бытовые слова с данными полученных карточек.
// Поиск не определяет право на поддержку и не отправляет текст запроса на сервер.
function matchesSituation(word, m, title) {
  switch (m.category) {
    case "Жильё":
      if (/^(жить|негде|жиль|жилищ|квартир)/.test(word)) return true;
      if (/^(снима|аренд)/.test(word)) return m.rules?.housing_status?.includes("renting") === true;
      if (/^ипотек/.test(word)) return /ипотек/i.test(m.short_description);
      break;
    case "Работа":
      if (/^(работ|безработ|трудоустр|ваканс|занятост)/.test(word)) return true;
      break;
    case "Правовая помощь":
      if (/^(юрист|юридич|адвокат|жалоб|отказ|консультаци)/.test(word)) return true;
      break;
    case "Учёба":
    case "Повседневные расходы":
      if (/^(учусь|студент)/.test(word)) return !!m.rules?.study_status?.length;
      if (/^(учеб[аыеу]|колледж|техникум|вуз)/.test(word))
        return m.category==="Учёба" || !!m.rules?.study_status?.length;
  }
  if (/^(деньг|денег|выплат)/.test(word)) return /стипенди|пособи|выплат/.test(title) || /выплата на/i.test(m.short_description);
  if (/^(автобус|транспорт|трамва|проездн|билет|поездк)/.test(word)) return title.includes("проезд");
  if (/^(книг|тетрад|учебник|канцтовар)/.test(word)) return title.includes("учебник");
  if (/^академ/.test(word)) return title.includes("отпуск");
  if (/^(стипух|стипенди)/.test(word)) return title.includes("стипенди");
  if (/^бесплатн/.test(word)) return title.includes("бесплатн");
  return false;
}

function filterMeasures(items, category, query) {
  const clean = text => text.toLowerCase().replaceAll("ё","е").replace(/[^\p{L}\p{N}]+/gu," ").trim();
  const filler=/^(в|на|для|с|у|по|о|и|из|за|без|я|мне|меня|нет|своей|своего|где|как|нужен|нужна|нужно|нужны|ищу|найти|получить|хочу|не|могу)$/;
  const tokens=clean(query).replace("помощь с ","").split(" ").filter(word=>word && !filler.test(word));
  const candidates=items.filter(({measure:m})=>{
    // В разделе учёбы также доступен проезд для учащихся.
    const studyTravel=m.category==="Повседневные расходы" && m.rules?.study_status?.length;
    return !category || m.category===category || (category==="Учёба" && studyTravel);
  });
  if(!tokens.length) return candidates;
  const results=[];
  for (const item of candidates) {
    const m=item.measure;
    const title=clean(m.title);
    const fields=clean([m.short_description,m.category,m.where_to_apply,...m.regions,m.scope==="federal"?"вся Россия":""].join(" "));
    let score=0;
    // Учитываем все значимые слова. При равном счёте сохраняем порядок каталога.
    const matches=tokens.every(word=>{
      if(title.includes(word)) score+=4;
      else if(matchesSituation(word,m,title)) score+=2;
      else if(fields.includes(word)) score+=1;
      else return false;
      return true;
    });
    if(matches) results.push({item,score});
  }
  return results.sort((a,b)=>b.score-a.score).map(row=>row.item);
}
function renderCatalog() {
  const list=filterMeasures(catalog,topic,byId('catalog-search').value);
  byId('catalog-items').innerHTML = list.map(({measure:m}) =>
    `<button class="catalog-row" data-id="${escapeHtml(m.id)}"><span><small>${escapeHtml(m.category)} · ${m.scope==='federal'?'Вся Россия':escapeHtml(m.regions.join(', '))}${m.is_demo?' · Демо':''}</small><strong>${escapeHtml(m.title)}</strong></span>${icon('next')}</button>`
  ).join('') || '<p role="status">Таких мер в каталоге пока нет. Измените запрос или выберите другую тему.</p>';
}
function chooseTopic(value) {
  topic = value;
  byId('catalog-tabs').querySelectorAll('button').forEach(b => {
    b.classList.toggle('btn-primary', b.dataset.filter === topic);
    b.setAttribute('aria-pressed', String(b.dataset.filter===topic));
  });
  renderCatalog();
}
async function openCatalog(initial) {
  byId('catalog-search').value = '';
  byId('catalog-items').textContent = 'Загружаем меры…';
  byId('catalog-tabs').replaceChildren();
  showDialog('catalog');
  try {
    const res = await fetch('/api/catalog');
    if(!res.ok) throw Error();
    catalog = (await res.json()).items;
    const categories = new Set([...topics.map(([title])=>title), ...catalog.map(i=>i.measure.category)]);
    byId('catalog-tabs').innerHTML = ['',...categories].map(title =>
      `<button class="btn btn-sm" data-filter="${escapeHtml(title)}">${escapeHtml(title||'Все')}</button>`).join('');
    chooseTopic(initial);
  } catch {
    byId('catalog-items').innerHTML = '<p>Не удалось открыть каталог.</p><button class="btn" data-catalog>Повторить</button>';
  }
}
byId('catalog-tabs').onclick = e => { if(e.target.matches('button')) chooseTopic(e.target.dataset.filter); };
byId('catalog-search').oninput = renderCatalog;
byId('catalog-items').onclick = e => {
  const row = e.target.closest('[data-id]');
  if(row) openCardModal(catalog.find(i=>i.measure.id===row.dataset.id),true);
};
fetch('/api/config').then(r=>r.json()).then(config=>{
  demoMode = config.environment==='demo';
  hasExamples = demoMode || config.environment==='preview';
  if(hasExamples) {
    document.querySelectorAll('[data-demo]:not(#btn-reset-db)').forEach(n=>n.hidden=false);
  }
  if(demoMode) {
    byId('test-panel').hidden=false;
    byId('demo-hint').textContent = config.editor_demo_hint || '';
    byId('editor-pin-input').value = config.editor_demo_hint?.split(' ').at(-1) || '';
  }
}).catch(()=>{});
