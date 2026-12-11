// Карточка и те же варианты ответов, которые видит выпускник.
const ruleChoices = [
  ["statuses","status","Статус"],
  ["study_status","study_status","Учёба"],
  ["employment_status","employment_status","Работа"],
  ["housing_status","housing_status","Жильё"]
];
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
