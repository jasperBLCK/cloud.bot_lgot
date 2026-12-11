const SESSION_KEY = "dn_navigator_survey_v1";
const PLAN_KEY = "dn_navigator_plan_v1";

// Вопросы по конкретным мерам появляются только в плане. Тексты для изменения
// ответа нужны и при открытии ссылки, когда сервер уже не спрашивает это поле.
const PLAN_CHECKS = {
  graduating: "Вы заканчиваете очную бюджетную программу в этом учебном году?",
  continuing_budget: "После выпуска вы сразу продолжаете учиться очно на бюджете по другой программе?",
  housing_list: "Вы включены в региональный список на получение жилья?",
  income_confirmed: "Можете подтвердить доход не ниже МРОТ за последние 12 месяцев? Сумму указывать не нужно.",
  previously_unemployed: "До нынешнего поиска работы вас уже признавали безработным в центре занятости?",
};
const CHECK_ANSWERS = {yes:"Да", no:"Нет", unknown:"Не знаю", skip:"Не хочу отвечать"};
const DEPENDENT_CHECKS = {
  graduating: ["continuing_budget"],
  housing_list: ["income_confirmed"],
  housing_status: ["housing_list", "income_confirmed"],
  study_status: ["graduating", "continuing_budget", "previously_unemployed"],
  employment_status: ["previously_unemployed"],
  status: Object.keys(PLAN_CHECKS),
  age: Object.keys(PLAN_CHECKS),
};

const DEFAULT_SURVEY = {
  ...Object.fromEntries(Object.keys(PLAN_CHECKS).map(key=>[key,null])),
  region: null,
  registration_region: null,
  age: null,
  status: null,
  study_status: null,
  employment_status: null,
  housing_status: null,
  birth_month: null,
};

let survey = loadSurvey();
let currentStep = 0;
let lastEval = null;
let editorPin = "";
let editorItems = [];
let editorFilter = "all";

const LABELS = {
  ...Object.fromEntries(Object.keys(PLAN_CHECKS).map(key=>[key,CHECK_ANSWERS])),
  status: {
    grad_orphan: "Выпускник организации для детей-сирот",
    orphan: "Ребёнок-сирота / лицо из числа детей-сирот",
    left_without_parental_care: "Оставшийся без попечения родителей",
    other: "Другой статус",
    unknown: "Не знаю точно",
    skip: "Не хочу отвечать",
  },
  study_status: {
    full_time_budget: "Учусь очно на бюджете (колледж / вуз)",
    part_time: "Учусь заочно или платно",
    not_studying: "Сейчас не учусь",
    unknown: "Не знаю",
    skip: "Не хочу отвечать",
  },
  employment_status: {
    seeking_first_job: "Ищу первую официальную работу",
    unemployed: "Ищу работу (уже работал официально)",
    employed: "Официально работаю / самозанятый",
    unknown: "Не знаю",
    skip: "Не хочу отвечать",
  },
  housing_status: {
    no_housing: "Нет своего пригодного жилья",
    renting: "Снимаю жильё",
    unsuitable_housing: "Закреплённое жильё непригодно",
    has_housing: "Есть своё пригодное жильё",
    unknown: "Не знаю",
    skip: "Не хочу отвечать",
  },
};

function loadSurvey() {
  try {
    const raw = sessionStorage.getItem(SESSION_KEY);
    return raw ? { ...DEFAULT_SURVEY, ...JSON.parse(raw) } : { ...DEFAULT_SURVEY };
  } catch {
    return { ...DEFAULT_SURVEY };
  }
}

function saveSurvey() {
  try { sessionStorage.setItem(SESSION_KEY, JSON.stringify(survey)); } catch { /* В приватном режиме работаем до перезагрузки. */ }
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

async function trackEvent(event, card_id = null) {
  try {
    await fetch("/api/analytics/event", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ event, card_id }),
    });
  } catch {
    // non-blocking
  }
}

// --- Tabs & Modals ---
function selectTab(name) {
  document.querySelectorAll(".nav-tab").forEach(b=>b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".tab-panel").forEach(panel=>panel.classList.toggle("active", panel.id === "tab-"+name));
  if (name === "analytics") loadAnalytics();
  if (name === "editor" && editorPin) loadEditorMeasures();
  window.scrollTo({top:0});
}

document.querySelectorAll(".nav-tab").forEach(btn => {
  btn.addEventListener("click", () => {
    const name=btn.dataset.tab;
    selectTab(name);
    if(name==="chat" && view==="intro") navRoot().querySelector('[data-action="start"]')?.click();
  });
});

document.querySelectorAll("[data-close]").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.getElementById(btn.dataset.close).classList.remove("open");
  });
});

document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
  backdrop.addEventListener("click", (e) => {
    if (e.target === backdrop) backdrop.classList.remove("open");
  });
});

// --- Опросник: один вопрос на экран ---
const MONTHS = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"];
const SOFT_VALUES = ["unknown", "skip"];

const STEPS = [
  {
    key: "region",
    short: "Где живёте",
    question: "В каком регионе вы сейчас живёте?",
    why: "От региона зависят местные меры поддержки. Федеральные действуют везде.",
    explain:
      "Это место, где вы живёте на самом деле: учитесь, работаете, снимаете жильё. Подробная региональная база пока есть только по Смоленской области. Для остальных регионов покажем меры, которые действуют по всей России, и скажем об этом прямо.",
    options: [
      ["Смоленская область", "Смоленская область"],
      ["Ярославская область", "Ярославская область"],
      ["Москва", "Москва"],
      ["Новосибирская область", "Новосибирская область"],
      ["Другой регион", "Другой регион"],
    ],
  },
  {
    key: "age",
    short: "Возраст",
    question: "Сколько вам полных лет?",
    why: "Часть мер действует только до определённого возраста — покажем, сколько времени осталось.",
    explain:
      "Полных лет — столько, сколько исполнилось в последний день рождения. Дату рождения мы не спрашиваем.",
    type: "age",
  },
  {
    key: "status",
    short: "Статус",
    question: "Что из этого про вас?",
    why: "Статус помогает сравнить вашу ситуацию с условиями поддержки. Если сомневаетесь, выберите «Не знаю».",
    explain:
      "Статус подтверждается документом: справкой органа опеки или решением суда. Если не уверены, что он у вас есть, — выберите «Не знаю». Тогда план начнётся с того, где это выяснить.",
    options: [
      ["grad_orphan", "Я выпускник детского дома или интерната", "жил(а) в организации для детей-сирот"],
      ["orphan", "Я сирота", "родителей или единственного родителя не стало, когда мне не было 18"],
      ["left_without_parental_care", "Я остался(ась) без попечения родителей", "родители лишены прав, ограничены в правах, пропали или не могли воспитывать"],
      ["other", "Ничего из этого"],
    ],
    softLabels: { unknown: "Не знаю точно" },
  },
  {
    key: "study_status",
    short: "Учёба",
    question: "Вы сейчас учитесь?",
    why: "От формы учёбы зависят стипендия, проезд и выплаты при выпуске.",
    explain:
      "Форма обучения указана в справке из учебного заведения. «На бюджете» — за учёбу не платите ни вы, ни кто-то за вас. Если учитесь заочно, по вечерам или платно — выберите второй вариант.",
    options: [
      ["full_time_budget", "Да, очно и бесплатно", "колледж, техникум или вуз, бюджетное место"],
      ["part_time", "Да, но заочно или платно"],
      ["not_studying", "Сейчас не учусь"],
    ],
  },
  {
    key: "employment_status",
    short: "Работа",
    question: "Как у вас сейчас с работой?",
    why: "Этот ответ важен для пособия тем, кто впервые ищет работу.",
    explain:
      "«Официально» — по трудовому договору или как самозанятый. Если у вас была только практика или подработка, уточните в центре занятости, как её учтут.",
    options: [
      ["seeking_first_job", "Ищу первую работу", "в том числе если была только временная работа во время учёбы"],
      ["unemployed", "Ищу работу, раньше уже работал(а) официально"],
      ["employed", "Работаю официально или самозанятый(ая)"],
    ],
  },
  {
    key: "housing_status",
    short: "Жильё",
    question: "Как у вас с жильём?",
    why: "По этому ответу подберём жилищные программы, условия которых стоит проверить.",
    explain:
      "«Своё жильё» — квартира или дом в собственности либо по договору социального найма. «Закреплённое» — жильё, которое сохранили за вами, пока вы были в детском доме. Общежитие и съёмная квартира своим жильём не считаются.",
    options: [
      ["no_housing", "Своего жилья нет", "живу в общежитии, у знакомых или родственников"],
      ["renting", "Снимаю жильё"],
      ["unsuitable_housing", "Жильё есть, но жить в нём нельзя", "аварийное, тесное или там живут лишённые прав родители"],
      ["has_housing", "Есть своё жильё, в нём можно жить"],
    ],
  },
  {
    key: "registration_region",
    short: "Прописка",
    question: "Где у вас постоянная регистрация (прописка)?",
    why: "Для некоторых мер важно уточнить регион обращения. Он может отличаться от места проживания.",
    explain:
      "Постоянная регистрация — это адрес, записанный в паспорте на странице «Место жительства». Временная регистрация в общежитии сюда не относится. Если не помните — выберите «Не знаю», это не помешает получить план.",
    dynamicOptions: () => {
      const opts = [];
      const here = survey.region && !SOFT_VALUES.includes(survey.region) && survey.region !== "Другой регион";
      if (here) opts.push([survey.region, `Там же, где живу — ${survey.region}`]);
      if (survey.region !== "Смоленская область") opts.push(["Смоленская область", "В Смоленской области"]);
      opts.push(["Другой регион", here ? "В другом регионе" : "В другом регионе России"]);
      return opts;
    },
  },
];

let view = "intro"; // intro | question | plan
let editing = false; // вопрос открыт из плана: после ответа возвращаемся к плану
let explainOpen = false;
let sharedNotice = false;
let openStep = null;
let planState = loadPlanState();
// Какую анимацию появления показать при следующей отрисовке: её читает CSS из data-enter.
let enterAnim = "intro";
let prevStep = null;

function takeEnter() {
  const value = enterAnim || "none";
  enterAnim = null;
  byId("btn-reset-chat").hidden = !STEPS.some(s => isAnswered(s.key));
  navRoot().dataset.enter = value;
  return value;
}

function loadPlanState() {
  try {
    return { done: {}, docs: {}, ...JSON.parse(sessionStorage.getItem(PLAN_KEY) || "{}") };
  } catch {
    return { done: {}, docs: {} };
  }
}

function savePlanState() {
  try { sessionStorage.setItem(PLAN_KEY, JSON.stringify(planState)); } catch { /* Доступна память страницы. */ }
}

function isAnswered(key) {
  return survey[key] !== null && survey[key] !== undefined;
}

function isSoft(key) {
  return !isAnswered(key) || SOFT_VALUES.includes(survey[key]);
}

function surveyComplete() {
  return planState.finished || STEPS.every((s) => isAnswered(s.key));
}

function stepOptions(step) {
  return step.dynamicOptions ? step.dynamicOptions() : step.options;
}

function formatAnswer(key, val) {
  if (val === null || val === undefined) return "—";
  if (val === "unknown") return "Не знаю";
  if (val === "skip") return "Не хочу отвечать";
  if (key === "age") return `${val} ${pluralRu(val, "год", "года", "лет")}`;
  if (key === "region" || key === "registration_region") return val;
  return (LABELS[key] && LABELS[key][val]) || val;
}

function pluralRu(n, one, few, many) {
  const n10 = n % 10;
  const n100 = n % 100;
  if (n100 >= 11 && n100 <= 14) return many;
  if (n10 === 1) return one;
  if (n10 >= 2 && n10 <= 4) return few;
  return many;
}

function navRoot() {
  return document.getElementById("nav-root");
}

function render() {
  if (view === "question") renderQuestion();
  else if (view === "plan") renderPlan();
  else renderIntro();
}

function goTo(nextView, { scroll = true } = {}) {
  view = nextView;
  explainOpen = false;
  enterAnim = nextView;
  if (nextView !== "question") prevStep = null;
  render();
  navRoot().querySelector(".q-title")?.focus({preventScroll:true});
  if (scroll) window.scrollTo({ top: 0, behavior:"instant" });
}

function renderIntro() {
  const started = STEPS.some((s) => isAnswered(s.key));
  takeEnter();
  mountHome(navRoot(), surveyComplete() ? "Открыть мой план" : started ? "Продолжить подбор" : "Подобрать поддержку");
}

let questionOrder = STEPS;
function renderQuestion() {
  const visible = editing ? STEPS : questionOrder;
  const position = visible.indexOf(STEPS[currentStep]);
  const step = STEPS[currentStep];
  const value = survey[step.key];
  const soft = step.softLabels || {};
  let answers = "";

  if (step.type === "age") {
    const ages = [17, 18, 19, 20, 21, 22, 23, 24];
    const custom = typeof value === "number" && !ages.includes(value);
    answers = `
      <div class="age-grid">
        ${ages
          .map((a) => `<button class="opt opt-age${value === a ? " selected" : ""}" aria-pressed="${value===a}" data-age="${a}">${a}</button>`)
          .join("")}
      </div>
      <details class="age-other"${custom ? " open" : ""}>
        <summary>Мне меньше 17 или больше 24</summary>
        <div class="age-row">
          <input type="number" id="age-input" inputmode="numeric" min="14" max="99" placeholder="Возраст" value="${custom ? value : ""}" aria-label="Возраст, полных лет" />
          <button class="btn btn-primary" data-action="age-submit">Дальше</button>
        </div>
      </details>
    `;
  } else {
    answers = `<div class="opt-list">${stepOptions(step)
      .map(
        ([val, label, hint]) => `
          <button class="opt${value === val ? " selected" : ""}" aria-pressed="${value===val}" data-val="${escapeHtml(val)}"><span class="q-choice">
            <span class="opt-label">${escapeHtml(label)}</span>
            ${hint ? `<span class="opt-hint">${escapeHtml(hint)}</span>` : ""}</span>${icon(value===val?"check":"next")}
          </button>`
      )
      .join("")}</div>`;
  }

  if (enterAnim === "question") enterAnim = prevStep !== null && currentStep < prevStep ? "back" : "fwd";
  prevStep = currentStep;
  takeEnter();
  navRoot().innerHTML = `
    <div class="q-wrap">
      <div class="q-layout">
        <aside class="q-aside" aria-label="Вопросы">
          <h2>Подбор поддержки</h2>
          <ol>${visible.map((s,i)=>{
            const active=i===position;
            const complete=!active&&isAnswered(s.key);
            return `<li><button data-jump="${STEPS.indexOf(s)}" ${active?'aria-current="step" disabled':i>position&&!editing?'disabled':''}>
              <span class="q-num">${complete?icon('check'):i+1}</span>
              <span>${s.short}${complete?`<small>${escapeHtml(formatAnswer(s.key,survey[s.key]))}</small>`:''}</span>
            </button></li>`;
          }).join('')}</ol>
          <div class="q-orbit" aria-hidden="true">
            <img src="/static/img/glass-${({region:1,age:0,status:3,study_status:0,employment_status:2,housing_status:1,registration_region:1})[step.key]}.webp" width="160" height="160" alt="">
          </div>
        </aside>
        <div class="q-card">
          <div class="q-progress">
            <button class="text-btn" data-action="back">${icon("arrow")}${editing?"К плану":"Назад"}</button>
            <span class="q-progress-text">${editing?'Меняем ответ':`Вопрос ${position+1} из ${visible.length}`}</span>
          </div>
          <div class="q-rail" role="progressbar" aria-label="Текущий вопрос" aria-valuemin="1" aria-valuemax="${visible.length}" aria-valuenow="${position+1}">${visible.map((s,i)=>`<i class="${i===position?'active':i<position?'filled':''}"></i>`).join('')}</div>
          <div class="q-body">
            <h1 tabindex="-1" class="q-title">${escapeHtml(step.question)}</h1>
            <p class="q-why">${escapeHtml(step.why)}</p>
            <button class="text-btn" data-action="explain" aria-expanded="${explainOpen}" aria-controls="question-help">${icon('info')}${explainOpen?"Скрыть пояснение":"Что это значит?"}</button>
            <div class="q-explain" id="question-help" ${explainOpen?'':'hidden'}>${escapeHtml(step.explain)}</div>
            ${answers}
            <div class="soft-row">
              <button class="btn" aria-pressed="${value==='unknown'}" data-val="unknown">${escapeHtml(soft.unknown || "Не знаю")}</button>
              <button class="btn" aria-pressed="${value==='skip'}" data-val="skip">Не хочу отвечать</button>
            </div>
            ${!editing&&currentStep>=3?`<button class="text-btn early-plan" data-action="early">Посмотреть план сейчас ${icon('arrow')}</button>`:''}
          </div>
          <div role="status" class="q-wait" hidden>Выбираем следующий вопрос…</div>
        </div>
      </div>
      <p class="q-privacy">${icon('shield')} Ответы остаются в этой вкладке. Можно вернуться и изменить их.</p>
    </div>`;
}

async function nextQuestion() {
  if(currentStep>=STEPS.length-1) return showPlan();
  if(currentStep>=2) {
    // Только текущий префикс диалога влияет на выбор следующего уточнения.
    const answers = {...survey};
    const remaining = STEPS.slice(currentStep+1);
    remaining.forEach(s=>answers[s.key]=null);
    const id=++revision;
    const card=navRoot().querySelector(".q-card");
    const waiting = setTimeout(()=> {
      if(card?.isConnected) card.querySelector('.q-wait').hidden=false;
    },400);
    if(card) card.querySelector(".q-body").inert=true;
    try {
      const result = await requestPlan(answers,true);
      if(id!==revision || view!=="question") return;
      const fields=result.action_plan.relevant_questions;
      const next = remaining.filter(s=>fields.includes(s.key));
      remaining.filter(s=>!fields.includes(s.key)).forEach(s=>survey[s.key]=null);
      saveSurvey();
      if(!next.length) return showPlan();
      questionOrder=[...questionOrder.filter(s=>STEPS.indexOf(s)<=currentStep),...next];
      currentStep=STEPS.indexOf(next[0]);
    } catch {
      if(id!==revision || view!=="question") return;
      questionOrder=STEPS;
      currentStep++;
    } finally {
      clearTimeout(waiting);
    }
  } else {
    questionOrder=STEPS;
    currentStep++;
  }
  goTo("question");
}
function applyAnswer(key, value) {
  const changed = survey[key] !== value;
  const wasAnswered = isAnswered(key);
  if(changed && wasAnswered) {
    planState.done = {};
    savePlanState();
    if(key === 'age') survey.birth_month = null;
  }
  if (changed) {
    for(const child of DEPENDENT_CHECKS[key] || []) survey[child]=null;
  }
  survey[key] = value;
  saveSurvey();
  if (changed && wasAnswered) trackEvent("answer_changed");
  if (Object.hasOwn(PLAN_CHECKS,key)) return showPlan(true);

  if (editing) {
    // После смены региона переспрашиваем прописку; прежний ответ остаётся, пока его не заменят.
    if (key === "region" && changed && isAnswered("registration_region")) {
      currentStep = STEPS.findIndex((s) => s.key === "registration_region");
      goTo("question");
      return;
    }
    showPlan();
    return;
  }
  return nextQuestion();
}

let revision = 0;
function showPlan(preview=false) {
  planState.finished=true;
  savePlanState();
  editing = false;
  openStep = null;
  view = "plan";
  explainOpen = false;
  enterAnim = "plan";
  prevStep = null;
  navRoot().dataset.enter = "none";
  navRoot().innerHTML = `<div class="plan-loading" role="status">
    <span class="plan-spinner" aria-hidden="true"></span>
    Составляем план… <button class="text-btn" data-home>На главную</button>
  </div>`;
  window.scrollTo({ top: 0, behavior: "instant" });
  evaluateSurvey(preview);
}

function editAnswer(key) {
  currentStep = Math.max(0, STEPS.findIndex((s) => s.key === key));
  editing = true;
  goTo("question");
}

function surveyPayload(answers) {
  return {
    ...answers,
    age: typeof answers.age==="number" ? answers.age : null,
    age_response: SOFT_VALUES.includes(answers.age) ? answers.age : null
  };
}
async function requestPlan(answers, preview=false) {
  const payload = surveyPayload(answers);
  const res = await fetch(preview ? "/api/evaluate?preview=true" : "/api/evaluate", {
    method:"POST", headers:{"Content-Type":"application/json"},
    body:JSON.stringify(payload), signal: AbortSignal.timeout(preview?4500:15000)
  });
  if(!res.ok) throw Error(String(res.status));
  return res.json();
}
async function evaluateSurvey(preview=false) {
  const requestId = ++revision;
  try {
    const result = await requestPlan(survey,preview);
    if(requestId !== revision) return;
    lastEval = result;
  } catch {
    if(requestId !== revision) return;
    if (view === "plan") {
      navRoot().innerHTML = `
        <div class="q-wrap"><div class="q-card">
          <div class="alert alert-danger">Не получилось составить план: нет связи с сервисом. Ваши ответы сохранены в этой вкладке.</div>
          <button class="btn btn-primary" data-action="retry">Попробовать ещё раз</button>
        </div></div>`;
    }
    return;
  }
  if (view === "plan") {
    const initial = enterAnim === "plan";
    const restoreMonth = document.activeElement?.id==="birth-month";
    renderPlan();
    if(initial) navRoot().querySelector('h1')?.focus({preventScroll:true});
    if(restoreMonth) byId('birth-month')?.focus({preventScroll:true});
  }
}

function allItems(data) {
  return [...data.matched, ...data.needs_clarification];
}

function stepDone(step) {
  return Boolean(planState.done[step.where]);
}

function stepClarify(step) {
  const seen = [];
  step.items.forEach((it) => it.clarify.forEach((c) => !seen.includes(c) && seen.push(c)));
  return seen;
}

function phraseFor(step) {
  const topic = step.items[0]?.title || "Меры поддержки";
  return `Здравствуйте! Хочу уточнить условия по теме «${topic}». Подскажите, какие документы нужны и как подать заявление?`;
}

function deadlineBadge(d) {
  if (d.kind === "age_start") return `с ${d.boundary_age} лет`;
  if (d.urgency === "now") return "не откладывайте";
  if (d.exact) return `осталось ≈ ${d.months_min} мес.`;
  if (d.months_min === 0) return d.months_max === 12 ? "осталось меньше года" : `осталось меньше ${d.months_max} мес.`;
  if (d.months_min % 12 || d.months_max % 12) return `осталось ${d.months_min}–${d.months_max} мес.`;
  return `осталось ${d.months_min / 12}–${d.months_max / 12} ${pluralRu(d.months_max / 12, "год", "года", "лет")}`;
}

function renderDeadlines(plan) {
  const limits = plan.deadlines.filter((d) => d.kind === "age_limit");
  const starts = plan.deadlines.filter((d) => d.kind === "age_start");
  const cardNotes = [];
  plan.steps.forEach((s) =>
    s.items.forEach((it) => {
      if (it.deadline_note) cardNotes.push(it);
    })
  );
  if (!plan.deadlines.length && !cardNotes.length) return "";

  // Меры с одинаковым сроком показываем одной строкой, чтобы не повторять текст
  const groupRows = (list) => {
    const groups = [];
    list.forEach((d) => {
      const g = groups.find((x) => x.text === d.text && x.urgency === d.urgency);
      if (g) g.items.push(d);
      else groups.push({ text: d.text, urgency: d.urgency, kind: d.kind, badge: deadlineBadge(d), items: [d] });
    });
    return groups
      .map(
        (g) => `
    <li class="dl dl-${g.urgency}${g.kind === "age_start" ? " dl-future" : ""}">
      <div class="dl-badge">${escapeHtml(g.badge)}</div>
      <ul class="dl-titles">
        ${g.items
          .map((d) =>
            d.kind === "age_limit"
              ? `<li><button class="link-btn dl-title" data-open-card="${escapeHtml(d.measure_id)}">${escapeHtml(d.title)}</button></li>`
              : `<li><span class="dl-title">${escapeHtml(d.title)}</span></li>`
          )
          .join("")}
      </ul>
      <div class="dl-text">${escapeHtml(g.text)}</div>
    </li>`
      )
      .join("");
  };

  const monthPicker =
    typeof survey.age === "number" && plan.deadlines.length
      ? `<div class="month-picker no-print">
          <label for="birth-month">Уточнить срок по месяцу рождения</label>
          <select id="birth-month">
            <option value="">Не указывать</option>
            ${MONTHS.map((m, i) => `<option value="${i + 1}"${survey.birth_month === i + 1 ? " selected" : ""}>${m}</option>`).join("")}
          </select>
        </div>`
      : "";

  return `
    <section class="plan-block plan-deadlines" tabindex="-1" id="plan-deadlines">
      <h2>${icon("calendar")} Возраст и сроки</h2>
      ${
        limits.length
          ? `<ul class="dl-list">${groupRows(limits)}</ul>`
          : `<p class="muted-text">${typeof survey.age === "number" ? "По вашим ответам мер, которые скоро закончатся из-за возраста, нет." : "Возраст не указан, поэтому сроки по возрасту не посчитаны."}</p>`
      }
      ${monthPicker}
      ${
        starts.length
          ? `<h3>Что стоит проверить позже</h3><ul class="dl-list">${groupRows(starts)}</ul>`
          : ""
      }
      ${
        cardNotes.length
          ? `<details class="dl-notes"><summary>Сроки из карточек (${cardNotes.length})</summary>
              <ul>${cardNotes
                .map((it) => `<li><strong>${escapeHtml(it.title)}.</strong> ${escapeHtml(it.deadline_note)}</li>`)
                .join("")}</ul></details>`
          : ""
      }
    </section>`;
}

function countedDocs(docs) {
  return docs.filter(d=>planState.docs[d]).length;
}

function renderDocList(docs, steps, visit) {
  return `<ul class="check-list">${docs.map(doc=>{
    const uses = steps?.filter(step=>step.documents.includes(doc)) || [visit];
    const conditional = uses.every(step=>step.documents_to_confirm?.includes(doc));
    const visits = uses.map(step=>step.where);
    const places=visit?"":steps.length>1&&visits.length===steps.length?"Для всех визитов":visits.join(' · ');
    return `<li><label><input type="checkbox" data-doc="${escapeHtml(doc)}" ${planState.docs[doc]?"checked":""}>
      <span>${escapeHtml(doc)}${conditional?'<small class="confirm-doc">Сначала уточните, нужен ли документ</small>':''}${places?`<small>${escapeHtml(places)}</small>`:''}</span>
    </label></li>`;
  }).join('')}</ul>`;
}

function renderStep(step, idx, isFirstTodo) {
  const done = stepDone(step);
  const open = openStep === idx || (openStep === null && isFirstTodo);
  const clarify = stepClarify(step);
  const regNotes = [...new Set(step.items.map(it => it.registration_note).filter(Boolean))];
  const items = allItems(lastEval);
  const category = items.find(it=>it.measure.id===step.items[0]?.measure_id)?.measure.category;
  const topic = step.where.startsWith("Приёмная комиссия колледжа") ? "Колледж" :
    ({"Правовая помощь":"Юрист","Повседневные расходы":"Расходы"})[category] || category || "Визит";
  const glass = Math.max(0,topics.findIndex(([title])=>title===category));
  const label = `Визит ${idx+1}. ${topic}. ${step.where}${done?". Завершён":""}`;
  return `
    <li class="step${done ? " step-done" : ""}${open ? " step-open" : ""}${isFirstTodo ? " step-first" : ""}">
      <button class="step-toggle no-print" data-toggle-step="${idx}" aria-controls="step-${idx}" aria-expanded="${open}"
              aria-label="${escapeHtml(label)}" title="${escapeHtml(step.where)}">
        <span class="step-num" aria-hidden="true">${done?icon('check'):idx+1}</span>
        <img src="/static/img/glass-${glass}.webp" width="80" height="80" alt="">
        <span>${escapeHtml(topic)}</span>
      </button>
      <div class="step-body" id="step-${idx}" role="region" aria-label="${escapeHtml(label)}">
        <div class="step-flag">${icon("pin")} Визит ${idx+1} · ${step.needs_clarification?"Уточните условия":"Совпало по ответам"}</div>
        <h3 class="step-where">${escapeHtml(step.where)}</h3>
        <p>${escapeHtml(step.first_action)}</p>
        <div class="step-actions no-print">
          <button class="btn btn-primary prepare" data-visit="${idx}">${icon("chat")} Подготовиться к визиту</button>
          <label class="done-toggle"><input type="checkbox" data-done="${idx}"${done ? " checked" : ""}> <span>Визит завершён</span></label>
        </div>
        ${step.documents.length ? `<div class="step-section">
          <h3>Возьмите с собой <span data-doc-count="${idx}">${countedDocs(step.documents)} из ${step.documents.length}</span></h3>
          ${renderDocList(step.documents, null, step)}
        </div>` : ""}
        <div class="step-section">
          <h3>Меры поддержки</h3>
          <ul class="ask-list">${step.items.map(it=>{
            const match=it.match_level==='matched';
            const item=items.find(x=>x.measure.id===it.measure_id);
            const reason=match?item?.reasons.at(-1):item?.missing_or_clarify[0];
            const url=item?.measure.instruction_url||item?.measure.official_source.url;
            return `<li>
              <button class="link-btn" data-open-card="${escapeHtml(it.measure_id)}">${escapeHtml(it.title)} ${icon('next')}</button>
              <span class="badge ${match?"badge-match":"badge-clarify"}">${match?"По ответам подходит":"Нужно уточнить"}</span>
              <small class="measure-reason">${escapeHtml(reason)}</small>
              <small class="print-only">${escapeHtml(url)}</small>
            </li>`;
          }).join("")}</ul>
        </div>
        ${clarify.length || regNotes.length ? `<div class="step-section">
          <h3>Уточните на месте</h3>
          <ul>${[...regNotes, ...clarify].map(c=>`<li>${escapeHtml(c)}</li>`).join("")}</ul>
        </div>` : ""}
        <p class="print-only">Что можно сказать. ${escapeHtml(phraseFor(step))}</p>
      </div>
    </li>`;
}

function checkOptions(field, options=CHECK_ANSWERS) {
  return `<div class="check-options" role="group" aria-label="${escapeHtml(PLAN_CHECKS[field])}">
    ${Object.keys(CHECK_ANSWERS).map(value=>`<button class="btn btn-sm"
      data-check="${field}" data-check-value="${value}" aria-pressed="${survey[field]===value}">
      ${escapeHtml(options[value] || CHECK_ANSWERS[value])}</button>`).join('')}
  </div>`;
}

function renderFollowUps(data) {
  const followUps=(data.action_plan.follow_ups || []).filter(q=>Object.hasOwn(PLAN_CHECKS,q.field));
  if(!followUps.length) return "";
  return `<section class="plan-checks no-print" aria-label="Дополнительные вопросы">
    ${followUps.map(q=>{
      const titles=allItems(data).filter(i=>q.measure_ids.includes(i.measure.id)).map(i=>i.measure.title);
      return `<div class="plan-check">
        <div><small>Уточнение · ${escapeHtml(titles.join(", "))}</small>
          <strong>${escapeHtml(q.question)}</strong></div>
        ${checkOptions(q.field,q.options)}
      </div>`;
    }).join('')}
  </section>`;
}

function renderAnswers() {
  return `
    <section class="plan-block plan-answers no-print" id="plan-answers" tabindex="-1">
      <h2>Ваши ответы</h2>
      <p class="muted-text">Измените ответ для нового расчёта. Отметки о визитах сбросятся.</p>
      <ul class="answer-list">
        ${STEPS.map(
          (s) => `
          <li>
            <div><span class="answer-q">${escapeHtml(s.short)}</span><span class="answer-a${isSoft(s.key) ? " answer-soft" : ""}">${escapeHtml(formatAnswer(s.key, survey[s.key]))}</span></div>
            <button class="link-btn" data-edit="${s.key}" aria-label="Изменить ответ: ${escapeHtml(s.short)}" title="Изменить ответ">${icon("next")}</button>
          </li>`
        ).join("")}
      </ul>
      ${Object.entries(PLAN_CHECKS).filter(([field])=>isAnswered(field)).map(([field,question])=>`
        <details class="answered-check" data-answered="${field}">
          <summary><span>${escapeHtml(question)}</span>
            ${escapeHtml(formatAnswer(field,survey[field]))} · Изменить</summary>
          ${checkOptions(field)}
        </details>`).join('')}
      <button class="btn btn-sm btn-danger" data-action="reset">Стереть ответы и начать заново</button>
    </section>`;
}

function renderPlan() {
  const data = lastEval;
  if (!data) return;
  const plan = data.action_plan;
  const steps = plan.steps;
  const total = data.matched.length + data.needs_clarification.length;
  const doneCount = steps.filter(stepDone).length;
  const firstTodo = steps.findIndex((s) => !stepDone(s));
  const softStep = STEPS.find(s => s.key===plan.next_best_field);
  const today = new Date().toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: "numeric" });

  let notices = "";
  if (sharedNotice) {
    notices += `<div class="alert alert-info no-print">Этот план открыт по ссылке. Ответы взяты из самой ссылки и на сервере не хранятся.</div>`;
  }
  (data.contradictions || []).forEach((c) => {
    notices += `<div class="alert alert-danger"><strong>Стоит уточнить.</strong> ${escapeHtml(c)}
      <div class="no-print">${c.includes("аренд") ? '<button class="link-btn" data-edit="age">Изменить возраст</button> или <button class="link-btn" data-edit="housing_status">ответ о жилье</button>' : '<button class="link-btn" data-edit="study_status">Изменить ответ про учёбу</button> или <button class="link-btn" data-edit="employment_status">про работу</button>'}</div></div>`;
  });
  if (data.region_notice) {
    notices += `<div class="alert ${data.supported_region ? "alert-info" : "alert-warn"}">${escapeHtml(data.region_notice)}</div>`;
  }
  if (data.age_pilot_notice) notices += `<div class="alert alert-info">${escapeHtml(data.age_pilot_notice)}</div>`;
  if (data.legal_basis_notice) notices += `<div class="alert alert-info">${escapeHtml(data.legal_basis_notice)}</div>`;
  if (data.legal_hold_notice) notices += `<div class="alert alert-info">${escapeHtml(data.legal_hold_notice)}</div>`;
  if (data.fallback_guidance) notices += `<div class="alert alert-warn">${escapeHtml(data.fallback_guidance)} <a href="https://www.gosuslugi.ru/" rel="noopener noreferrer" target="_blank">Открыть Госуслуги ↗</a></div>`;

  const refine =
    softStep && (plan.next_best_question || data.needs_clarification.length)
      ? `<div class="refine no-print">
          <div>
            <strong>Уточните один ответ${plan.next_best_count?' для '+plan.next_best_count+' '+pluralRu(plan.next_best_count,'меры','мер','мер'):''}.</strong>
            На вопрос «${escapeHtml(softStep.question)}» пока нет ответа.
            ${softStep.key === "status" ? "Если не знаете статус — спросите в органе опеки по месту жительства." : ""}
          </div>
          <button class="btn btn-sm" data-edit="${softStep.key}">Ответить</button>
        </div>`
      : "";

  const docs = [...new Set(steps.flatMap(s=>s.documents))];
  const matched=data.matched.length;
  const clarify=data.needs_clarification.length;
  const summary = total ? [
    matched?`${matched} ${pluralRu(matched, "совпадение", "совпадения", "совпадений")} по ответам`:"",
    clarify?`Уточнить ${clarify} ${pluralRu(clarify, "меру", "меры", "мер")}`:"",
  ].filter(Boolean).join(" · ") : "По вашим ответам подходящих мер в базе не нашлось.";

  const nearest = plan.deadlines.find((d) => d.kind === "age_limit");
  const showTiming = navRoot().querySelector(".plan-timing")?.open || nearest?.urgency==="now";
  const deadlines = total || plan.deadlines.length ? renderDeadlines(plan) : "";
  const timing = nearest
    ? `<details class="plan-timing" ${showTiming?"open":""}>
        <summary class="next-deadline next-deadline-${nearest.urgency} no-print">
          <span class="next-deadline-when">${icon("clock")} <span>${escapeHtml(deadlineBadge(nearest))}</span>${icon("down")}</span>
          <span class="next-deadline-what">Возрастной ориентир · ${escapeHtml(nearest.title)}${nearest.needs_clarification?" · Уточните условия":""}</span>
        </summary>
        ${deadlines}
      </details>`
    : deadlines;

  byId("matches-list").innerHTML=allItems(data).map(item=>`
    <button class="catalog-row" data-result="${escapeHtml(item.measure.id)}">
      <span><span class="badge ${item.match_level==='matched'?'badge-match':'badge-clarify'}">${item.match_level==='matched'?'Совпало по ответам':'Нужно уточнить'}</span>
      <strong>${escapeHtml(item.measure.title)}</strong><small>${escapeHtml(item.missing_or_clarify[0] || item.reasons.at(-1))}</small></span>${icon("next")}
    </button>`).join("");
  const a = data.audit;
  const previous = navRoot().querySelector(".step-list");
  const changedVisit = previous ? steps.findIndex((s,i)=>previous.children[i]?.classList.contains("step-done") !== stepDone(s)) : -1;
  const initial = takeEnter()==="plan";
  navRoot().innerHTML = `
    <div class="plan">
      <div class="plan-head">
        <div class="print-only print-title">Навигатор мер поддержки · фонд «Дети наши» · ${escapeHtml(today)}</div>
        <div class="plan-lead"><div>
          <h1 tabindex="-1">Ваш план</h1>
          <p class="plan-summary">${escapeHtml(summary)}</p>
        </div>
        <div class="plan-actions no-print">
          <button class="text-btn" data-action="answers" title="Изменить ответы" aria-label="Изменить ответы">${icon('adjust')} <span>Изменить ответы</span></button>
          ${total?`<button class="text-btn" data-action="print" aria-label="Сохранить в PDF" title="Сохранить в PDF">${icon('downArrow')} PDF</button>
          <button class="btn btn-sm" data-action="share-open" aria-expanded="false" aria-controls="share-box" aria-label="Показать наставнику" title="Показать наставнику"><span>Показать наставнику</span> ${icon("diagonal")}</button>`:''}
        </div></div>
        ${allItems(data).some(i=>i.measure.is_demo)?'<p class="demo-warning">Демо · Карточки ждут проверки экспертом фонда. Назначение не гарантировано.</p>':''}
        ${total?`
              <div class="share-box no-print" id="share-box" hidden>
                <p><strong>Как показать план человеку, которому вы доверяете</strong></p>
                <p class="muted-text">Внимание! В ссылке видны все ваши ответы, включая статус и ответы на дополнительные вопросы. Любой, кто получит ссылку, сможет увидеть их. При открытии сайт заново запросит подбор. В файле будет план без отдельного списка ответов.</p>
                <div class="share-actions">
                  <button class="btn btn-sm" data-action="copy-link">Скопировать ссылку на план</button>
                  <button class="btn btn-sm" data-action="download">Скачать план файлом</button>
                  ${navigator.share ? `<button class="btn btn-sm" data-action="native-share">Отправить…</button>` : ""}
                </div>
                <input type="text" id="share-link" readonly aria-label="Ссылка на план" />
                <div class="share-status" id="share-status" role="status"></div>
              </div>`
            : ""
        }
        ${notices}
        ${refine}
      </div>
      <div class="plan-toolbar no-print">
        ${total?`<button class="text-btn" data-dialog="matches">${icon("book")} Все меры <span>${total}</span></button>`:'<button class="text-btn" data-catalog>Смотреть все меры</button>'}
        ${docs.length?`<button class="text-btn" data-pack>${icon("check")} Документы <span data-doc-count="all">${countedDocs(docs)} из ${docs.length}</span></button>`:''}
        <button class="text-btn" data-compare>Что изменится, если… ${icon("arrow")}</button>
      </div>
      <div class="plan-main">
        ${steps.length?`<div class="journey"><div class="plan-progress" tabindex="-1">
          <h2>${doneCount===steps.length?"Все визиты завершены":"Куда обратиться"}</h2>
          <span>Готово ${doneCount} из ${steps.length}</span>
          <svg width="40" height="40" viewBox="0 0 40 40" aria-hidden="true">
            <circle cx="20" cy="20" r="17"/>
            <circle cx="20" cy="20" r="17" pathLength="100" stroke-dasharray="${100*doneCount/steps.length} 100"/>
          </svg>
        </div>
        <ol class="step-list" style="--places:${steps.length}">${steps.map((s, i) => renderStep(s, i, i === firstTodo)).join("")}</ol></div>`:""}
        <div class="finish">
          ${icon("info")}
          <div>
            <div class="finish-title">Что важно знать</div>
            <p class="plan-disclaimer">${escapeHtml(data.disclaimer)}</p>
          </div>
        </div>
        ${
          data.excluded && data.excluded.length
            ? `<details class="audit-box no-print"><summary>Почему в плане нет других мер (${data.excluded.length})</summary>${data.excluded
                .map((e) => `<div class="cell-sub"><strong>${escapeHtml(e.title)}</strong> — ${escapeHtml(e.reason)}</div>`)
                .join("")}</details>`
            : ""
        }
        <details class="audit-box no-print">
          <summary>Как составлен план</summary>
          <div>
            План собран по заранее записанным правилам, без нейросети. Дата расчёта плана: <strong>${escapeHtml(a.evaluation_date)}</strong>.
          </div>
          <div class="audit-grid">
            <div class="stat-tile"><div class="stat-num">${a.total_in_db}</div><div class="stat-label">Всего в базе</div></div>
            <div class="stat-tile"><div class="stat-num">${a.active_evaluated}</div><div class="stat-label">Актуальных проверено</div></div>
            <div class="stat-tile"><div class="stat-num">${a.filtered_expired}</div><div class="stat-label">Скрыто просроченных</div></div>
            <div class="stat-tile"><div class="stat-num">${a.filtered_draft + a.filtered_archived}</div><div class="stat-label">Скрыто черновиков/архива</div></div>
            <div class="stat-tile"><div class="stat-num">${a.filtered_legal_hold}</div><div class="stat-label">Скрыто: изменился закон</div></div>
          </div>
        </details>
      </div>

      <aside class="plan-side">
        ${renderFollowUps(data)}
        ${timing}
        ${renderAnswers()}
        <button class="link-btn no-print" id="btn-glossary-plan" data-action="glossary">Словарь терминов</button>
      </aside>
    </div>
  `;
  if(steps.length && !initial && changedVisit>=0) {
    const list=navRoot().querySelector(".step-list");
    list.children[changedVisit]?.classList.add("step-updated");
    const delta=stepDone(steps[changedVisit])?1:-1;
    const ring=navRoot().querySelector(".plan-progress circle+circle");
    ring.style.setProperty("--previous-progress", String(100*(doneCount-delta)/steps.length));
    ring.classList.add("progress-updated");
  }
}

function shareLink() {
  const answers = {};
  Object.keys(DEFAULT_SURVEY).forEach((k) => {
    if (survey[k] !== null && survey[k] !== undefined) answers[k] = survey[k];
  });
  const packed = btoa(unescape(encodeURIComponent(JSON.stringify(answers))))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
  return `${location.origin}${location.pathname}#plan=${packed}`;
}

function readSharedSurvey() {
  const m = location.hash.match(/^#plan=([A-Za-z0-9_-]+)$/);
  if (!m) return null;
  try {
    const raw = JSON.parse(decodeURIComponent(escape(atob(m[1].replace(/-/g, "+").replace(/_/g, "/")))));
    const clean = { ...DEFAULT_SURVEY };
    Object.keys(DEFAULT_SURVEY).forEach((k) => {
      const v = raw[k];
      if (k === "age" || k === "birth_month") {
        if (Number.isInteger(v) && (k==="age" ? v>=14 && v<=99 : v>=1 && v<=12)) clean[k] = v;
        else if (k === "age" && SOFT_VALUES.includes(v)) clean[k] = v;
      } else if (typeof v === "string") {
        const allowed = LABELS[k] ? Object.keys(LABELS[k]) : [...STEPS[0].options.map(([code])=>code),...SOFT_VALUES];
        if(allowed.includes(v)) clean[k]=v;
      }
    });
    return clean;
  } catch {
    return null;
  }
}

function planToText(data) {
  const plan = data.action_plan;
  const lines = [];
  lines.push("МОЙ ПЛАН: МЕРЫ ПОДДЕРЖКИ");
  lines.push(`Составлен ${new Date().toLocaleDateString("ru-RU")} в навигаторе фонда «Дети наши».`);
  if(allItems(data).some(i=>i.measure.is_demo)) lines.push("Учебный пример. Экспертной проверки пока нет.");
  lines.push(data.disclaimer, "");
  (data.contradictions || []).forEach((c) => lines.push(`ВНИМАНИЕ: ${c}`, ""));
  if (data.region_notice) lines.push(data.region_notice, "");
  const limits = plan.deadlines.filter((d) => d.kind === "age_limit");
  const starts = plan.deadlines.filter((d) => d.kind === "age_start");
  if (limits.length) {
    lines.push("ВОЗРАСТНЫЕ ОРИЕНТИРЫ");
    limits.forEach((d) => lines.push(`- ${d.title}. ${d.text}`));
    lines.push("");
  }
  plan.steps.forEach((s, i) => {
    lines.push(`ШАГ ${i + 1}. ${s.where.toUpperCase()}${s.needs_clarification ? " (сначала уточните условия)" : ""}`);
    lines.push(`С чего начать: ${s.first_action}`);
    lines.push("О чём спросить:");
    s.items.forEach((it) => {
      lines.push(`  - ${it.title} (${it.match_level === "matched" ? "подходит по ответам" : "нужно уточнить"})`);
      const m = allItems(data).find(x=>x.measure.id===it.measure_id)?.measure;
      if(m) lines.push("    Источник: " + m.official_source.url);
      if(m?.instruction_url) lines.push("    Материалы ведомства: " + m.instruction_url);
      if (it.deadline_note) lines.push(`    Сроки: ${it.deadline_note}`);
    });
    [...new Set(s.items.map((it) => it.registration_note).filter(Boolean))].forEach((n) => lines.push(`Важно: ${n}`));
    if (s.documents.length) {
      lines.push("Возьмите с собой:");
      s.documents.forEach((d) => lines.push(`  [ ] ${d}${s.documents_to_confirm?.includes(d)?" (уточнить, нужен ли документ)":""}`));
    }
    const clarify = stepClarify(s);
    if (clarify.length) {
      lines.push("Уточните на месте:");
      clarify.forEach((c) => lines.push(`  - ${c}`));
    }
    lines.push(`Что можно сказать: ${phraseFor(s)}`, "");
  });
  if (starts.length) {
    lines.push("ЧТО СТОИТ ПРОВЕРИТЬ ПОЗЖЕ");
    starts.forEach((d) => lines.push(`- ${d.title}. ${d.text}`));
    lines.push("");
  }
  return lines.join("\n");
}

function setShareStatus(text) {
  const el = document.getElementById("share-status");
  if (el) el.textContent = text;
}

async function copyShareLink() {
  const link = shareLink();
  const input = document.getElementById("share-link");
  input.value = link;
  try {
    await navigator.clipboard.writeText(link);
    setShareStatus("Ссылка скопирована. Отправляйте её только тому, кому доверяете: по ней видны ваши ответы.");
  } catch {
    input.focus();
    input.select();
    setShareStatus("Скопируйте ссылку из поля выше. Отправляйте её только тому, кому доверяете.");
  }
  trackEvent("plan_shared");
}

function downloadPlan() {
  const blob = new Blob([planToText(lastEval)], { type: "text/plain;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "moy-plan-podderzhki.txt";
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  setShareStatus("Файл сохранён на это устройство. Его можно открыть без интернета.");
  trackEvent("plan_saved");
}

function resetSurvey() {
  revision++;
  survey = { ...DEFAULT_SURVEY };
  planState = { done: {}, docs: {} };
  ["matches-list","detail-header","detail-body","visit-body","compare-body"].forEach(id=>byId(id).replaceChildren());
  try { sessionStorage.removeItem(SESSION_KEY); sessionStorage.removeItem(PLAN_KEY); } catch { /* Хранилище отключено. */ }
  if (location.hash) history.replaceState(null, "", location.pathname);
  questionOrder=STEPS;
  currentStep = 0;
  editing = false;
  sharedNotice = false;
  lastEval = null;
  goTo("intro");
}

navRoot().addEventListener("click", (e) => {
  const el = e.target.closest("button");
  if (!el) return;
  const step = STEPS[currentStep];

  if (el.dataset.jump !== undefined) {
    revision++;
    currentStep=Number(el.dataset.jump);
    return goTo("question");
  }
  if (el.dataset.check && Object.hasOwn(PLAN_CHECKS,el.dataset.check) && Object.hasOwn(CHECK_ANSWERS,el.dataset.checkValue)) {
    return applyAnswer(el.dataset.check,el.dataset.checkValue);
  }
  if (el.dataset.val !== undefined) return applyAnswer(step.key, el.dataset.val);
  if (el.dataset.age !== undefined) return applyAnswer("age", Number(el.dataset.age));
  if (el.dataset.edit) return editAnswer(el.dataset.edit);
  if (el.dataset.openCard) {
    const found = lastEval && allItems(lastEval).find((x) => x.measure.id === el.dataset.openCard);
    if (found) openCardModal(found);
    return;
  }
  if (el.dataset.toggleStep !== undefined) {
    const idx = Number(el.dataset.toggleStep);
    const isOpen = el.getAttribute("aria-expanded") === "true";
    const previous = navRoot().querySelector(".step-open .step-toggle");
    const reduced = document.documentElement.dataset.motion === "reduce";
    if(previous && !isOpen && !reduced) {
      el.style.setProperty("--prev-x", `${previous.offsetLeft - el.offsetLeft}px`);
      el.style.setProperty("--prev-y", `${previous.offsetTop - el.offsetTop}px`);
    }
    openStep = isOpen ? -1 : idx;
    navRoot().querySelectorAll('[data-toggle-step]').forEach(button=>{
      const active=button===el&&!isOpen;
      button.setAttribute("aria-expanded", String(active));
      button.classList.toggle("move",active && !!previous && !reduced);
      button.closest(".step").classList.toggle("step-open",active);
    });
    const bounds = el.getBoundingClientRect();
    if (bounds.top < 0 || (!isOpen && bounds.bottom + 250 > window.innerHeight)) {
      el.scrollIntoView({block:"start",behavior:reduced?"instant":"smooth"});
    }
    return;
  }

  switch (el.dataset.action) {
    case "early":

      return showPlan();
    case "start":
      if(surveyComplete()) return showPlan();
      questionOrder=STEPS;
      currentStep = Math.max(0, STEPS.findIndex((s) => !isAnswered(s.key)));
      return goTo("question");
    case "explain":
      explainOpen = !explainOpen;
      byId("question-help").hidden=!explainOpen;
      el.setAttribute("aria-expanded", String(explainOpen));
      el.innerHTML=icon("info")+(explainOpen?"Скрыть пояснение":"Что это значит?");
      return;
    case "back":
      revision++;
      if (editing) return showPlan();
      if (currentStep === 0) return goTo("intro");
      currentStep = STEPS.indexOf(questionOrder[questionOrder.indexOf(STEPS[currentStep])-1]);
      return goTo("question");
    case "age-submit": {
      const input = byId("age-input");
      input.required = true;
      if (!input.reportValidity()) return;
      const v = input.valueAsNumber;
      return applyAnswer("age", v);
    }
    case "retry":
      return showPlan();
    case "answers":
      byId('plan-answers').scrollIntoView();
      byId('plan-answers').querySelector('button').focus({preventScroll:true});
      return;
    case "goto-deadlines":
      byId("plan-deadlines").scrollIntoView({ block: "start" });
      byId("plan-deadlines").focus({preventScroll:true});
      break;
    case "print":
      trackEvent("plan_printed");
      return window.print();
    case "share-open": {
      const box = document.getElementById("share-box");
      box.hidden = !box.hidden;
      el.setAttribute("aria-expanded",String(!box.hidden));
      if (!box.hidden) document.getElementById("share-link").value = shareLink();
      return;
    }
    case "copy-link":
      return copyShareLink();
    case "download":
      return downloadPlan();
    case "native-share":
      trackEvent("plan_shared");
      return navigator.share({ title: "Мой план: меры поддержки", text: planToText(lastEval) }).catch(() => {});
    case "glossary":
      return document.getElementById("modal-glossary").classList.add("open");
    case "reset":
      return resetSurvey();
    default:
  }
});

navRoot().addEventListener("change", (e) => {
  const el = e.target;
  if (el.id === "birth-month") {
    survey.birth_month = el.value ? Number(el.value) : null;
    saveSurvey();
    evaluateSurvey(true);
  } else if (el.dataset.doc !== undefined) {
    markDocument(el.dataset.doc,el.checked);
  } else if (el.dataset.done !== undefined) {
    const step = lastEval.action_plan.steps[Number(el.dataset.done)];
    planState.done[step.where] = el.checked;
    savePlanState();
    if (el.checked) trackEvent("plan_step_done");
    openStep = null;
    renderPlan();
    const next = navRoot().querySelector(".step-open .step-toggle, .step-first .step-toggle") || navRoot().querySelector(".plan-progress");
    next.scrollIntoView({block:"center"});
    next.focus({preventScroll:true});
  }
});

navRoot().addEventListener("keydown", (e) => {
  if (e.key === "Enter" && e.target.id === "age-input") {
    e.preventDefault();
    navRoot().querySelector('[data-action="age-submit"]').click();
  }
});

function formatLegalRefs(refs) {
  return (refs || []).map((r) => [r.act_id, r.article, r.clause].filter(Boolean).join("/")).join(", ");
}

function parseLegalRefs(text) {
  return text
    .split(",")
    .map((part) => part.trim().split("/").map((x) => x.trim()))
    .filter((p) => p[0] && p[1])
    .map(([act_id, article, clause]) => ({ act_id, article, clause: clause || null }));
}

// Юридический блок карточки. Показывает только то, что сервер собрал из сверенных привязок
// (item.legal_basis); текст, введённый редактором, сюда не попадает.
function renderLegalCitation(c) {
  const where = [c.article ? `статья ${c.article}` : "", c.clause ? `пункт (часть) ${c.clause}` : ""].filter(Boolean).join(", ");
  const verified = c.status === "verified";
  return `<li class="legal-citation" data-legal-status="${escapeHtml(c.status)}">
    <cite><a href="${escapeHtml(c.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(c.act_title)}${where ? ", " + escapeHtml(where) : ""}</a></cite>
    ${c.heading ? `<p class="legal-citation-heading">${escapeHtml(c.heading)}</p>` : ""}
    ${c.quote ? `<blockquote class="legal-citation-quote" cite="${escapeHtml(c.url)}">«${escapeHtml(c.quote)}${c.quote_truncated ? "…" : ""}»</blockquote>` : ""}
    <p class="legal-citation-meta"><small>${
      verified
        ? `Редакция от <time>${escapeHtml(c.edition || "—")}</time>; текст сверен с порталом <time>${escapeHtml(c.text_fetched_at || "—")}</time>.`
        : "<strong>Не подтверждено:</strong> текст нормы автоматически не сверяется."
    }${c.note ? " " + escapeHtml(c.note) : ""}</small></p>
  </li>`;
}

function renderLegalBasis(item) {
  return `<details class="detail-block legal-basis">
    <summary>На чём основано · текст закона</summary>
    <ul class="legal-basis-list">${(item.legal_basis || []).map(renderLegalCitation).join("")}</ul>
    <p class="legal-basis-disclaimer"><small>Ссылки и цитаты взяты из официального текста на pravo.gov.ru автоматически.
      Пересказ условий в карточке составлен редакцией и юристом не проверялся — при расхождении верен текст закона.</small></p>
  </details>`;
}

function catalogConditions(measure) {
  const rules = measure.rules;
  const rows = [];
  if(measure.scope === "regional") {
    rows.push([measure.requires_registration_region ? "Регистрация" : "Регион",measure.regions.join(", ")]);
  }
  if(rules.age_min != null) rows.push(["Возраст от",rules.age_min]);
  if(rules.age_max != null && rules.age_max<99) {
    rows.push(["Возраст до",rules.age_max + (rules.retained_after_age_max ? " · Уточните, может ли поддержка сохраниться позже" : "")]);
  }
  for(const [field,key,title] of ruleChoices) {
    if(rules[field]?.length) rows.push([title,rules[field].map(val=>formatAnswer(key,val)).join(" или ")]);
  }
  return rows.length ? `<details class="detail-block">
    <summary>Какие условия учитывает подбор</summary>
    ${rows.map(([title,text])=>`<p><b>${escapeHtml(title)}</b> · ${escapeHtml(text)}</p>`).join("")}
  </details>` : "";
}

function openCardModal(item, fromCatalog=false) {
  const m = item.measure;
  trackEvent("card_viewed", m.id);

  document.getElementById("detail-header").innerHTML = `
    <div>
      <div class="measure-top">
        ${fromCatalog?'':`<span class="badge ${item.match_level === "matched" ? "badge-match" : "badge-clarify"}">
          ${item.match_level === "matched" ? "Условия анкеты совпали" : "Требует уточнения"}
        </span>`}
        <span class="badge badge-cat">${escapeHtml(m.category)}</span>
        ${m.scope==='regional'?`<span class="badge">${escapeHtml(m.regions.join(', '))}</span>`:''}
      </div>
      <h3>${escapeHtml(m.title)}</h3>
    </div>
  `;

  document.getElementById("detail-body").innerHTML = `
    ${
      m.is_demo
        ? '<div class="alert alert-warn">Учебный пример. Эксперт фонда ещё не проверял эту карточку.</div>'
        : ""
    }
    <p class="detail-lead">${escapeHtml(m.short_description)}</p>
    <div class="detail-start">
      <h4>${icon('pin')} Куда обратиться</h4>
      <p>${escapeHtml(m.where_to_apply||m.how_to_apply[0])}</p>
      <div class="detail-actions">
        <button id="detail-pocket" class="btn btn-primary">Открыть памятку ${icon('diagonal')}</button>
        ${m.instruction_url?`<a class="text-btn" id="instruction" href="${escapeHtml(m.instruction_url)}" target="_blank" rel="noopener noreferrer">Сайт ведомства ${icon('diagonal')}</a>`:""}
      </div>
    </div>
    ${fromCatalog?catalogConditions(m):""}
    ${!fromCatalog && item.reasons.length?`<div class="detail-block"><h4>Почему показываем эту меру</h4><ul>${item.reasons.map(r=>`<li>${escapeHtml(r)}</li>`).join('')}</ul></div>`:''}

    <details class="detail-block">
      <summary>Размер выплаты или принцип расчёта</summary>
      <p>${escapeHtml(m.amount_or_calc)}</p>
    </details>

    ${
      (!fromCatalog && item.missing_or_clarify.length) || m.clarifying_questions.length
        ? `<div class="detail-block">
            <h4>Что нужно уточнить</h4>
            <ul>${[...(fromCatalog?[]:item.missing_or_clarify), ...m.clarifying_questions]
              .map((q) => `<li>${escapeHtml(q)}</li>`)
              .join("")}</ul>
          </div>`
        : ""
    }

    ${
      m.exceptions.length
        ? `<div class="detail-block">
            <h4>Важные условия и исключения</h4>
            <ul>${m.exceptions.map((e) => `<li>${escapeHtml(e)}</li>`).join("")}</ul>
          </div>`
        : ""
    }

    <details class="detail-block">
      <summary>Какие документы обычно нужны</summary>
      <ul>${m.documents.map((d) => `<li>${escapeHtml(d)}</li>`).join("")}</ul>
    </details>

    <details class="detail-block">
      <summary>Как обратиться</summary>
      <ol>${m.how_to_apply.map((s) => `<li>${escapeHtml(s)}</li>`).join("")}</ol>
    </details>

    ${
      m.deadlines
        ? `<div class="detail-block"><h4>Сроки</h4><p>${escapeHtml(m.deadlines)}</p></div>`
        : ""
    }

    ${renderLegalBasis(item)}

    <div class="detail-actions">
      <a class="btn btn-primary" href="${escapeHtml(m.official_source.url)}" target="_blank" rel="noopener noreferrer" id="btn-official-link">
        Открыть официальный источник
      </a>
      <button class="btn" id="btn-toggle-error-form" aria-expanded="false" aria-controls="error-report-box">Сообщить о неточности</button>
    </div>

    <div id="error-report-box" class="error-box" style="display:none">
      <div class="form-field">
        <label for="err-reason">Что не так? (без личных данных)</label>
        <select id="err-reason">
          <option value="outdated_info">Устаревшая информация / сумма</option>
          <option value="broken_link">Не открывается ссылка</option>
          <option value="unclear_text">Непонятная формулировка</option>
          <option value="wrong_match">Мера не подходит под мою ситуацию</option>
          <option value="other">Другое</option>
        </select>
      </div>
      <button class="btn btn-sm btn-primary" id="btn-send-error">Отправить редактору</button>
      <span id="err-status" class="share-status" role="status"></span>
    </div>

    <details class="detail-block meta-disclosure"><summary>Кто и когда проверял</summary><div class="meta-footer">
      <span><strong>Источник:</strong> ${escapeHtml(m.official_source.title)}</span>
      <span><strong>Данные собраны:</strong> ${escapeHtml(m.data_collected_at)}</span>
      <span><strong>${m.is_demo?"Дата сверки командой":"Проверено экспертом"}:</strong> ${escapeHtml(m.verified_at || "не проверено")}</span>
      <span><strong>Следующая проверка:</strong> ${escapeHtml(m.next_review_at || "—")}</span>
      <span><strong>Редактор:</strong> ${escapeHtml(m.editor)} (v${m.version})</span>
    </div></details>
  `;

  byId("detail-pocket").onclick=()=>openPocket(m);
  byId("instruction")?.addEventListener("click",()=>trackEvent("instruction_clicked",m.id));
  byId("detail-body").querySelectorAll(".legal-basis a").forEach(a=>a.addEventListener("click",()=>trackEvent("instruction_clicked",m.id)));
  document.getElementById("btn-official-link").addEventListener("click", () => {
    trackEvent("instruction_clicked", m.id);
  });

  document.getElementById("btn-toggle-error-form").addEventListener("click", () => {
    const el = document.getElementById("error-report-box");
    el.style.display = el.style.display === "none" ? "block" : "none";
    byId("btn-toggle-error-form").setAttribute("aria-expanded",String(el.style.display === "block"));
    if(el.style.display === "block") byId("err-reason").focus();
  });

  document.getElementById("btn-send-error").addEventListener("click", async () => {
    const reason = document.getElementById("err-reason").value;
    const button = byId("btn-send-error"), status = byId("err-status");
    button.disabled = true;
    try {
      const response = await fetch("/api/feedback/error", {
        method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({card_id:m.id,reason})
      });
      if(!response.ok) throw Error();
      status.textContent = "Спасибо! Сообщение передано редактору.";
    } catch {
      status.textContent = "Не удалось передать сообщение. Попробуйте ещё раз.";
      button.disabled = false;
    }
  });

  document.getElementById("modal-detail").classList.add("open");
}

// --- Demo Presets ---
function applyPreset(data) {
  closeDialogs();
  selectTab("chat");
  survey = { ...DEFAULT_SURVEY, ...data };
  planState = { done: {}, docs: {} };
  saveSurvey();
  savePlanState();
  if (location.hash) history.replaceState(null, "", location.pathname);
  sharedNotice = false;
  showPlan();
}

const PRESETS = {
  "preset-artem": {
    region: "Смоленская область",
    registration_region: "Смоленская область",
    age: 19,
    status: "grad_orphan",
    study_status: "full_time_budget",
    employment_status: "employed",
    housing_status: "no_housing",
  },
  "preset-maria": {
    region: "Москва",
    registration_region: "Смоленская область",
    age: 21,
    status: "unknown",
    study_status: "not_studying",
    employment_status: "seeking_first_job",
    housing_status: "renting",
  },
  "preset-daniil": {
    region: "Новосибирская область",
    registration_region: "Новосибирская область",
    age: 20,
    status: "orphan",
    study_status: "full_time_budget",
    employment_status: "skip",
    housing_status: "no_housing",
  },
  "preset-conflict": {
    region: "Смоленская область",
    registration_region: "Смоленская область",
    age: 20,
    status: "orphan",
    study_status: "full_time_budget",
    employment_status: "seeking_first_job",
    housing_status: "no_housing",
  },
};

Object.entries(PRESETS).forEach(([id, data]) => {
  document.getElementById(id).addEventListener("click", () => applyPreset(data));
});

document.getElementById("btn-reset-chat").addEventListener("click", resetSurvey);

// --- Editor Cabinet ---
let staffRole = "";
let staffHidden = new Set();
const staffStatuses = {draft: "Черновик", archived: "Снята", published: "Опубликована"};
function staffDate(raw) {
  return raw ? raw.slice(0,10).split("-").reverse().join(".") : "—";
}
async function editorFetch(url, options = {}) {
  const headers = { ...(options.headers || {}), "X-Editor-Token": editorPin };
  try {
    return await fetch(url, { ...options, headers });
  } catch {
    return Response.json({detail:"Нет связи с сервером. Проверьте подключение и повторите попытку."}, {status:503});
  }
}

document.getElementById("btn-editor-login").addEventListener("click", async () => {
  editorPin = document.getElementById("editor-pin-input").value.trim();
  const button = byId("btn-editor-login");
  button.disabled = true;
  button.textContent = "Проверяем доступ…";
  const res = await editorFetch("/api/editor/measures");
  button.disabled = false;
  button.innerHTML = "Войти в кабинет " + icon("arrow");
  const errEl = document.getElementById("editor-login-error");
  if (!res?.ok) {
    errEl.textContent = res.status >= 500 ? "Не удалось связаться с сервером." : res.status===429 ? "Слишком много попыток. Попробуйте позже." : "Проверьте токен доступа.";
    errEl.style.display = "block";
    editorPin = "";
    return;
  }
  errEl.style.display = "none";
  byId("editor-pin-input").value="";
  document.getElementById("editor-lock").style.display = "none";
  document.getElementById("editor-workspace").style.display = "block";
  const data = await res.json();
  editorItems = data.items;
  await loadReviewQueue();
  renderEditorTable();
});

async function loadReviewQueue() {
  const [res, profile] = await Promise.all([editorFetch("/api/editor/review-queue"), editorFetch("/api/editor/me")]);
  if (!res.ok || !profile.ok) {
    byId("legal-sync-status").textContent = "Не удалось обновить очередь. Перейдите в кабинет ещё раз.";
    return;
  }
  const data = await res.json();
  const me = await profile.json();
  staffHidden = new Set(data.items.filter(item => item.hidden_from_users).map(item => item.id));
  staffRole = me.role;
  const reviewer = staffRole !== "editor";
  if(document.querySelector(".pilot-quality").open) loadPilotQuality();
  byId("btn-reset-db").hidden = !demoMode || staffRole !== "admin";
  const roleName = { editor: "редактор", reviewer: "проверяющий (юрист)", admin: "администратор" }[me.role];
  const sync = data.legal_sync;
  const syncText = {
    fresh: `последняя сверка: ${sync.last_success_at ? sync.last_success_at.slice(0, 16).replace("T", " ") : ""} UTC`,
    stale: `сверка устарела (${sync.age_days} дн.) — запустите заново`,
    never_synced: "сверка ещё не запускалась",
    not_required: "нет карточек с привязкой к законам",
  }[sync.status];
  byId("staff-identity").textContent = me.name.toLowerCase() === roleName ? me.name : `${me.name}, ${roleName}`;
  byId("legal-sync-status").textContent = syncText.charAt(0).toUpperCase()+syncText.slice(1);
  byId("queue-count").textContent = data.items.length + data.open_reports.length;
  const el = document.getElementById("review-queue");
  const reportsHtml = data.open_reports.length
    ? `<div class="queue-reports"><strong>Сообщения пользователей о неточностях</strong>${data.open_reports
        .map(
          (r) => `<div class="test-row"><div>${escapeHtml(r.card_id)} — ${escapeHtml(r.reason)}${r.comment ? `: ${escapeHtml(r.comment)}` : ""} <button class="btn btn-sm" data-resolve-report="${r.id}">Разобрано</button></div></div>`
        )
        .join("")}</div>`
    : "";
  if (!data.items.length) {
    el.innerHTML = "Нет карточек, требующих проверки." + reportsHtml;
    return;
  }
  el.innerHTML = reportsHtml + data.items
    .map(
      (i) => `
      <div class="test-row"><div>
        <strong>${escapeHtml(i.title)}</strong>${i.hidden_from_users ? ' <span class="badge badge-danger">Скрыта</span>' : ""}
        ${i.reasons.map((r) => `<div>— ${escapeHtml(r.text)}</div>`).join("")}
        ${i.reasons.some((r) => r.code === "law_changed") ? `<button class="btn btn-sm" data-legal-diff="${escapeHtml(i.id)}">Что изменилось</button> ${reviewer ? `<button class="btn btn-sm btn-primary" data-legal-ack="${escapeHtml(i.id)}" data-version="${i.version}">Проверено, карточка верна</button>` : ""}<div data-diff-for="${escapeHtml(i.id)}"></div>` : ""}
        ${reviewer && i.reasons.some((r) => r.code === "awaiting_approval" || r.code === "needs_expert") && !i.reasons.some((r) => r.code === "law_changed") ? `<button class="btn btn-sm btn-primary" data-approve="${escapeHtml(i.id)}" data-pilot="${Boolean(data.pilot_only)}" data-version="${i.version}" data-publish="${i.reasons.some((r) => r.code === "awaiting_approval")}">${data.pilot_only?"Допустить к пилоту":"Подтвердить по первоисточнику"}${i.reasons.some((r) => r.code === "awaiting_approval") ? " и опубликовать" : ""}</button>` : ""}
      </div>
      <button class="btn btn-sm" data-review-edit="${escapeHtml(i.id)}">Проверить</button></div>`
    )
    .join("");
}

document.getElementById("review-queue").addEventListener("click", async (e) => {
  const edit = e.target.closest("[data-review-edit]");
  if (edit) return handleEditorAction("edit", edit.dataset.reviewEdit);
  const diffBtn = e.target.closest("[data-legal-diff]");
  const ackBtn = e.target.closest("[data-legal-ack]");
  if (diffBtn) {
    const id = diffBtn.dataset.legalDiff;
    const res = await editorFetch(`/api/editor/measures/${id}/legal-diff`);
    const data = await res.json();
    if (!res.ok) return alert(data.detail || "Не удалось загрузить изменения");
    document.querySelector(`[data-diff-for="${id}"]`).innerHTML = data.refs
      .filter((r) => r.changed)
      .map(
        (r) => `<div style="margin-top:6px"><a href="${escapeHtml(r.url)}" target="_blank" rel="noopener">${escapeHtml(r.act_title)}${r.article === "*" ? " — новые законы об изменениях" : ", статья " + escapeHtml(r.article)}</a>
          (было: ${escapeHtml(r.checked_edition || "—")}, стало: ${escapeHtml(r.current_edition || "—")})
          <pre style="white-space:pre-wrap;font-size:13px">${r.diff.map(escapeHtml).join("\n") || "Откройте закон по ссылке и сравните текст статьи."}</pre></div>`
      )
      .join("");
  }
  const resolveBtn = e.target.closest("[data-resolve-report]");
  if (resolveBtn) {
    const res = await editorFetch(`/api/editor/reports/${resolveBtn.dataset.resolveReport}/resolve`, { method: "POST" });
    if (!res.ok) alert((await res.json()).detail);
    await loadReviewQueue();
  }
  const approveBtn = e.target.closest("[data-approve]");
  if (approveBtn) {
    const pilot = approveBtn.dataset.pilot === "true";
    if(!confirm(pilot ? "Условия, документы и источники этой версии проверены? После допуска карточка станет доступна участникам пилота." :
      "Вы проверили условия, документы и ссылки по первоисточнику и подтверждаете эту версию?")) return;
    const res = await editorFetch(`/api/editor/measures/${approveBtn.dataset.approve}/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ for_pilot: pilot, expected_version: Number(approveBtn.dataset.version), publish: approveBtn.dataset.publish === "true" }),
    });
    if (!res.ok) alert((await res.json()).detail);
    await loadEditorMeasures();
  }
  if (ackBtn) {
    const res = await editorFetch(`/api/editor/measures/${ackBtn.dataset.legalAck}/legal-ack`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ expected_version: Number(ackBtn.dataset.version) }),
    });
    if (!res.ok) alert((await res.json()).detail);
    await loadEditorMeasures();
  }
});

document.getElementById("btn-legal-sync").addEventListener("click", async (e) => {
  e.target.disabled = true;
  e.target.textContent = "Сверяем…";
  const res = await editorFetch("/api/editor/legal/sync", { method: "POST" });
  const data = await res.json();
  e.target.disabled = false;
  e.target.textContent = "Сверить с законами";
  if (!res.ok) return alert(data.detail || "Не удалось сверить данные.");
  const errors = Object.keys(data.errors || {});
  alert(
    errors.length
      ? `Не удалось получить: ${errors.join(", ")}. Карточки не изменены, попробуйте позже.`
      : `Сверка завершена. Снято с показа карточек: ${data.held.length}.`
  );
  await loadEditorMeasures();
});

async function loadEditorMeasures() {
  const res = await editorFetch("/api/editor/measures");
  if (res.ok) {
    const data = await res.json();
    editorItems = data.items;
    await loadReviewQueue();
    renderEditorTable();
  } else {
    byId("editor-count").textContent = "Не удалось обновить карточки. Проверьте подключение.";
  }
}

document.querySelector(".queue-open").onclick = e => {
  const panel = byId("review-queue");
  panel.hidden = !panel.hidden;
  e.currentTarget.setAttribute("aria-expanded", String(!panel.hidden));
};
byId("editor-search").oninput = renderEditorTable;
byId("editor-clear").onclick = () => {
  editorFilter = "all";
  byId("editor-search").value = "";
  byId("editor-search").focus();
  renderEditorTable();
};

document.getElementById("editor-filters").addEventListener("click", (e) => {
  const btn = e.target.closest("[data-filter]");
  if (!btn) return;
  editorFilter = btn.dataset.filter;
  renderEditorTable();
});

function renderEditorTable() {
  const tbody = byId("editor-tbody");
  const normalize = value => value.toLowerCase().replaceAll("ё", "е");
  const query = normalize(byId("editor-search").value.trim()).split(/\s+/);
  const searched = editorItems.filter(item => {
    const text = normalize([item.title, item.category, item.id, item.editor, ...item.regions,
      item.scope === "federal" ? "Вся Россия" : "", formatLegalRefs(item.legal_refs)].join(" "));
    return query.every(word => text.includes(word));
  });
  const statusOf = item => {
    if (item.status !== "published") return item.status;
    if (item.is_expired) return "expired";
    if (item.needs_approval || item.legal_state !== "ok" || staffHidden.has(item.id)) return "held";
    return "published";
  };
  const matches = (item, status) => status === "all" || statusOf(item) === status;
  for (const button of byId("editor-filters").children) {
    const status = button.dataset.filter;
    button.setAttribute("aria-pressed", String(status === editorFilter));
    const count = searched.filter(m => matches(m, status)).length;
    button.querySelector("span").textContent = count;
    if (status === "held") button.hidden = !count && editorFilter !== status;
  }
  const filtered = searched.filter(m => matches(m, editorFilter));
  byId("editor-count").textContent = `Показано ${filtered.length} из ${editorItems.length}`;
  byId("editor-empty").hidden = filtered.length !== 0;

  tbody.innerHTML = filtered
    .map((m) => {
      let statusBadge = `<span class="badge badge-match">Опубликовано</span>`;
      if (m.status === "draft") statusBadge = `<span class="badge badge-demo">Черновик</span>`;
      if (m.status === "archived") statusBadge = `<span class="badge badge-demo">Снято</span>`;
      if (statusOf(m) === "held") statusBadge = '<span class="badge badge-clarify">Скрыта до проверки</span>';
      if (m.status === "published" && m.is_expired)
        statusBadge = `<span class="badge badge-danger">Просрочена (скрыта)</span>`;

      return `
        <tr>
          <td>
            <div class="staff-category">${escapeHtml(m.category)}</div>
            <strong>${escapeHtml(m.title)}</strong>
            <div class="cell-sub">${escapeHtml(m.id)} / версия ${m.version}</div>
          </td>
          <td data-label="Регион">${m.scope === "federal" ? "Вся Россия" : escapeHtml(m.regions.join(", "))}</td>
          <td>
            ${statusBadge}
            <div class="cell-sub">
              ${m.is_demo?"Демопроверка":"Проверено"} ${staffDate(m.verified_at)}<br/>
              Следующая ${staffDate(m.next_review_at)}
            </div>
          </td>
          <td>
            <div class="staff-tools">
              <button class="btn btn-sm" data-act="edit" data-id="${escapeHtml(m.id)}">Править</button>
              ${
                m.status !== "published"
                  ? `<button class="btn btn-sm btn-success" data-act="publish" data-id="${escapeHtml(m.id)}">Опубликовать</button>`
                  : `<button class="btn btn-sm btn-danger" data-act="archive" data-id="${escapeHtml(m.id)}">Снять</button>`
              }
              ${
                m.is_expired
                  ? `<button class="btn btn-sm btn-primary" data-act="renew" data-id="${escapeHtml(m.id)}">Продлить</button>`
                  : ""
              }
              <button class="btn btn-sm" data-act="history" data-id="${escapeHtml(m.id)}">Версии</button>
            </div>
          </td>
        </tr>
      `;
    })
    .join("");

  tbody.querySelectorAll("[data-act]").forEach((btn) => {
    btn.addEventListener("click", () => handleEditorAction(btn.dataset.act, btn.dataset.id));
  });
}

async function handleEditorAction(action, id) {
  const item = editorItems.find((x) => x.id === id);
  if (!item) return;

  if (action === "publish" || action === "archive") {
    const res = await editorFetch(`/api/editor/measures/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ expected_version:item.version, status: action === "publish" ? "published" : "archived" }),
    });
    if (!res.ok) {
      const err = await res.json();
      alert(err.detail || "Ошибка обновления");
      return;
    }
    await loadEditorMeasures();
    if (lastEval) evaluateSurvey(true);
    return;
  }

  if (action === "renew") {
    openEditorForm("edit",item);
    requestAnimationFrame(() => byId("ef-next-review").focus());
    return;
  }

  if (action === "edit") {
    openEditorForm("edit", item);
    return;
  }

  if (action === "history") {
    const res = await editorFetch(`/api/editor/measures/${id}/history`);
    const data = await res.json();
    if (!res.ok) return alert(data.detail || "История пока недоступна.");
    byId("history-title").textContent = item.title;
    document.getElementById("history-body").innerHTML = data.history
      .slice()
      .reverse()
      .map(
        (h, index, list) => `
          <div class="test-row">
            <div>
              <strong>Версия ${h.version}</strong> ${escapeHtml(h.note)}
              <div>${escapeHtml(h.snapshot.title)} / ${staffStatuses[h.snapshot.status]}</div>
              ${staffChanges(h.snapshot, list[index+1]?.snapshot)}
              <div class="cell-sub">${escapeHtml(h.editor)}, ${staffDate(h.saved_at)} в ${escapeHtml(h.saved_at.slice(11,16))}</div>
            </div>
            ${h.version === item.version ? '<span class="badge badge-match">Текущая</span>' :
              staffRole === "editor" ? "" : `<button class="btn btn-sm" data-rollback="${h.version}">Вернуть</button>`}
          </div>
        `
      )
      .join("");
    document.querySelectorAll("[data-rollback]").forEach((b) => {
      b.addEventListener("click", async () => {
        const restored=await editorFetch(`/api/editor/measures/${id}/rollback/${b.dataset.rollback}`, { method: "POST" });
        if (!restored.ok) return alert((await restored.json()).detail);
        document.getElementById("modal-history").classList.remove("open");
        await loadEditorMeasures();
        if (lastEval) evaluateSurvey(true);
      });
    });
    document.getElementById("modal-history").classList.add("open");
  }
}

function staffChanges(snapshot, before) {
  if (!before) return "";
  const fields = {title:"Название", status:"Статус", category:"Категория", regions:"Регионы", rules:"Условия",
    amount_or_calc:"Расчёт", legal_refs:"Закон", next_review_at:"Срок проверки", where_to_apply:"Ведомство",
    documents:"Документы", how_to_apply:"Порядок обращения", short_description:"Описание", official_source:"Источник"};
  const changes = Object.keys(fields).filter(key => JSON.stringify(snapshot[key]) !== JSON.stringify(before[key]));
  return changes.length ? `<div class="staff-diff">${changes.map(key => `<span>${fields[key]}</span>`).join("")}</div>` : "";
}

function openEditorForm(mode, item = null) {
  document.getElementById("ef-mode").value = mode;
  document.getElementById("editor-form-title").textContent =
    mode === "create" ? "Новая карточка меры" : `Правка карточки / ${item.id}`;
  document.getElementById("ef-id").value = item ? item.id : "";
  document.getElementById("ef-id").disabled = mode === "edit";
  document.getElementById("ef-category").value = item ? item.category : "Учёба";
  document.getElementById("ef-title").value = item ? item.title : "";
  document.getElementById("ef-scope").value = item ? item.scope : "regional";
  document.getElementById("ef-regions").value = item ? item.regions.join(", ") : "Смоленская область";
  document.getElementById("ef-desc").value = item ? item.short_description : "";
  document.getElementById("ef-amount").value = item ? item.amount_or_calc : "";
  document.getElementById("ef-source-title").value = item ? item.official_source.title : "";
  document.getElementById("ef-source-url").value = item ? item.official_source.url : "https://";
  const refsField = document.getElementById("ef-legal-refs");
  refsField.value = refsField.dataset.initial = formatLegalRefs(item ? item.legal_refs : []);
  document.getElementById("ef-verified").value = item ? item.verified_at || "" : demoMode ? localDate(new Date()) : "";
  document.getElementById("ef-next-review").value = item ? item.next_review_at || "" : "";
  document.getElementById("ef-editor").value = item ? item.editor : "";
  document.getElementById("ef-status").value = item ? item.status : "draft";
  editorFields(item);
  document.getElementById("ef-error").style.display = "none";
  document.getElementById("modal-editor-form").classList.add("open");
}

document.getElementById("btn-new-card").addEventListener("click", () => openEditorForm("create"));

document.getElementById("btn-reset-db").addEventListener("click", async () => {
  if (!confirm("Заменить все изменения в демобазе исходными карточками?")) return;
  const res = await editorFetch("/api/editor/reset", { method: "POST" });
  if(!res.ok) return alert("Не удалось восстановить демобазу.");
  await loadEditorMeasures();
  if (lastEval) evaluateSurvey(true);
});

document.getElementById("editor-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const mode = document.getElementById("ef-mode").value;
  const id = document.getElementById("ef-id").value.trim();
  const regions = document
    .getElementById("ef-regions")
    .value.split(",")
    .map((s) => s.trim())
    .filter(Boolean);

  const body = {
    ...readEditorFields(),
    title: document.getElementById("ef-title").value.trim(),
    category: document.getElementById("ef-category").value,
    scope: document.getElementById("ef-scope").value,
    regions,
    short_description: document.getElementById("ef-desc").value.trim(),
    amount_or_calc: document.getElementById("ef-amount").value.trim(),
    official_source: {
      title: document.getElementById("ef-source-title").value.trim(),
      url: document.getElementById("ef-source-url").value.trim(),
    },
    verified_at: document.getElementById("ef-verified").value || null,
    next_review_at: document.getElementById("ef-next-review").value || null,
    editor: document.getElementById("ef-editor").value.trim(),
    status: document.getElementById("ef-status").value,
  };

  // Привязки отправляем, только если их правили: иначе сохранение даты проверки
  // выглядело бы как изменение содержания карточки.
  const refsField = document.getElementById("ef-legal-refs");
  if (mode === "create" || refsField.value.trim() !== refsField.dataset.initial) {
    body.legal_refs = parseLegalRefs(refsField.value);
  }

  const save = byId("editor-form").querySelector('button[type=submit]');
  if (save.disabled) return;
  save.disabled = true;
  save.textContent = "Сохраняем…";
  let res;
  if (mode === "create") {
    res = await editorFetch("/api/editor/measures", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        id,
        ...body,
        is_demo: true,
      }),
    });
  } else {
    res = await editorFetch(`/api/editor/measures/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  }

  save.disabled = false;
  save.textContent = "Сохранить";
  const errEl = document.getElementById("ef-error");
  if (!res.ok) {
    const err = await res.json();
    errEl.textContent = Array.isArray(err.detail) ? err.detail.map(d=>d.msg).join(" · ") : err.detail || "Ошибка сохранения";
    errEl.style.display = "block";
    errEl.focus();
    return;
  }
  if (mode === "create") {
    editorFilter = "all";
    byId("editor-search").value = "";
  }
  document.getElementById("modal-editor-form").classList.remove("open");
  await loadEditorMeasures();
  if (lastEval) evaluateSurvey(true);
});

// --- Analytics & Tests ---
async function loadAnalytics() {
  const res = await fetch("/api/analytics/summary").catch(()=>null);
  if (!res?.ok) {
    byId("privacy-guarantee").textContent = "Не удалось получить сводку. Обновите данные.";
    return;
  }
  const data = await res.json();
  document.getElementById("privacy-guarantee").textContent = data.privacy_guarantee;

  const counterNames = {
    session_started: "Открытий навигатора",
    survey_completed: "Расчётов анкеты",
    card_viewed: "Просмотров карточек",
    instruction_clicked: "Переходов к источнику",
    unsupported_region: "Запросов вне пилота",
    no_result: "Без результата",
    error_reported: "Сообщений об ошибке",
  };

  document.getElementById("analytics-counters").innerHTML = Object.entries(counterNames)
    .map(
      ([k, label]) => `
        <div class="stat-tile">
          <dt>${label}</dt><dd>${Number(data.counters[k] || 0).toLocaleString("ru-RU")}</dd>
        </div>
      `
    )
    .join("");
}

document.getElementById("btn-refresh-analytics").addEventListener("click", loadAnalytics);

document.getElementById("btn-run-tests").addEventListener("click", async () => {
  const btn = byId("btn-run-tests");
  btn.disabled = true;
  btn.textContent = "Проверяем…";
  const res = await fetch("/api/tests/run").catch(()=>null);
  btn.disabled = false;
  btn.textContent = "Запустить снова";
  if (!res?.ok) {
    byId("tests-summary").textContent = "Не удалось запустить тесты. Повторите попытку.";
    byId("tests-list").replaceChildren();
    return;
  }
  const data = await res.json();
  document.getElementById("tests-summary").innerHTML = `
    <div class="alert ${data.all_passed ? "alert-info" : "alert-danger"}">
      <strong>Пройдено ${data.passed} из ${data.total}</strong> (${data.all_passed ? "все эталонные сценарии совпали" : "есть ошибки"})
    </div>
  `;
  document.getElementById("tests-list").innerHTML = data.results
    .map(
      (r) => `
        <div class="test-row">
          <div>
            <strong>${escapeHtml(r.code)}: ${escapeHtml(r.name)}</strong>
            <div class="cell-sub">${escapeHtml(r.detail)}</div>
          </div>
          <span class="badge ${r.passed ? "badge-match" : "badge-danger"}">${r.passed ? "Пройден" : "Ошибка"}</span>
        </div>
      `
    )
    .join("");
});

window.addEventListener("beforeprint", () => {
  navRoot().querySelectorAll(".dl-notes").forEach((d) => (d.open = true));
});

// Init
trackEvent("session_started");
const sharedSurvey = readSharedSurvey();
if (sharedSurvey) {
  survey = sharedSurvey;
  planState = {done:{},docs:{},finished:true};
  savePlanState();
  saveSurvey();
  sharedNotice = true;
  // Убираем ответы из адреса: иначе перезагрузка сотрёт правки, сделанные после открытия ссылки
  history.replaceState(null, "", location.pathname + location.search);
}
if (surveyComplete()) {
  showPlan();
} else {
  render();
}
