// Репетиция работает целиком в браузере. В календарь не включаем тему и ответы.
function localDate(date) {
  return [date.getFullYear(),date.getMonth()+1,date.getDate()].map(n=>String(n).padStart(2,"0")).join("-");
}
function calendarReminder(date) {
  const stamp = new Date().toISOString().replace(/[-:]|\.\d+/g, "");
  const start = date.replaceAll("-","");
  const lines = [
    "BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//Sfera//Visit//RU",
    "BEGIN:VEVENT","UID:"+crypto.getRandomValues(new Uint32Array(4)).join("-")+"@sfera.local",
    "DTSTAMP:"+stamp,"DTSTART;VALUE=DATE:"+start,"SUMMARY:Подготовиться к визиту",
    "BEGIN:VALARM","TRIGGER:PT9H","ACTION:DISPLAY","DESCRIPTION:Проверить план визита",
    "END:VALARM","END:VEVENT","END:VCALENDAR",""
  ];
  const url = URL.createObjectURL(new Blob([lines.join("\r\n")], {type:"text/calendar;charset=utf-8"}));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'visit.ics';
  link.click();
  setTimeout(()=>URL.revokeObjectURL(url),2000);
}
// Единый список нужен и в карточке визита, и при подготовке ко всему маршруту.
function markDocument(doc, checked) {
  planState.docs[doc]=checked;
  savePlanState();
  const steps=lastEval.action_plan.steps;
  const docs=[...new Set(steps.flatMap(s=>s.documents))];
  document.querySelectorAll('input[data-doc]').forEach(box=>{
    if(box.dataset.doc===doc) box.checked=checked;
  });
  document.querySelectorAll('[data-doc-count]').forEach(el=>{
    const list=el.dataset.docCount==="all"?docs:steps[el.dataset.docCount]?.documents;
    if(list) el.textContent=`${countedDocs(list)} из ${list.length}`;
  });
  const pack=byId('pack-list');
  if(pack) {
    pack.classList.toggle('packed',countedDocs(docs)===docs.length);
    byId('pack-progress').value=countedDocs(docs);
  }
}

function openPackingList() {
  const steps=lastEval.action_plan.steps;
  const docs=[...new Set(steps.flatMap(step=>step.documents))];
  const count=countedDocs(docs);
  byId('modal-visit').querySelector('.modal-header h3').textContent="Все документы";
  byId('visit-body').innerHTML=`
    <div id="pack-list" class="${count===docs.length?'packed':''}">
      <div class="pack-heading"><strong>Собрано <span data-doc-count="all" aria-live="polite">${count} из ${docs.length}</span></strong>
      <button class="text-btn" aria-pressed="false" id="pack-filter">Только недостающие</button></div>
      <progress id="pack-progress" value="${count}" max="${docs.length}" aria-label="Собрано документов"></progress>
      <p class="muted-text">Каждый документ здесь один раз. Под названием указано, куда его взять. Уточните список перед визитом.</p>
      ${renderDocList(docs,steps)}
      <p class="pack-finished" role="status">Всё собрано. Можно готовиться к визиту.</p>
    </div>`;
  byId('pack-filter').onclick=e=>{
    const missing=byId('pack-list').classList.toggle('missing-only');
    e.currentTarget.setAttribute('aria-pressed',String(missing));
    e.currentTarget.textContent=missing?'Показать все':'Только недостающие';
  };
  showDialog('visit');
}

byId('visit-body').addEventListener('change',e=>{
  if(e.target.matches('[data-doc]')) markDocument(e.target.dataset.doc,e.target.checked);
});

function prepareVisit(step) {
  byId('modal-visit').querySelector('.modal-header h3').textContent="Подготовка к визиту";
  const tomorrow = new Date();
  tomorrow.setDate(tomorrow.getDate()+1);
  const items = step.items;
  byId("visit-body").innerHTML = `
    <div class="visit-place">${icon("pin")}${escapeHtml(step.where)}</div>
    ${items.length>1?`<label for="visit-topic">О чём спросить</label>
    <select id="visit-topic">${items.map((it,i)=>`<option value="${i}">${escapeHtml(it.title)}</option>`).join('')}</select>`:''}
    <div class="practice">
      <h4>Репетиция разговора</h4>
      <div class="visit-scenarios" id="variants" role="group" aria-label="Ситуации на приёме">
        <button class="btn btn-sm" data-variant="0">Как начать</button>
        <button class="btn btn-sm" data-variant="1">Не хватает документов</button>
        <button class="btn btn-sm" data-variant="2">Если отказали</button>
      </div>
      <div class="visit-bubble">
        <p class="phrase" id="phrase" aria-live="polite"></p>
        <button class="text-btn" id="copy-phrase" aria-live="polite">Скопировать фразу</button>
      </div>
    </div>
    <form class="detail-block" id="reminder">
      <h4>${icon('calendar')} Напомнить о визите</h4>
      <p class="muted-text">Напоминание без темы и ответов. Записаться на приём нужно отдельно.</p>
      <div class="reminder-row">
        <input type="date" id="visit-date" aria-label="День напоминания" min="${localDate(new Date())}" value="${localDate(tomorrow)}" required>
        <button class="btn btn-primary">Скачать для календаря</button>
      </div>
      <div class="share-status" id="visit-status" role="status"></div>
    </form>`;
  const topic = byId("visit-topic");
  const phrase = byId('phrase');
  function choose(index) {
    const title = items[Number(topic?.value||0)].title;
    phrase.textContent = [
      `Здравствуйте! Хочу уточнить условия по теме «${title}». Подскажите, куда обратиться и что взять с собой?`,
      "Каких документов не хватает? Подскажите, где их получить и до какого числа нужно принести.",
      "Помогите разобраться в причине отказа. Как получить письменное решение и где уточнить порядок обжалования?"
    ][index];
    if(document.documentElement.dataset.motion!=="reduce") {
      phrase.animate([{opacity:.55,transform:"translateY(4px)"},{opacity:1,transform:"translateY(0)"}],
        {duration:300,easing:"cubic-bezier(.16,1,.3,1)"});
    }
    byId('copy-phrase').textContent='Скопировать фразу';
    byId('variants').querySelectorAll('button').forEach((b,i)=>{
      b.classList.toggle('btn-primary',i===index);
      b.setAttribute('aria-pressed',String(i===index));
    });
  }
  choose(0);
  if(topic) topic.onchange=()=>choose(0);
  byId('variants').onclick=e=>{if(e.target.dataset.variant)choose(Number(e.target.dataset.variant));};
  byId('copy-phrase').onclick=async e=>{
    const button=e.currentTarget;
    try {
      await navigator.clipboard.writeText(phrase.textContent);
      button.textContent='Фраза скопирована';
    } catch {
      const selection = window.getSelection();
      selection.selectAllChildren(phrase);
      button.textContent='Фраза выделена. Выберите «Копировать»';
    }
  };
  byId('reminder').onsubmit=e=>{
    e.preventDefault();
    calendarReminder(byId('visit-date').value);
    byId('visit-status').textContent='Откройте visit.ics в календаре и сохраните событие. Проверьте время уведомления.';
  };
  showDialog('visit');
}
navRoot().addEventListener('click',e=>{
  const button = e.target.closest('[data-visit]');
  if(e.target.closest('[data-pack]')) openPackingList();
  if(button) prepareVisit(lastEval.action_plan.steps[Number(button.dataset.visit)]);
});

byId('matches-list').onclick=e=>{
  const button=e.target.closest('[data-result]');
  if(button) openCardModal(allItems(lastEval).find(it=>it.measure.id===button.dataset.result));
};

// Сравниваем два расчёта одной редакции правил, не изменяя исходный план.
const alternatives = [
  ["После учёбы ищу первую работу", {study_status:"not_studying",employment_status:"seeking_first_job"}],
  ["Поступаю очно на бюджет", {study_status:"full_time_budget"}],
  ["Появится пригодное жильё", {housing_status:"has_housing"}],
  ["Устраиваюсь официально", {employment_status:"employed"}],
];
function compareSituations() {
  const cases=alternatives.filter(([,changes])=>Object.keys(changes).some(k=>survey[k]!==changes[k]));
  if(typeof survey.age==='number' && survey.age<23) cases.push(['Мне исполнится 23 года',{age:23}]);
  const root=byId('compare-body');
  root.innerHTML=`<label for="scenario">Ситуация</label>
    <select id="scenario">${cases.map(([text],i)=>`<option value="${i}">${text}</option>`).join('')}</select>
    <div id="scenario-current" class="muted-text" hidden></div>
    <section aria-live="polite" id="changes"></section>`;
  const select=byId('scenario'), changes=byId('changes');
  let version=0;
  async function compare(){
    const seq=++version;
    const label=byId('scenario-current');
    label.textContent=cases[select.value][0];
    label.hidden=false;
    label.hidden=label.offsetWidth<=select.clientWidth-48;
    changes.textContent='Сравниваем условия…';
    try {
      const alternative={...survey,...cases[select.value][1]};
      const response=await fetch('/api/simulate',{
        method:'POST',headers:{'Content-Type':'application/json'},signal:AbortSignal.timeout(10000),
        body:JSON.stringify({before:surveyPayload(survey),after:surveyPayload(alternative)})
      });
      if(!response.ok)throw Error();
      const result=await response.json();
      if(seq!==version) return;
      const groups=[
        ['Появятся в подборе', result.changes.filter(c=>c.before.level==='excluded')],
        ['Изменится совпадение', result.changes.filter(c=>c.before.level!=='excluded' && c.after.level!=='excluded' && c.before.level!==c.after.level)],
        ['Выйдут из подбора', result.changes.filter(c=>c.after.level==='excluded')],
        ['Изменятся условия для уточнения', result.changes.filter(c=>c.before.level===c.after.level)]
      ];
      const totals=(title,summary)=>{
        const count=summary.matched+summary.clarify;
        return `<div>${title} <b>${count} ${pluralRu(count,"мера","меры","мер")}</b>
          <small>Нужно уточнить · ${summary.clarify}</small></div>`;
      };
      changes.innerHTML = result.contradictions.map(c=>`<p class="alert alert-warn">${escapeHtml(c)}</p>`).join('')
        +`<div class="compare-numbers">${totals("Сейчас",result.before)}${icon('arrow')}${totals("После изменения",result.after)}</div>`;
      for (const [heading,items] of groups) {
        if(!items.length) continue;
        changes.innerHTML+=`<h4>${heading} · ${items.length}</h4>`+items.map(({after})=>{
          const reason=after.reason || after.clarify?.[0] || after.where;
          const state=after.level==='excluded'?'':after.level==='matched'?'Совпало по ответам. ':'Нужно уточнить. ';
          return `<div class="change"><strong>${escapeHtml(after.title)}</strong>
            <p>${state}${escapeHtml(reason)}</p></div>`;
        }).join('');
      }
      if(!groups.some(([,items])=>items.length)) changes.innerHTML+='<p>Список мер и совпадения по анкете останутся прежними.</p>';
      changes.innerHTML+='<p class="muted-text">Это сравнение условий, а не прогноз назначения или прекращения выплат. Проверьте правила, когда ситуация изменится.</p>';
    } catch {
      if(seq===version) {
        changes.innerHTML='<p>Не удалось сравнить условия. Ваши ответы сохранены.</p><button class="btn">Повторить сравнение</button>';
        changes.querySelector('button').onclick=compare;
      }
    }
  }
  select.onchange=compare;
  showDialog('compare');
  compare();
}
navRoot().addEventListener('click',e=>{
  if(e.target.closest('[data-compare]')) compareSituations();
});
