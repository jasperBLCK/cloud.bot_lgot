// Карточка и те же варианты ответов, которые видит выпускник.
const ruleChoices = [
  ["statuses","status","Статус"],
  ["study_status","study_status","Учёба"],
  ["employment_status","employment_status","Работа"],
  ["housing_status","housing_status","Жильё"]
];
const additionalRules = {
  graduating: "Выпуск в этом учебном году",
  continuing_budget: "Продолжение очной учёбы на бюджете",
  housing_list: "Включение в список на жильё",
  income_confirmed: "Подтверждённый доход не ниже МРОТ за 12 месяцев",
  previously_unemployed: "Прежде признавался безработным",
};
const contentLists = [
  ["documents","Что взять с собой"],
  ["how_to_apply","Как обратиться"],
  ["clarifying_questions","Что уточнить"],
  ["exceptions","Условия и исключения"]
];

function editorFields(item) {
  const rules = item?.rules || {};
  byId("extra-fields").innerHTML = `
    <h4>Как обратиться</h4>
    <div class="form-field"><label for="destination">Куда обращаться</label>
      <input id="destination" type="text" value="${escapeHtml(item?.where_to_apply)}" required>
    </div>
    <p class="muted-text">Каждый документ, шаг или вопрос запишите с новой строки.</p>
    ${contentLists.map(([key,title])=>`
      <div class="form-field"><label for="${key}">${title}</label>
        <textarea id="${key}" rows="3" ${key==='how_to_apply'?'required':''}>${escapeHtml((item?.[key]||[]).join("\n"))}</textarea>
      </div>`).join("")}
    <div class="form-field"><label for="deadlines">Сроки обращения</label>
      <textarea id="deadlines" rows="2">${escapeHtml(item?.deadlines)}</textarea>
    </div>
    <details class="rules-box" ${item?'':'open'}>
      <summary>Условия подбора</summary>
      <div class="form-grid">
        <div class="form-field"><label for="age-min">Возраст от</label><input id="age-min" type="number" min="0" max="120" value="${rules.age_min??''}"></div>
        <div class="form-field"><label for="age-max">Возраст до</label><input id="age-max" type="number" min="0" max="120" value="${rules.age_max??''}"></div>
      </div>
      <label><input type="checkbox" id="keep" ${rules.retained_after_age_max?'checked':''}> Право может сохраниться после границы возраста</label>
      <label><input type="checkbox" id="registration" ${item?.requires_registration_region?'checked':''}> Важен регион регистрации</label>
      <p class="muted-text">Внутри группы достаточно любого отмеченного условия. Пустая группа не ограничивает подбор.</p>
      ${ruleChoices.map(([name,key,title])=>`
        <fieldset><legend>${title}</legend>
        ${Object.entries(LABELS[key]).filter(([val])=>!SOFT_VALUES.includes(val)).map(([val,label])=>`
          <label><input type="checkbox" name="${name}" value="${val}" ${rules[name]?.includes(val)?'checked':''}>${label}</label>`).join('')}
        </fieldset>`).join('')}
      <fieldset><legend>Дополнительные условия</legend>
        <p class="muted-text">Выберите нужный ответ. Если он неизвестен, мера попадёт в список для уточнения.</p>
        <div class="check-fields">
        ${Object.entries(additionalRules).map(([field,title])=>`
          <label>${title}<select data-condition="${field}">
            <option value="">Не учитывать</option>
            <option value="yes" ${rules.checks?.[field]==="yes"?"selected":""}>Да</option>
            <option value="no" ${rules.checks?.[field]==="no"?"selected":""}>Нет</option>
          </select></label>`).join("")}
        </div>
      </fieldset>
      ${item ? '<button class="btn" type="button" id="rules-preview">Проверить правила на примерах</button><div id="rules-impact" role="status" hidden></div>' : ''}
      <div class="form-field"><label for="priority">Приоритет показа от 0 до 100</label>
        <input id="priority" type="number" min="0" max="100" value="${item?.priority??50}" required></div>
    </details>
    <h4>Источник и проверка</h4>
    <div class="form-field"><label for="instruction-url">Памятка ведомства (необязательно)</label>
      <input type="text" id="instruction-url" placeholder="https://" value="${escapeHtml(item?.instruction_url)}">
    </div>
    <div class="form-field"><label for="collected">Дата сбора сведений</label>
      <input type="date" id="collected" required value="${escapeHtml(item?.data_collected_at || localDate(new Date()))}">
    </div>`;
  if(item) {
    const previewButton=byId("rules-preview");
    const result=byId("rules-impact");
    previewButton.onclick=()=>previewRules(item,previewButton,result);
    previewButton.closest("details").oninput=()=>{result.hidden=true};
  }
  byId('ef-legal-refs').setCustomValidity("");
  byId('ef-next-review').setCustomValidity("");
  byId('editor-form').dataset.version=item?.version||'';
  byId('ef-verified').disabled=!demoMode;
  byId('ef-status').value=demoMode ? (item?.status || "draft") : "draft";
  byId('ef-status').querySelector('[value=published]').disabled=!demoMode;
  byId('approval-info').textContent=demoMode ?
    'Учебная база. Изменения здесь не подтверждают экспертную проверку.' :
    'После правки сохраните черновик. До подтверждения проверяющим карточка исчезнет из подбора.';
}
function readEditorFields() {
  const num = id=>byId(id).value===''?null:byId(id).valueAsNumber;
  const rules={
    age_min:num('age-min'), age_max:num('age-max'),
    retained_after_age_max:byId('keep').checked,
    checks:Object.fromEntries([...document.querySelectorAll('#extra-fields [data-condition]')]
      .filter(el=>el.value).map(el=>[el.dataset.condition,el.value])),
  };
  for (const [name] of ruleChoices) {
    const values=[...document.querySelectorAll(`#extra-fields [name="${name}"]:checked`)].map(el=>el.value);
    rules[name]=values.length ? values : null;
  }
  const fields={
    rules, target_groups: rules.statuses||[],
    requires_registration_region:byId('registration').checked,
    priority:num("priority"), data_collected_at:byId("collected").value,
    instruction_url:byId('instruction-url').value.trim()||null,
    deadlines:byId('deadlines').value.trim()||null,
    where_to_apply:byId("destination").value.trim()
  };
  for (const [key] of contentLists) {
    fields[key]=byId(key).value.split("\n").map(row=>row.trim()).filter(Boolean);
  }
  if (byId('editor-form').dataset.version) fields.expected_version=Number(byId('editor-form').dataset.version);
  return fields;
}
byId("editor-form").querySelectorAll(".form-field").forEach(field=>{
  const label=field.querySelector('label');
  const control=field.querySelector('input,textarea,select');
  if(label&&control) label.htmlFor=control.id;
});
byId('ef-scope').onchange=()=>{
  if(byId('ef-scope').value==='federal') byId('ef-regions').value='ALL';
  else if(byId('ef-regions').value==='ALL') byId('ef-regions').value='';
};
byId('logout').onclick=()=>location.reload();
byId('editor-pin-input').onkeydown=e=>{if(e.key==='Enter') byId('btn-editor-login').click()};

byId('editor-form').addEventListener('click', event => {
  const jump = event.target.closest('[data-jump]');
  if (!jump) return;
  const target = byId(jump.dataset.jump);
  const group = target.closest("details");
  if (group) group.open = true;
  target.focus({preventScroll:true});
  target.scrollIntoView({block:"center"});
});
byId('editor-form').addEventListener('input', () => {
  const min = byId("age-min").valueAsNumber;
  const max = byId("age-max");
  max.setCustomValidity(min > max.valueAsNumber ? "Укажите возраст не меньше нижней границы." : "");
  const refs = byId('ef-legal-refs');
  const malformed = refs.value.trim() && refs.value.split(",").some(ref => {
    const parts = ref.split("/");
    return parts.length < 2 || parts.length > 3 || parts.some(part=>!part.trim());
  });
  refs.setCustomValidity(malformed ? "Укажите закон и статью через косую черту, например 159-FZ/8." : "");
  const review = byId("ef-next-review");
  review.setCustomValidity(review.valueAsNumber < byId("ef-verified").valueAsNumber ?
    "Следующая проверка должна быть не раньше предыдущей." : "");
});
byId("editor-form").addEventListener("invalid", event => {
  const group = event.target.closest("details");
  if (group) group.open = true;
}, true);

async function previewRules(item,button,result){
  const rules=readEditorFields().rules;
  button.disabled=true;
  result.textContent='Сравниваем с сохранённой версией…';
  result.hidden=false;
  try {
    const response=await editorFetch('/api/editor/measures/'+encodeURIComponent(item.id)+'/preview',{
      method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({expected_version:item.version,changes:rules})
    });
    const data=await response.json();
    if(!response.ok){
      result.textContent=typeof data.detail==='string'?data.detail:'Проверьте значения условий.';
      return;
    }
    const label={matched:'Совпадает',needs_clarification:'Уточнить',excluded:'Исключена'};
    const rows=data.differences.map(change=>`<li>
      <span>${escapeHtml(change.scenario)}</span>
      <strong>${label[change.before.level]} → ${label[change.after.level]}</strong>
    </li>`);
    result.innerHTML=`<strong>Изменения в ${rows.length} из ${data.tested} примеров</strong>
      <p>Проверяем только правила на вымышленных анкетах. Карточка не изменилась.</p>
      ${rows.length?`<details><summary>Посмотреть различия</summary><ul>${rows.join("")}</ul></details>`:""}`;
  }catch{
    result.textContent='Не удалось сравнить правила. Повторите проверку.';
  }finally{button.disabled=false}
}

let reportNumber=0;
async function loadPilotQuality(){
  const output=byId('quality-summary');
  const current=++reportNumber;
  output.textContent='Проверяем версии и привязки к законам…';
  try {
    const response=await editorFetch('/api/editor/quality');
    const data=await response.json();
    if(current!==reportNumber)return;
    if(!response.ok)throw Error();
    output.innerHTML=`<p><strong>Допущено ${data.pilot_ready} из ${data.published} опубликованных</strong></p>
      <p>${escapeHtml(data.notice)}</p>
      ${data.ready_ids.length?`<p>Готовы к пилоту — ${data.ready_ids.map(id=>escapeHtml(editorItems.find(m=>m.id===id)?.title||id)).join(', ')}.</p>`:''}
      ${data.blocked.length?`<ul>${data.blocked.map(entry=>`<li>
        <span>${escapeHtml(entry.title)} <small>v${entry.version}</small></span>
        <p>${entry.reasons.map(escapeHtml).join(' ')}</p>
      </li>`).join("")}</ul>`:''}`;
  }catch{
    if(current===reportNumber)output.textContent='Не удалось получить отчёт. Проверьте подключение и доступ к кабинету.';
  }
}
document.querySelector('.pilot-quality').ontoggle=event=>{if(event.target.open)loadPilotQuality()};
byId('quality-refresh').onclick=loadPilotQuality;
