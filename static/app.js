const SESSION_KEY = "dn_navigator_survey_v1";
const PLAN_KEY = "dn_navigator_plan_v1";

const DEFAULT_SURVEY = {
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
  sessionStorage.setItem(SESSION_KEY, JSON.stringify(survey));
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
document.querySelectorAll(".nav-tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".nav-tab").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(`tab-${btn.dataset.tab}`).classList.add("active");
    if (btn.dataset.tab === "analytics") {
      loadAnalytics();
    }
    if (btn.dataset.tab === "editor" && editorPin) {
      loadEditorMeasures();
    }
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
    key: "registration_region",
    short: "Прописка",
    question: "Где у вас постоянная регистрация (прописка)?",
    why: "Жильё и помощь центра занятости оформляют по месту прописки, а не там, где вы живёте.",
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
    why: "Почти все меры в навигаторе положены именно при таком статусе.",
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
      "«Очно» — вы ходите на занятия в будни. «На бюджете» — за учёбу не платите ни вы, ни кто-то за вас. Если учитесь заочно, по вечерам или платно — выберите второй вариант.",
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
    why: "Нужно, чтобы проверить пособие для тех, кто ищет работу впервые, и условия выплаты на жильё.",
    explain:
      "«Официально» — по трудовому договору или как самозанятый. Подработка во время учёбы и практика не считаются: если кроме них работы не было, выберите «Ищу первую работу».",
    options: [
      ["seeking_first_job", "Ищу первую работу", "официально ещё не работал(а)"],
      ["unemployed", "Ищу работу, раньше уже работал(а) официально"],
      ["employed", "Работаю официально или самозанятый(ая)"],
    ],
  },
  {
    key: "housing_status",
    short: "Жильё",
    question: "Как у вас с жильём?",
    why: "Нужно, чтобы проверить право на жильё от государства.",
    explain:
      "«Своё жильё» — квартира или дом в собственности либо по договору социального найма. «Закреплённое» — жильё, которое сохранили за вами, пока вы были в детском доме. Общежитие и съёмная квартира своим жильём не считаются.",
    options: [
      ["no_housing", "Своего жилья нет", "живу в общежитии, у знакомых или родственников"],
      ["renting", "Снимаю жильё"],
      ["unsuitable_housing", "Жильё есть, но жить в нём нельзя", "аварийное, тесное или там живут лишённые прав родители"],
      ["has_housing", "Есть своё жильё, в нём можно жить"],
    ],
  },
];

let view = "intro"; // intro | question | plan
let editing = false; // вопрос открыт из плана: после ответа возвращаемся к плану
let explainOpen = false;
let sharedNotice = false;
let openStep = null;
let planState = loadPlanState();

function loadPlanState() {
  try {
    return { done: {}, docs: {}, ...JSON.parse(sessionStorage.getItem(PLAN_KEY) || "{}") };
  } catch {
    return { done: {}, docs: {} };
  }
}

function savePlanState() {
  sessionStorage.setItem(PLAN_KEY, JSON.stringify(planState));
}

function isAnswered(key) {
  return survey[key] !== null && survey[key] !== undefined;
}

function isSoft(key) {
  return !isAnswered(key) || SOFT_VALUES.includes(survey[key]);
}

function surveyComplete() {
  return STEPS.every((s) => isAnswered(s.key));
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

// --- Оформление: движение и слоты под фотографии ---
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
let lastStepShown = null;
let planFresh = false;
let picking = false;

// Направление перехода между экранами опросника: вперёд — страница приходит справа, назад — слева.
function setEnter(dir) {
  const root = navRoot();
  root.dataset.enter = "";
  void root.offsetWidth; // перезапуск анимации при повторном рендере
  root.dataset.enter = dir;
}

// Фотографии лежат в static/img/. Пока файла нет в списке photos.json, слот рисует заглушку из CSS
// и ничего не запрашивает — без битых картинок и ошибок в консоли.
let photosReady = [];
const photosLoaded = fetch("/static/img/photos.json")
  .then((r) => (r.ok ? r.json() : { ready: [] }))
  .then((d) => {
    photosReady = Array.isArray(d.ready) ? d.ready : [];
    mountPhotos();
  })
  .catch(() => {});

function mountPhotos() {
  document.querySelectorAll("[data-photo]").forEach((slot) => {
    const file = `${slot.dataset.photo}.jpg`;
    if (!photosReady.includes(file) || slot.querySelector("img")) return;
    const img = new Image();
    img.alt = "";
    img.decoding = "async";
    img.onload = () => slot.classList.add("has-photo");
    img.onerror = () => img.remove();
    img.src = `/static/img/${file}`;
    slot.appendChild(img);
  });
}

function goTo(nextView, { scroll = true } = {}) {
  const prevView = view;
  view = nextView;
  explainOpen = false;
  render();
  if (nextView === "question") {
    const back = prevView === "question" && lastStepShown !== null && currentStep < lastStepShown;
    setEnter(back ? "back" : "fwd");
    lastStepShown = currentStep;
  } else {
    setEnter(nextView === "intro" && prevView !== "intro" ? "back" : "fwd");
    lastStepShown = null;
  }
  // Фокус идёт на заголовок нового экрана, чтобы с клавиатуры и в программе чтения было ясно, что страница сменилась
  const heading = navRoot().querySelector("h1, h2");
  if (heading) {
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
  }
  if (scroll) window.scrollTo({ top: 0 });
}

function renderIntro() {
  const started = STEPS.some((s) => isAnswered(s.key));
  // Заголовок набирается по словам: на первом экране они поднимаются строка за строкой.
  const title = "Какая поддержка вам положена и с чего начать"
    .split(" ")
    .map((w, i) => `<span class="w" style="--i:${i}"><span>${w}</span></span>`)
    .join(" ");
  navRoot().innerHTML = `
    <div class="intro">
      <div class="intro-text">
        <h1 class="intro-title">${title}</h1>
        <p class="intro-lead">
          ${STEPS.length} коротких вопросов. В конце — личный план: куда идти, что взять с собой и какие сроки нельзя пропустить.
        </p>
        <div class="intro-cta">
          <button class="btn btn-primary btn-lg" data-action="start">${started ? "Продолжить" : "Начать"}</button>
          <p class="intro-time">Займёт около двух минут</p>
        </div>
      </div>
      <div class="intro-art" aria-hidden="true">
        <div class="photo photo-hero" data-photo="hero"></div>
        <div class="photo photo-hands" data-photo="hands"></div>
      </div>
      <ul class="promise-list">
        <li><strong>Без регистрации</strong><span>Не нужны имя, паспорт, СНИЛС и Госуслуги.</span></li>
        <li><strong>Ответы остаются у вас</strong><span>Они хранятся только в этой вкладке и пропадут, когда вы её закроете.</span></li>
        <li><strong>Можно не знать</strong><span>В каждом вопросе есть «Не знаю» и «Не хочу отвечать».</span></li>
      </ul>
      <div class="photo photo-city" data-photo="city" aria-hidden="true"></div>
      <p class="intro-note">
        Навигатор не назначает выплаты и ничего не обещает. Он объясняет, что стоит проверить и куда обратиться.
        Решение принимают государственные органы.
      </p>
    </div>
  `;
  mountPhotos();
}

function renderQuestion() {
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
          .map((a) => `<button class="opt opt-age${value === a ? " selected" : ""}" data-age="${a}">${a}</button>`)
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
          <button class="opt${value === val ? " selected" : ""}" data-val="${escapeHtml(val)}">
            <span class="opt-label">${escapeHtml(label)}</span>
            ${hint ? `<span class="opt-hint">${escapeHtml(hint)}</span>` : ""}
          </button>`
      )
      .join("")}</div>`;
  }

  navRoot().innerHTML = `
    <div class="q-wrap">
      <div class="q-card">
        <div class="q-progress">
          <div class="q-steps" role="progressbar" aria-label="Пройдено вопросов" aria-valuemin="0" aria-valuemax="${STEPS.length}" aria-valuenow="${currentStep}">
            ${STEPS.map((_, i) => `<span class="${i < currentStep ? "is-done" : i === currentStep ? "is-current" : ""}"></span>`).join("")}
          </div>
          <div class="q-progress-text">Вопрос ${currentStep + 1} из ${STEPS.length}${editing ? ", вы меняете ответ" : ""}</div>
        </div>
        <div class="q-folio" aria-hidden="true"><span class="q-folio-num">${currentStep + 1}</span><span class="q-folio-of">из ${STEPS.length}</span></div>
        <div class="q-body">
        <h2 class="q-title">${escapeHtml(step.question)}</h2>
        <p class="q-why">${escapeHtml(step.why)}</p>
        <button class="link-btn" data-action="explain" aria-expanded="${explainOpen}">${explainOpen ? "Скрыть пояснение" : "Что это значит?"}</button>
        ${explainOpen ? `<div class="q-explain">${escapeHtml(step.explain)}</div>` : ""}
        ${answers}
        <div class="soft-row">
          <button class="opt opt-soft${value === "unknown" ? " selected" : ""}" data-val="unknown">${escapeHtml(soft.unknown || "Не знаю")}</button>
          <button class="opt opt-soft${value === "skip" ? " selected" : ""}" data-val="skip">Не хочу отвечать</button>
        </div>
        <div class="q-nav">
          <button class="btn" data-action="back">${editing ? "Вернуться к плану" : "Назад"}</button>
          ${!editing && isAnswered(step.key) ? `<button class="btn" data-action="next">Дальше</button>` : ""}
        </div>
        </div>
      </div>
      <p class="q-privacy">Ответы хранятся только в этой вкладке браузера.</p>
    </div>
  `;
}

function applyAnswer(key, value) {
  const changed = survey[key] !== value;
  const wasAnswered = isAnswered(key);
  survey[key] = value;
  saveSurvey();
  if (changed && wasAnswered) trackEvent("answer_changed");

  if (editing) {
    // После смены региона переспрашиваем прописку; прежний ответ остаётся, пока его не заменят.
    if (key === "region" && changed) {
      currentStep = STEPS.findIndex((s) => s.key === "registration_region");
      goTo("question");
      return;
    }
    showPlan();
    return;
  }
  if (currentStep < STEPS.length - 1) {
    currentStep += 1;
    goTo("question");
  } else {
    showPlan();
  }
}

function showPlan() {
  editing = false;
  openStep = null;
  view = "plan";
  explainOpen = false;
  planFresh = true;
  lastStepShown = null;
  navRoot().dataset.enter = "";
  navRoot().innerHTML = `<div class="q-wrap"><div class="plan-loading" role="status">Составляем план…</div></div>`;
  window.scrollTo({ top: 0 });
  evaluateSurvey();
}

function editAnswer(key) {
  currentStep = Math.max(0, STEPS.findIndex((s) => s.key === key));
  editing = true;
  goTo("question");
}

async function evaluateSurvey() {
  const soft = (v) => (v === null || v === undefined ? null : v);
  const payload = {
    region: soft(survey.region),
    registration_region: soft(survey.registration_region),
    age: typeof survey.age === "number" ? survey.age : null,
    status: soft(survey.status),
    study_status: soft(survey.study_status),
    employment_status: soft(survey.employment_status),
    housing_status: soft(survey.housing_status),
    birth_month: typeof survey.birth_month === "number" ? survey.birth_month : null,
  };
  try {
    const res = await fetch("/api/evaluate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(String(res.status));
    lastEval = await res.json();
  } catch {
    if (view === "plan") {
      navRoot().innerHTML = `
        <div class="q-wrap"><div class="q-card">
          <div class="alert alert-danger">Не получилось составить план: нет связи с сервисом. Ваши ответы сохранены в этой вкладке.</div>
          <button class="btn btn-primary" data-action="retry">Попробовать ещё раз</button>
        </div></div>`;
    }
    return;
  }
  if (view === "plan") renderPlan();
}

function renderResults() {
  if (view === "plan") renderPlan();
}

// --- Личный план ---
function allItems(data) {
  return [...data.matched, ...data.needs_clarification];
}

function stepDone(step) {
  return Boolean(planState.done[step.where]);
}

function firstSoftStep() {
  return STEPS.find((s) => isSoft(s.key));
}

function stepClarify(step) {
  const seen = [];
  step.items.forEach((it) => it.clarify.forEach((c) => !seen.includes(c) && seen.push(c)));
  return seen;
}

function phraseFor(step) {
  const topics = step.items.map((it) => `«${it.title}»`).join(", ");
  return `Здравствуйте. Я хочу узнать, могу ли я получить: ${topics}. Подскажите, пожалуйста, какие документы нужны и как подать заявление.`;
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
          <label for="birth-month">Посчитать точнее? Укажите только месяц рождения — без дня и года.</label>
          <select id="birth-month">
            <option value="">Не указывать</option>
            ${MONTHS.map((m, i) => `<option value="${i + 1}"${survey.birth_month === i + 1 ? " selected" : ""}>${m}</option>`).join("")}
          </select>
        </div>`
      : "";

  return `
    <section class="plan-block plan-deadlines" id="plan-deadlines">
      <h3>Сроки, которые нельзя пропустить</h3>
      ${
        limits.length
          ? `<ul class="dl-list">${groupRows(limits)}</ul>`
          : `<p class="muted-text">${typeof survey.age === "number" ? "По вашим ответам мер, которые скоро закончатся из-за возраста, нет." : "Возраст не указан, поэтому сроки по возрасту не посчитаны."}</p>`
      }
      ${monthPicker}
      ${
        starts.length
          ? `<h4>Что стоит проверить позже</h4><ul class="dl-list">${groupRows(starts)}</ul>`
          : ""
      }
      ${
        cardNotes.length
          ? `<details class="dl-notes"><summary>Что сказано о сроках в карточках мер (${cardNotes.length})</summary>
              <ul>${cardNotes
                .map((it) => `<li><strong>${escapeHtml(it.title)}.</strong> ${escapeHtml(it.deadline_note)}</li>`)
                .join("")}</ul></details>`
          : ""
      }
    </section>`;
}

function renderStep(step, idx, isFirstTodo) {
  const done = stepDone(step);
  const open = openStep === idx || (openStep === null && isFirstTodo);
  const clarify = stepClarify(step);
  const regNotes = [...new Set(step.items.map((it) => it.registration_note).filter(Boolean))];
  return `
    <li class="step${done ? " step-done" : ""}${open ? " step-open" : ""}${isFirstTodo ? " step-first" : ""}">
      <div class="step-head">
        <span class="step-num">${idx + 1}</span>
        <button class="step-toggle" data-toggle-step="${idx}" aria-expanded="${open}">
          ${isFirstTodo ? '<span class="step-flag">Сделайте первым</span>' : ""}
          <span class="step-where">${escapeHtml(step.where)}</span>
          <span class="step-meta">
            ${step.items.length} ${pluralRu(step.items.length, "мера", "меры", "мер")},
            ${step.needs_clarification ? "сначала уточните условия" : "по ответам подходит"}
          </span>
        </button>
      </div>
      <div class="step-body">
        <div class="step-section">
          <div class="step-label">С чего начать</div>
          <p>${escapeHtml(step.first_action)}</p>
        </div>
        <div class="step-section">
          <div class="step-label">О чём спросить</div>
          <ul class="ask-list">
            ${step.items
              .map(
                (it) => `
                <li>
                  <button class="link-btn" data-open-card="${escapeHtml(it.measure_id)}">${escapeHtml(it.title)}</button>
                  <span class="badge ${it.match_level === "matched" ? "badge-match" : "badge-clarify"}">${it.match_level === "matched" ? "подходит по ответам" : "нужно уточнить"}</span>
                </li>`
              )
              .join("")}
          </ul>
        </div>
        ${
          step.documents.length
            ? `<div class="step-section">
                <div class="step-label">Возьмите с собой</div>
                <ul class="check-list">
                  ${step.documents
                    .map(
                      (d) => `
                      <li><label><input type="checkbox" data-doc="${escapeHtml(d)}"${planState.docs[d] ? " checked" : ""} /> <span>${escapeHtml(d)}</span></label></li>`
                    )
                    .join("")}
                </ul>
              </div>`
            : ""
        }
        ${
          clarify.length || regNotes.length
            ? `<div class="step-section">
                <div class="step-label">Уточните на месте</div>
                <ul>${[...regNotes, ...clarify].map((c) => `<li>${escapeHtml(c)}</li>`).join("")}</ul>
              </div>`
            : ""
        }
        <div class="step-section">
          <div class="step-label">Что можно сказать</div>
          <p class="phrase">${escapeHtml(phraseFor(step))}</p>
        </div>
        <label class="done-toggle no-print"><input type="checkbox" data-done="${idx}"${done ? " checked" : ""} /> <span>Я здесь уже был(а)</span></label>
      </div>
    </li>`;
}

function renderAnswers() {
  return `
    <section class="plan-block plan-answers no-print" id="plan-answers">
      <h3>Ваши ответы</h3>
      <p class="muted-text">Можно изменить любой — план пересчитается.</p>
      <ul class="answer-list">
        ${STEPS.map(
          (s) => `
          <li>
            <div><span class="answer-q">${escapeHtml(s.short)}</span><span class="answer-a${isSoft(s.key) ? " answer-soft" : ""}">${escapeHtml(formatAnswer(s.key, survey[s.key]))}</span></div>
            <button class="link-btn" data-edit="${s.key}" aria-label="Изменить ответ: ${escapeHtml(s.short)}">Изменить</button>
          </li>`
        ).join("")}
      </ul>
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
  const softStep = firstSoftStep();
  const today = new Date().toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: "numeric" });

  let notices = "";
  if (sharedNotice) {
    notices += `<div class="alert alert-info no-print">Этот план открыт по ссылке. Ответы взяты из самой ссылки и на сервере не хранятся.</div>`;
  }
  (data.contradictions || []).forEach((c) => {
    notices += `<div class="alert alert-danger"><strong>Ответы не сходятся.</strong> ${escapeHtml(c)}
      <div class="no-print" style="margin-top:6px"><button class="link-btn" data-edit="study_status">Изменить ответ про учёбу</button> или <button class="link-btn" data-edit="employment_status">про работу</button></div></div>`;
  });
  if (data.region_notice) {
    notices += `<div class="alert ${data.supported_region ? "alert-info" : "alert-warn"}">${escapeHtml(data.region_notice)}</div>`;
  }
  if (data.age_pilot_notice) notices += `<div class="alert alert-info">${escapeHtml(data.age_pilot_notice)}</div>`;
  if (data.legal_basis_notice) notices += `<div class="alert alert-info">${escapeHtml(data.legal_basis_notice)}</div>`;
  if (data.legal_hold_notice) notices += `<div class="alert alert-info">${escapeHtml(data.legal_hold_notice)}</div>`;
  if (data.fallback_guidance) notices += `<div class="alert alert-warn">${escapeHtml(data.fallback_guidance)}</div>`;

  const refine =
    softStep && (plan.next_best_question || data.needs_clarification.length)
      ? `<div class="refine no-print">
          <div>
            <strong>План можно сделать точнее.</strong>
            На вопрос «${escapeHtml(softStep.question)}» пока нет ответа.
            ${softStep.key === "status" ? "Если не знаете статус — спросите в органе опеки по месту жительства." : ""}
          </div>
          <button class="btn btn-sm" data-edit="${softStep.key}">Ответить</button>
        </div>`
      : "";

  const summary = total
    ? `${steps.length} ${pluralRu(steps.length, "место", "места", "мест")}, куда стоит обратиться${
        data.matched.length
          ? `. ${data.matched.length} ${pluralRu(data.matched.length, "мера подходит", "меры подходят", "мер подходят")} по ответам`
          : ""
      }${
        data.needs_clarification.length ? `. ${data.needs_clarification.length} нужно уточнить` : ""
      }.`
    : "По вашим ответам подходящих мер в базе не нашлось.";

  const nearest = plan.deadlines.find((d) => d.kind === "age_limit");
  const nearestHtml = nearest
    ? `<button class="next-deadline next-deadline-${nearest.urgency} no-print" data-action="goto-deadlines">
        <span class="next-deadline-when">${escapeHtml(deadlineBadge(nearest))}</span>
        <span class="next-deadline-what">Ближайший срок: ${escapeHtml(nearest.title)}</span>
      </button>`
    : "";

  const a = data.audit;
  navRoot().innerHTML = `
    <div class="plan${planFresh ? " plan-enter" : ""}">
      <div class="photo photo-plan no-print" data-photo="plan" aria-hidden="true"></div>
      <div class="plan-head">
        <div class="print-only print-title">Навигатор мер поддержки · фонд «Дети наши» · ${escapeHtml(today)}</div>
        <h1>Ваш план</h1>
        <p class="plan-summary">${escapeHtml(summary)}</p>
        ${
          total
            ? `<div class="plan-actions no-print">
                <button class="btn btn-primary" data-action="print">Распечатать или сохранить PDF</button>
                <button class="btn" data-action="share-open">Показать наставнику</button>
              </div>
              <div class="share-box no-print" id="share-box" hidden>
                <p><strong>Как показать план человеку, которому вы доверяете</strong></p>
                <p class="muted-text">На сервер ничего не отправляется. В ссылке и файле — только ответы на ${STEPS.length} вопросов и сам план, без имени и документов.</p>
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
        ${nearestHtml}
      </div>

      <div class="plan-main">
        ${
          steps.length
            ? `<div class="plan-progress no-print">
                <span>Сделано ${doneCount} из ${steps.length}</span>
                <div class="progress"><div class="progress-fill" style="width:${Math.round((doneCount / steps.length) * 100)}%"></div></div>
              </div>
              <ol class="step-list">${steps.map((s, i) => renderStep(s, i, i === firstTodo)).join("")}</ol>`
            : ""
        }
        <p class="plan-disclaimer">${escapeHtml(data.disclaimer)}</p>
        ${
          data.excluded && data.excluded.length
            ? `<details class="audit-box no-print"><summary>Почему в плане нет других мер (${data.excluded.length})</summary>${data.excluded
                .map((e) => `<div style="margin-top:6px"><strong>${escapeHtml(e.title)}</strong> — ${escapeHtml(e.reason)}</div>`)
                .join("")}</details>`
            : ""
        }
        <details class="audit-box no-print">
          <summary>Как составлен план</summary>
          <div style="margin-top:6px">
            План собран по заранее записанным правилам, без нейросети. Дата проверки актуальности карточек: <strong>${escapeHtml(a.evaluation_date)}</strong>.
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
        ${total || plan.deadlines.length ? renderDeadlines(plan) : ""}
        ${renderAnswers()}
        <button class="link-btn no-print" id="btn-glossary-plan" data-action="glossary">Словарь: что значат слова из плана</button>
      </aside>
    </div>
  `;
  planFresh = false;
  mountPhotos();
}

function shareLink() {
  const answers = {};
  [...STEPS.map((s) => s.key), "birth_month"].forEach((k) => {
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
        if (Number.isInteger(v) && v >= 0 && v <= 120) clean[k] = v;
        else if (k === "age" && SOFT_VALUES.includes(v)) clean[k] = v;
      } else if (typeof v === "string" && v.length <= 80) clean[k] = v;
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
  lines.push(data.disclaimer, "");
  (data.contradictions || []).forEach((c) => lines.push(`ВНИМАНИЕ: ${c}`, ""));
  if (data.region_notice) lines.push(data.region_notice, "");
  const limits = plan.deadlines.filter((d) => d.kind === "age_limit");
  const starts = plan.deadlines.filter((d) => d.kind === "age_start");
  if (limits.length) {
    lines.push("СРОКИ, КОТОРЫЕ НЕЛЬЗЯ ПРОПУСТИТЬ");
    limits.forEach((d) => lines.push(`- ${d.title}. ${d.text}`));
    lines.push("");
  }
  plan.steps.forEach((s, i) => {
    lines.push(`ШАГ ${i + 1}. ${s.where.toUpperCase()}${s.needs_clarification ? " (сначала уточните условия)" : ""}`);
    lines.push(`С чего начать: ${s.first_action}`);
    lines.push("О чём спросить:");
    s.items.forEach((it) => {
      lines.push(`  - ${it.title} (${it.match_level === "matched" ? "подходит по ответам" : "нужно уточнить"})`);
      if (it.deadline_note) lines.push(`    Сроки: ${it.deadline_note}`);
    });
    [...new Set(s.items.map((it) => it.registration_note).filter(Boolean))].forEach((n) => lines.push(`Важно: ${n}`));
    if (s.documents.length) {
      lines.push("Возьмите с собой:");
      s.documents.forEach((d) => lines.push(`  [ ] ${d}`));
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
  lines.push("ОТВЕТЫ, ПО КОТОРЫМ СОСТАВЛЕН ПЛАН");
  STEPS.forEach((s) => lines.push(`- ${s.short}: ${formatAnswer(s.key, survey[s.key])}`));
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
  survey = { ...DEFAULT_SURVEY };
  planState = { done: {}, docs: {} };
  sessionStorage.removeItem(SESSION_KEY);
  sessionStorage.removeItem(PLAN_KEY);
  if (location.hash) history.replaceState(null, "", location.pathname);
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

  if (el.dataset.val !== undefined || el.dataset.age !== undefined) {
    if (picking) return;
    const key = el.dataset.age !== undefined ? "age" : step.key;
    const value = el.dataset.age !== undefined ? Number(el.dataset.age) : el.dataset.val;
    if (reducedMotion.matches) return applyAnswer(key, value);
    // Отметка успевает появиться, и только потом открывается следующий вопрос
    picking = true;
    navRoot().querySelectorAll(".opt.selected").forEach((o) => o.classList.remove("selected"));
    el.classList.add("selected", "is-picked");
    setTimeout(() => {
      picking = false;
      applyAnswer(key, value);
    }, 240);
    return;
  }
  if (el.dataset.edit) return editAnswer(el.dataset.edit);
  if (el.dataset.openCard) {
    const found = lastEval && allItems(lastEval).find((x) => x.measure.id === el.dataset.openCard);
    if (found) openCardModal(found);
    return;
  }
  if (el.dataset.toggleStep !== undefined) {
    const idx = Number(el.dataset.toggleStep);
    const isOpen = el.getAttribute("aria-expanded") === "true";
    openStep = isOpen ? -1 : idx;
    return renderPlan();
  }

  switch (el.dataset.action) {
    case "start":
      currentStep = Math.max(0, STEPS.findIndex((s) => !isAnswered(s.key)));
      return goTo("question");
    case "explain":
      explainOpen = !explainOpen;
      navRoot().dataset.enter = "";
      renderQuestion();
      return navRoot().querySelector('[data-action="explain"]').focus();
    case "back":
      if (editing) return showPlan();
      if (currentStep === 0) return goTo("intro");
      currentStep -= 1;
      return goTo("question");
    case "next":
      if (currentStep < STEPS.length - 1) {
        currentStep += 1;
        return goTo("question");
      }
      return showPlan();
    case "age-submit": {
      const v = parseInt(document.getElementById("age-input").value, 10);
      if (Number.isNaN(v) || v < 14 || v > 99) return document.getElementById("age-input").focus();
      return applyAnswer("age", v);
    }
    case "retry":
      return showPlan();
    case "goto-deadlines":
      document.getElementById("plan-deadlines").scrollIntoView({ block: "start", behavior: reducedMotion.matches ? "auto" : "smooth" });
      break;
    case "print":
      trackEvent("plan_printed");
      return window.print();
    case "share-open": {
      const box = document.getElementById("share-box");
      box.hidden = !box.hidden;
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
    evaluateSurvey();
  } else if (el.dataset.doc !== undefined) {
    planState.docs[el.dataset.doc] = el.checked;
    savePlanState();
    navRoot()
      .querySelectorAll("input[data-doc]")
      .forEach((box) => {
        if (box.dataset.doc === el.dataset.doc) box.checked = el.checked;
      });
  } else if (el.dataset.done !== undefined) {
    const step = lastEval.action_plan.steps[Number(el.dataset.done)];
    planState.done[step.where] = el.checked;
    savePlanState();
    if (el.checked) trackEvent("plan_step_done");
    openStep = null;
    renderPlan();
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
  return `<section class="detail-block legal-basis" aria-label="Правовое основание">
    <h4>На чём основано (официальный текст закона)</h4>
    <ul class="legal-basis-list">${(item.legal_basis || []).map(renderLegalCitation).join("")}</ul>
    <p class="legal-basis-disclaimer"><small>Ссылки и цитаты взяты из официального текста на pravo.gov.ru автоматически.
      Пересказ условий в карточке составлен редакцией и юристом не проверялся — при расхождении верен текст закона.</small></p>
  </section>`;
}

function openCardModal(item) {
  const m = item.measure;
  trackEvent("card_viewed", m.id);

  document.getElementById("detail-header").innerHTML = `
    <div>
      <div class="measure-top">
        <span class="badge ${item.match_level === "matched" ? "badge-match" : "badge-clarify"}">
          ${item.match_level === "matched" ? "Подходит по введённым ответам" : "Требует уточнения"}
        </span>
        <span class="badge badge-cat">${escapeHtml(m.category)}</span>
        ${m.is_demo ? '<span class="badge badge-demo">Учебная демо-карточка</span>' : ""}
      </div>
      <h3 class="detail-title">${escapeHtml(m.title)}</h3>
    </div>
  `;

  document.getElementById("detail-body").innerHTML = `
    ${
      m.is_demo
        ? '<div class="alert alert-warn">Это демонстрационная карточка для прототипа: перед реальным пилотом она проходит проверку эксперта фонда «Дети наши».</div>'
        : ""
    }
    <p class="detail-lead">${escapeHtml(m.short_description)}</p>

    <div class="detail-block">
      <h4>Размер выплаты или принцип расчёта</h4>
      <p>${escapeHtml(m.amount_or_calc)}</p>
    </div>

    ${
      item.missing_or_clarify.length || m.clarifying_questions.length
        ? `<div class="detail-block">
            <h4>Что нужно уточнить</h4>
            <ul>${[...item.missing_or_clarify, ...m.clarifying_questions]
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

    <div class="detail-block">
      <h4>Какие документы обычно нужны</h4>
      <ul>${m.documents.map((d) => `<li>${escapeHtml(d)}</li>`).join("")}</ul>
    </div>

    <div class="detail-block">
      <h4>Простой план действий (следующий шаг)</h4>
      <ol>${m.how_to_apply.map((s) => `<li>${escapeHtml(s)}</li>`).join("")}</ol>
    </div>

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
      <button class="btn" id="btn-toggle-error-form">Сообщить о неточности</button>
    </div>

    <div id="error-report-box" class="error-report" style="display:none">
      <div class="form-field">
        <label>Что не так? (без личных данных)</label>
        <select id="err-reason">
          <option value="outdated_info">Устаревшая информация / сумма</option>
          <option value="broken_link">Не открывается ссылка</option>
          <option value="unclear_text">Непонятная формулировка</option>
          <option value="wrong_match">Мера не подходит под мою ситуацию</option>
          <option value="other">Другое</option>
        </select>
      </div>
      <div class="form-field">
        <label>Короткий комментарий (не пишите ФИО и контакты)</label>
        <input type="text" id="err-comment" placeholder="Например: изменился порядок подачи" />
      </div>
      <button class="btn btn-sm btn-primary" id="btn-send-error">Отправить редактору</button>
      <span id="err-status" class="err-status" role="status"></span>
    </div>

    <div class="meta-footer">
      <span><strong>Источник:</strong> ${escapeHtml(m.official_source.title)}</span>
      <span><strong>Данные собраны:</strong> ${escapeHtml(m.data_collected_at)}</span>
      <span><strong>Проверено экспертом:</strong> ${escapeHtml(m.verified_at || "не проверено")}</span>
      <span><strong>Следующая проверка:</strong> ${escapeHtml(m.next_review_at || "—")}</span>
      <span><strong>Редактор:</strong> ${escapeHtml(m.editor)} (v${m.version})</span>
    </div>
  `;

  document.getElementById("btn-official-link").addEventListener("click", () => {
    trackEvent("instruction_clicked", m.id);
  });

  document.getElementById("btn-toggle-error-form").addEventListener("click", () => {
    const el = document.getElementById("error-report-box");
    el.style.display = el.style.display === "none" ? "block" : "none";
  });

  document.getElementById("btn-send-error").addEventListener("click", async () => {
    const reason = document.getElementById("err-reason").value;
    const comment = document.getElementById("err-comment").value;
    await fetch("/api/feedback/error", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ card_id: m.id, reason, comment }),
    });
    document.getElementById("err-status").textContent = "Спасибо! Сообщение передано редактору.";
  });

  document.getElementById("modal-detail").classList.add("open");
}

// --- Demo Presets ---
function applyPreset(data) {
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
async function editorFetch(url, options = {}) {
  const headers = { ...(options.headers || {}), "X-Editor-Token": editorPin };
  return fetch(url, { ...options, headers });
}

document.getElementById("btn-editor-login").addEventListener("click", async () => {
  editorPin = document.getElementById("editor-pin-input").value.trim();
  const res = await editorFetch("/api/editor/measures");
  const errEl = document.getElementById("editor-login-error");
  if (!res.ok) {
    errEl.textContent = "Неверный PIN редактора.";
    errEl.style.display = "block";
    editorPin = "";
    return;
  }
  errEl.style.display = "none";
  document.getElementById("editor-lock").style.display = "none";
  document.getElementById("editor-workspace").style.display = "block";
  const data = await res.json();
  editorItems = data.items;
  renderEditorTable();
  loadReviewQueue();
});

async function loadReviewQueue() {
  const res = await editorFetch("/api/editor/review-queue");
  if (!res.ok) return;
  const data = await res.json();
  const me = await (await editorFetch("/api/editor/me")).json();
  const roleName = { editor: "редактор", reviewer: "проверяющий (юрист)", admin: "администратор" }[me.role];
  const sync = data.legal_sync;
  const syncText = {
    fresh: `последняя сверка: ${sync.last_success_at ? sync.last_success_at.slice(0, 16).replace("T", " ") : ""} UTC`,
    stale: `сверка устарела (${sync.age_days} дн.) — запустите заново`,
    never_synced: "сверка ещё не запускалась",
    not_required: "нет карточек с привязкой к законам",
  }[sync.status];
  document.getElementById("legal-sync-status").textContent = `Вы вошли как ${me.name} — ${roleName}. ${syncText}`;
  const el = document.getElementById("review-queue");
  const reportsHtml = data.open_reports.length
    ? `<div style="margin-top:10px"><strong>Сообщения пользователей о неточностях</strong>${data.open_reports
        .map(
          (r) => `<div class="test-row"><div>${escapeHtml(r.card_id)} — ${escapeHtml(r.reason)}${r.comment ? `: ${escapeHtml(r.comment)}` : ""} <button class="btn btn-sm" data-resolve-report="${r.id}">Разобрано</button></div></div>`
        )
        .join("")}</div>`
    : "";
  if (!data.items.length) {
    el.innerHTML = "Очередь пуста: все карточки актуальны." + reportsHtml;
    return;
  }
  el.innerHTML = reportsHtml + data.items
    .map(
      (i) => `
      <div class="test-row"><div>
        <strong>${escapeHtml(i.title)}</strong>${i.hidden_from_users ? ' <span class="badge badge-danger">скрыта от пользователей</span>' : ""}
        ${i.reasons.map((r) => `<div>— ${escapeHtml(r.text)}</div>`).join("")}
        ${i.reasons.some((r) => r.code === "law_changed") ? `<button class="btn btn-sm" data-legal-diff="${escapeHtml(i.id)}">Что изменилось</button> <button class="btn btn-sm btn-primary" data-legal-ack="${escapeHtml(i.id)}" data-version="${i.version}">Проверено, карточка верна</button><div data-diff-for="${escapeHtml(i.id)}"></div>` : ""}
        ${i.reasons.some((r) => r.code === "awaiting_approval" || r.code === "needs_expert") && !i.reasons.some((r) => r.code === "law_changed") ? `<button class="btn btn-sm btn-primary" data-approve="${escapeHtml(i.id)}" data-version="${i.version}" data-publish="${i.reasons.some((r) => r.code === "awaiting_approval")}">Подтвердить по первоисточнику${i.reasons.some((r) => r.code === "awaiting_approval") ? " и опубликовать" : ""}</button>` : ""}
      </div></div>`
    )
    .join("");
}

document.getElementById("review-queue").addEventListener("click", async (e) => {
  const diffBtn = e.target.closest("[data-legal-diff]");
  const ackBtn = e.target.closest("[data-legal-ack]");
  if (diffBtn) {
    const id = diffBtn.dataset.legalDiff;
    const res = await editorFetch(`/api/editor/measures/${id}/legal-diff`);
    const data = await res.json();
    document.querySelector(`[data-diff-for="${id}"]`).innerHTML = data.refs
      .filter((r) => r.changed)
      .map(
        (r) => `<div style="margin-top:6px"><a href="${escapeHtml(r.url)}" target="_blank" rel="noopener">${escapeHtml(r.act_title)}${r.article === "*" ? " — новые законы об изменениях" : ", статья " + escapeHtml(r.article)}</a>
          (было: ${escapeHtml(r.checked_edition || "—")}, стало: ${escapeHtml(r.current_edition || "—")})
          <pre style="white-space:pre-wrap;font-size:12px">${r.diff.map(escapeHtml).join("\n") || "Откройте закон по ссылке и сравните текст статьи."}</pre></div>`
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
    const res = await editorFetch(`/api/editor/measures/${approveBtn.dataset.approve}/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ expected_version: Number(approveBtn.dataset.version), publish: approveBtn.dataset.publish === "true" }),
    });
    if (!res.ok) alert((await res.json()).detail);
    await loadEditorMeasures();
    await loadReviewQueue();
  }
  if (ackBtn) {
    const res = await editorFetch(`/api/editor/measures/${ackBtn.dataset.legalAck}/legal-ack`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ expected_version: Number(ackBtn.dataset.version) }),
    });
    if (!res.ok) alert((await res.json()).detail);
    await loadEditorMeasures();
    await loadReviewQueue();
  }
});

document.getElementById("btn-legal-sync").addEventListener("click", async (e) => {
  e.target.disabled = true;
  e.target.textContent = "Сверяем…";
  const res = await editorFetch("/api/editor/legal/sync", { method: "POST" });
  const data = await res.json();
  e.target.disabled = false;
  e.target.textContent = "Сверить с законами";
  const errors = Object.keys(data.errors || {});
  alert(
    errors.length
      ? `Не удалось получить: ${errors.join(", ")}. Карточки не изменены, попробуйте позже.`
      : `Сверка завершена. Снято с показа карточек: ${data.held.length}.`
  );
  await loadEditorMeasures();
  await loadReviewQueue();
});

async function loadEditorMeasures() {
  const res = await editorFetch("/api/editor/measures");
  if (res.ok) {
    const data = await res.json();
    editorItems = data.items;
    renderEditorTable();
  }
}

document.getElementById("editor-filters").addEventListener("click", (e) => {
  const btn = e.target.closest("[data-filter]");
  if (!btn) return;
  editorFilter = btn.dataset.filter;
  document.querySelectorAll("#editor-filters button").forEach((b) => b.classList.remove("btn-primary"));
  btn.classList.add("btn-primary");
  renderEditorTable();
});

function renderEditorTable() {
  const tbody = document.getElementById("editor-tbody");
  const filtered = editorItems.filter((m) => {
    if (editorFilter === "all") return true;
    if (editorFilter === "expired") return m.is_expired && m.status === "published";
    return m.status === editorFilter;
  });

  tbody.innerHTML = filtered
    .map((m) => {
      let statusBadge = `<span class="badge badge-match">Опубликовано</span>`;
      if (m.status === "draft") statusBadge = `<span class="badge badge-demo">Черновик</span>`;
      if (m.status === "archived") statusBadge = `<span class="badge badge-demo">Снято</span>`;
      if (m.status === "published" && m.is_expired)
        statusBadge = `<span class="badge badge-danger">Просрочена (скрыта)</span>`;

      return `
        <tr>
          <td>
            <strong>${escapeHtml(m.title)}</strong>
            <div class="row-meta">${escapeHtml(m.id)} • ${escapeHtml(m.category)} • v${m.version}</div>
          </td>
          <td>${m.scope === "federal" ? "Вся РФ" : escapeHtml(m.regions.join(", "))}</td>
          <td>
            ${statusBadge}
            <div class="row-meta">
              Проверено: ${escapeHtml(m.verified_at || "—")}<br/>
              След. проверка: ${escapeHtml(m.next_review_at || "—")}
            </div>
          </td>
          <td>
            <div class="chips">
              ${
                m.status !== "published"
                  ? `<button class="btn btn-sm btn-success" data-act="publish" data-id="${escapeHtml(m.id)}">Опубликовать</button>`
                  : `<button class="btn btn-sm btn-danger" data-act="archive" data-id="${escapeHtml(m.id)}">Снять</button>`
              }
              ${
                m.is_expired
                  ? `<button class="btn btn-sm btn-primary" data-act="renew" data-id="${escapeHtml(m.id)}">Продлить проверку</button>`
                  : ""
              }
              <button class="btn btn-sm" data-act="edit" data-id="${escapeHtml(m.id)}">Править</button>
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
      body: JSON.stringify({ status: action === "publish" ? "published" : "archived" }),
    });
    if (!res.ok) {
      const err = await res.json();
      alert(err.detail || "Ошибка обновления");
      return;
    }
    await loadEditorMeasures();
    if (lastEval) evaluateSurvey();
    return;
  }

  if (action === "renew") {
    const res = await editorFetch(`/api/editor/measures/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        verified_at: new Date().toISOString().slice(0, 10),
        next_review_at: "2027-06-10",
        status: "published",
      }),
    });
    if (res.ok) {
      await loadEditorMeasures();
      if (lastEval) evaluateSurvey();
    }
    return;
  }

  if (action === "edit") {
    openEditorForm("edit", item);
    return;
  }

  if (action === "history") {
    const res = await editorFetch(`/api/editor/measures/${id}/history`);
    const data = await res.json();
    document.getElementById("history-title").textContent = `История версий: ${item.title}`;
    document.getElementById("history-body").innerHTML = data.history
      .slice()
      .reverse()
      .map(
        (h) => `
          <div class="test-row">
            <div>
              <strong>v${h.version}</strong> — ${escapeHtml(h.note)}
              <div class="row-meta">${escapeHtml(h.editor)} • ${escapeHtml(h.saved_at.slice(0, 19).replace("T", " "))} • статус: ${escapeHtml(h.snapshot.status)}</div>
            </div>
            <button class="btn btn-sm" data-rollback="${h.version}">Откатить</button>
          </div>
        `
      )
      .join("");
    document.querySelectorAll("[data-rollback]").forEach((b) => {
      b.addEventListener("click", async () => {
        await editorFetch(`/api/editor/measures/${id}/rollback/${b.dataset.rollback}`, { method: "POST" });
        document.getElementById("modal-history").classList.remove("open");
        await loadEditorMeasures();
        if (lastEval) evaluateSurvey();
      });
    });
    document.getElementById("modal-history").classList.add("open");
  }
}

function openEditorForm(mode, item = null) {
  document.getElementById("ef-mode").value = mode;
  document.getElementById("editor-form-title").textContent =
    mode === "create" ? "Новая карточка меры" : `Редактирование: ${item.id}`;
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
  document.getElementById("ef-verified").value = item ? item.verified_at || "" : new Date().toISOString().slice(0, 10);
  document.getElementById("ef-next-review").value = item ? item.next_review_at || "" : "2027-06-01";
  document.getElementById("ef-editor").value = item ? item.editor : "Эксперт фонда";
  document.getElementById("ef-status").value = item ? item.status : "draft";
  document.getElementById("ef-error").style.display = "none";
  document.getElementById("modal-editor-form").classList.add("open");
}

document.getElementById("btn-new-card").addEventListener("click", () => openEditorForm("create"));

document.getElementById("btn-reset-db").addEventListener("click", async () => {
  await editorFetch("/api/editor/reset", { method: "POST" });
  await loadEditorMeasures();
  if (lastEval) evaluateSurvey();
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

  let res;
  if (mode === "create") {
    res = await editorFetch("/api/editor/measures", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        id,
        ...body,
        requires_registration_region: false,
        target_groups: ["orphan", "left_without_parental_care", "grad_orphan"],
        rules: { age_min: 18, age_max: 23, statuses: ["orphan", "left_without_parental_care", "grad_orphan"] },
        exceptions: [],
        clarifying_questions: [],
        documents: ["Паспорт", "Документ, подтверждающий статус"],
        how_to_apply: ["Уточните порядок подачи в МФЦ или соцзащите по месту обращения."],
        data_collected_at: new Date().toISOString().slice(0, 10),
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

  const errEl = document.getElementById("ef-error");
  if (!res.ok) {
    const err = await res.json();
    errEl.textContent = err.detail || "Ошибка сохранения";
    errEl.style.display = "block";
    return;
  }
  document.getElementById("modal-editor-form").classList.remove("open");
  await loadEditorMeasures();
  if (lastEval) evaluateSurvey();
});

// --- Analytics & Tests ---
async function loadAnalytics() {
  const res = await fetch("/api/analytics/summary");
  const data = await res.json();
  document.getElementById("privacy-guarantee").textContent = data.privacy_guarantee;

  const counterNames = {
    session_started: "Открытий бота",
    survey_completed: "Расчётов анкеты",
    card_viewed: "Просмотров карточек",
    instruction_clicked: "Переходов к источнику",
    unsupported_region: "Регионов вне пилота",
    no_result: "Без результата",
    error_reported: "Сообщений об ошибке",
  };

  document.getElementById("analytics-counters").innerHTML = Object.entries(counterNames)
    .map(
      ([k, label]) => `
        <div class="stat-tile">
          <div class="stat-num">${data.counters[k] || 0}</div>
          <div class="stat-label">${label}</div>
        </div>
      `
    )
    .join("");
}

document.getElementById("btn-refresh-analytics").addEventListener("click", loadAnalytics);

document.getElementById("btn-run-tests").addEventListener("click", async () => {
  const res = await fetch("/api/tests/run");
  const data = await res.json();
  document.getElementById("tests-summary").innerHTML = `
    <div class="alert ${data.all_passed ? "alert-info" : "alert-danger"}">
      <strong>Пройдено: ${data.passed} из ${data.total}</strong> (${data.all_passed ? "все эталонные сценарии совпали" : "есть ошибки"})
    </div>
  `;
  document.getElementById("tests-list").innerHTML = data.results
    .map(
      (r) => `
        <div class="test-row">
          <div>
            <strong>${escapeHtml(r.code)}: ${escapeHtml(r.name)}</strong>
            <div class="row-meta">${escapeHtml(r.detail)}</div>
          </div>
          <span class="badge ${r.passed ? "badge-match" : "badge-danger"}">${r.passed ? "PASS" : "FAIL"}</span>
        </div>
      `
    )
    .join("");
});

window.addEventListener("beforeprint", () => {
  navRoot().querySelectorAll(".dl-notes").forEach((d) => (d.open = true));
});

// Модальные окна: Esc закрывает, фокус уходит в окно и возвращается обратно, страница под окном не прокручивается.
let modalReturnFocus = null;
document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
  new MutationObserver(() => {
    const anyOpen = Boolean(document.querySelector(".modal-backdrop.open"));
    document.body.classList.toggle("modal-open", anyOpen);
    if (backdrop.classList.contains("open")) {
      if (!backdrop.contains(document.activeElement)) {
        modalReturnFocus = document.activeElement;
        backdrop.querySelector(".modal").scrollTop = 0;
        backdrop.querySelector(".modal-close").focus({ preventScroll: true });
      }
    } else if (!anyOpen && modalReturnFocus) {
      if (document.contains(modalReturnFocus)) modalReturnFocus.focus({ preventScroll: true });
      modalReturnFocus = null;
    }
  }).observe(backdrop, { attributes: true, attributeFilter: ["class"] });
});
document.addEventListener("keydown", (e) => {
  const open = [...document.querySelectorAll(".modal-backdrop.open")].pop();
  if (!open) return;
  if (e.key === "Escape") {
    open.classList.remove("open");
    return;
  }
  if (e.key !== "Tab") return;
  // Tab не выходит за пределы открытого окна
  const items = [...open.querySelectorAll("a[href], button, input, select, textarea, summary, [tabindex]")].filter(
    (el) => !el.disabled && el.tabIndex >= 0 && el.getClientRects().length
  );
  if (!items.length) return;
  const first = items[0];
  const last = items[items.length - 1];
  const inside = open.contains(document.activeElement);
  if (e.shiftKey && (!inside || document.activeElement === first)) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && (!inside || document.activeElement === last)) {
    e.preventDefault();
    first.focus();
  }
});

// Init
mountPhotos();
trackEvent("session_started");
const sharedSurvey = readSharedSurvey();
if (sharedSurvey) {
  survey = sharedSurvey;
  saveSurvey();
  sharedNotice = true;
  // Убираем ответы из адреса: иначе перезагрузка сотрёт правки, сделанные после открытия ссылки
  history.replaceState(null, "", location.pathname + location.search);
}
if (surveyComplete()) {
  showPlan();
} else {
  render();
  if (view === "intro") navRoot().dataset.enter = "first";
}
