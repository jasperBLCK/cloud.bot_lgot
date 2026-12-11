const SESSION_KEY = "dn_navigator_survey_v1";

const DEFAULT_SURVEY = {
  region: null,
  registration_region: null,
  age: null,
  status: null,
  study_status: null,
  employment_status: null,
  housing_status: null,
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

document.getElementById("btn-glossary").addEventListener("click", () => {
  document.getElementById("modal-glossary").classList.add("open");
});

// --- Chat Flow ---
const STEPS = [
  {
    key: "region",
    question: "В каком регионе вы сейчас живёте?",
    help: "Пилот работает для Смоленской области + федеральных мер по всей РФ. Если вашего региона нет в базе, я честно скажу об этом и покажу федеральные меры.",
    options: [
      ["Смоленская область", "Смоленская область (пилот)"],
      ["Москва", "Москва"],
      ["Ярославская область", "Ярославская область"],
      ["Новосибирская область", "Новосибирская область"],
      ["unknown", "Не знаю"],
      ["skip", "Не хочу отвечать"],
    ],
  },
  {
    key: "registration_region",
    question: "Постоянная регистрация (прописка) в том же регионе?",
    help: "Часть льгот (жильё, Центр занятости, аренда) оформляется именно по месту регистрации.",
    dynamicOptions: () => {
      const opts = [];
      if (survey.region && !["unknown", "skip"].includes(survey.region)) {
        opts.push([survey.region, `Да, тоже ${survey.region}`]);
      }
      if (survey.region !== "Смоленская область") {
        opts.push(["Смоленская область", "Нет, прописка в Смоленской области"]);
      }
      opts.push(["Другой регион", "В другом регионе"]);
      opts.push(["unknown", "Не знаю"]);
      opts.push(["skip", "Не хочу отвечать"]);
      return opts;
    },
  },
  {
    key: "age",
    question: "Сколько вам полных лет?",
    help: "Пилот рассчитан на 18–23 года, но некоторые меры (например, жилищный сертификат) действуют с 23 лет.",
    type: "age",
  },
  {
    key: "status",
    question: "Какой у вас социальный статус?",
    help: "Если формулировки непонятны — нажмите «Словарь терминов» или выберите «Не знаю точно».",
    options: [
      ["grad_orphan", "Выпускник организации для детей-сирот"],
      ["orphan", "Ребёнок-сирота / лицо из числа детей-сирот"],
      ["left_without_parental_care", "Оставшийся без попечения родителей"],
      ["other", "Другой статус"],
      ["unknown", "Не знаю точно"],
      ["skip", "Не хочу отвечать"],
    ],
  },
  {
    key: "study_status",
    question: "Вы сейчас учитесь?",
    help: "От формы обучения зависят социальная стипендия, бесплатный проезд и пособие по безработице.",
    options: [
      ["full_time_budget", "Да, очно на бюджете (колледж / вуз)"],
      ["part_time", "Заочно или платно"],
      ["not_studying", "Сейчас не учусь"],
      ["unknown", "Не знаю"],
      ["skip", "Не хочу отвечать"],
    ],
  },
  {
    key: "employment_status",
    question: "Какая ситуация с работой?",
    help: "Нужно, чтобы проверить повышенное пособие по безработице и требования к жилищному сертификату.",
    options: [
      ["seeking_first_job", "Ищу первую официальную работу"],
      ["unemployed", "Ищу работу (уже работал официально)"],
      ["employed", "Официально работаю / самозанятый"],
      ["unknown", "Не знаю"],
      ["skip", "Не хочу отвечать"],
    ],
  },
  {
    key: "housing_status",
    question: "Как сейчас обстоит вопрос с жильём?",
    help: "Поможет подобрать меры по очереди на квартиру, компенсации аренды или сертификату.",
    options: [
      ["no_housing", "Нет своего пригодного жилья"],
      ["renting", "Снимаю жильё"],
      ["unsuitable_housing", "Закреплённое жильё непригодно для жизни"],
      ["has_housing", "Есть своё пригодное жильё"],
      ["unknown", "Не знаю"],
      ["skip", "Не хочу отвечать"],
    ],
  },
];

function formatAnswer(key, val) {
  if (val === null || val === undefined) return "—";
  if (key === "age") return val === "skip" ? "Не хочу отвечать" : `${val} лет`;
  if (key === "region" || key === "registration_region") {
    if (val === "unknown") return "Не знаю";
    if (val === "skip") return "Не хочу отвечать";
    return val;
  }
  return (LABELS[key] && LABELS[key][val]) || val;
}

function renderChat() {
  const box = document.getElementById("chat-messages");
  let html = `
    <div class="msg msg-bot">
      <strong>Привет! Я навигатор мер поддержки.</strong><br/>
      Помогу понять, какие льготы и выплаты стоит проверить в вашей ситуации и с чего начать оформление.<br/><br/>
      <span style="color:var(--muted);font-size:13px">
        • Личные документы, ФИО, паспорт и СНИЛС отправлять <strong>не нужно</strong>.<br/>
        • Ответы не сохраняются после закрытия вкладки.<br/>
        • Я не заменяю Госуслуги и не принимаю решение о назначении выплат.
      </span>
    </div>
  `;

  STEPS.forEach((step, idx) => {
    const val = survey[step.key];
    if (idx < currentStep || val !== null) {
      html += `<div class="msg msg-bot">${escapeHtml(step.question)}</div>`;
      if (val !== null) {
        html += `
          <div class="msg msg-user" data-edit-step="${idx}" title="Нажмите, чтобы изменить ответ">
            ${escapeHtml(formatAnswer(step.key, val))}
            <span class="msg-user-hint">Нажмите, чтобы изменить</span>
          </div>
        `;
      }
    }
  });

  box.innerHTML = html;
  box.scrollTop = box.scrollHeight;

  box.querySelectorAll("[data-edit-step]").forEach((el) => {
    el.addEventListener("click", () => {
      currentStep = Number(el.dataset.editStep);
      renderStepBox();
    });
  });

  renderStepBox();
}

function renderStepBox() {
  const stepBox = document.getElementById("step-box");

  if (currentStep >= STEPS.length) {
    stepBox.innerHTML = `
      <div class="step-title">Анкета заполнена</div>
      <div class="step-help">Нажмите на любой ответ выше или на тег ниже, чтобы изменить его — список мер пересчитается автоматически.</div>
      <div class="profile-summary">
        ${STEPS.map(
          (s, i) =>
            `<button class="profile-pill" data-jump="${i}">${escapeHtml(formatAnswer(s.key, survey[s.key]))} ✎</button>`
        ).join("")}
      </div>
    `;
    stepBox.querySelectorAll("[data-jump]").forEach((b) => {
      b.addEventListener("click", () => {
        currentStep = Number(b.dataset.jump);
        renderStepBox();
      });
    });
    return;
  }

  const step = STEPS[currentStep];
  if (step.type === "age") {
    const currentAge = typeof survey.age === "number" ? survey.age : "";
    stepBox.innerHTML = `
      <div class="step-title">Шаг ${currentStep + 1} из ${STEPS.length}: ${escapeHtml(step.question)}</div>
      <div class="step-help">${escapeHtml(step.help)}</div>
      <div class="age-row">
        <input type="number" id="age-input" min="14" max="99" placeholder="Например, 19" value="${currentAge}" style="width:140px" />
        <button class="btn btn-primary" id="age-submit">Далее</button>
        <button class="chip chip-muted" id="age-skip">Не хочу отвечать</button>
      </div>
      <div class="chips">
        ${[17, 18, 19, 20, 21, 22, 23, 24]
          .map((a) => `<button class="chip" data-age="${a}">${a} лет</button>`)
          .join("")}
      </div>
    `;
    document.getElementById("age-submit").addEventListener("click", () => {
      const v = parseInt(document.getElementById("age-input").value, 10);
      if (Number.isNaN(v) || v < 0 || v > 120) return;
      applyAnswer("age", v);
    });
    document.getElementById("age-skip").addEventListener("click", () => applyAnswer("age", null, true));
    stepBox.querySelectorAll("[data-age]").forEach((b) => {
      b.addEventListener("click", () => applyAnswer("age", Number(b.dataset.age)));
    });
    return;
  }

  const options = step.dynamicOptions ? step.dynamicOptions() : step.options;
  stepBox.innerHTML = `
    <div class="step-title">Шаг ${currentStep + 1} из ${STEPS.length}: ${escapeHtml(step.question)}</div>
    <div class="step-help">${escapeHtml(step.help)}</div>
    <div class="chips">
      ${options
        .map(([val, label]) => {
          const muted = val === "unknown" || val === "skip" ? " chip-muted" : "";
          return `<button class="chip${muted}" data-val="${escapeHtml(val)}">${escapeHtml(label)}</button>`;
        })
        .join("")}
    </div>
  `;
  stepBox.querySelectorAll("[data-val]").forEach((btn) => {
    btn.addEventListener("click", () => applyAnswer(step.key, btn.dataset.val));
  });
}

function applyAnswer(key, value, skippedAge = false) {
  survey[key] = skippedAge ? null : value;
  saveSurvey();

  // Advance to next unanswered step (or next step)
  if (currentStep < STEPS.length) {
    currentStep += 1;
  }
  renderChat();
  evaluateSurvey();
}

async function evaluateSurvey() {
  const payload = {
    region: survey.region,
    registration_region: survey.registration_region,
    age: typeof survey.age === "number" ? survey.age : null,
    status: survey.status,
    study_status: survey.study_status,
    employment_status: survey.employment_status,
    housing_status: survey.housing_status,
  };

  const res = await fetch("/api/evaluate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  lastEval = await res.json();
  renderResults(lastEval);
}

function renderResults(data) {
  const container = document.getElementById("results-content");
  let html = "";

  html += `<div class="alert alert-neutral"><strong>Важно:</strong> ${escapeHtml(data.disclaimer)}</div>`;

  if (data.contradictions && data.contradictions.length) {
    data.contradictions.forEach((c) => {
      html += `<div class="alert alert-danger"><strong>Нужно уточнение (противоречие в ответах):</strong> ${escapeHtml(c)}</div>`;
    });
  }

  if (data.region_notice) {
    html += `<div class="alert ${data.supported_region ? "alert-info" : "alert-warn"}">${escapeHtml(data.region_notice)}</div>`;
  }

  if (data.age_pilot_notice) {
    html += `<div class="alert alert-info">${escapeHtml(data.age_pilot_notice)}</div>`;
  }

  if (data.legal_basis_notice) {
    html += `<div class="alert alert-info">${escapeHtml(data.legal_basis_notice)}</div>`;
  }

  if (data.legal_hold_notice) {
    html += `<div class="alert alert-info">${escapeHtml(data.legal_hold_notice)}</div>`;
  }

  const plan = data.action_plan;
  if (plan && plan.steps.length) {
    html += `<div class="section-heading"><span>Ваш план: куда идти и что взять</span></div>`;
    html += plan.steps
      .map(
        (s, i) => `
        <div class="card">
          <strong>${i + 1}. ${escapeHtml(s.where)}</strong>${s.needs_clarification ? " <em>(сначала уточните условия)</em>" : ""}
          <div>Спросите про: ${s.measures.map(escapeHtml).join("; ")}</div>
          <div>С чего начать: ${escapeHtml(s.first_action)}</div>
          <div>Возьмите: ${s.documents.map(escapeHtml).join("; ")}</div>
        </div>`
      )
      .join("");
    if (plan.next_best_question) {
      html += `<div class="alert alert-info">Чтобы уточнить результат, ответьте на вопрос: ${escapeHtml(plan.next_best_question)}</div>`;
    }
  }

  if (data.matched.length) {
    html += `<div class="section-heading"><span>Подходит по вашим ответам (${data.matched.length})</span></div>`;
    html += data.matched.map((item) => renderMeasureCard(item)).join("");
  }

  if (data.needs_clarification.length) {
    html += `<div class="section-heading"><span>Потенциально подходит — нужно уточнить (${data.needs_clarification.length})</span></div>`;
    html += data.needs_clarification.map((item) => renderMeasureCard(item)).join("");
  }

  if (data.fallback_guidance) {
    html += `<div class="alert alert-warn">${escapeHtml(data.fallback_guidance)}</div>`;
  }

  if (data.excluded && data.excluded.length) {
    html += `<details class="audit-box"><summary style="cursor:pointer;font-weight:700;color:var(--text)">Почему не показаны другие меры (${data.excluded.length})</summary>${data.excluded
      .map((e) => `<div style="margin-top:6px"><strong>${escapeHtml(e.title)}</strong> — ${escapeHtml(e.reason)}</div>`)
      .join("")}</details>`;
  }

  const a = data.audit;
  html += `
    <details class="audit-box">
      <summary style="cursor:pointer;font-weight:700;color:var(--text)">Под капотом: прозрачность Rule Engine (для жюри)</summary>
      <div style="margin-top:6px">
        Подбор выполнен детерминированными правилами (0% LLM-галлюцинаций). Дата проверки актуальности: <strong>${escapeHtml(a.evaluation_date)}</strong>.
      </div>
      <div class="audit-grid">
        <div class="stat-tile"><div class="stat-num">${a.total_in_db}</div><div class="stat-label">Всего в базе</div></div>
        <div class="stat-tile"><div class="stat-num">${a.active_evaluated}</div><div class="stat-label">Актуальных проверено</div></div>
        <div class="stat-tile"><div class="stat-num">${a.filtered_expired}</div><div class="stat-label">Скрыто просроченных</div></div>
        <div class="stat-tile"><div class="stat-num">${a.filtered_draft + a.filtered_archived}</div><div class="stat-label">Скрыто черновиков/архива</div></div>
        <div class="stat-tile"><div class="stat-num">${a.filtered_legal_hold}</div><div class="stat-label">Скрыто: изменился закон</div></div>
      </div>
    </details>
  `;

  container.innerHTML = html;

  container.querySelectorAll("[data-open-card]").forEach((el) => {
    el.addEventListener("click", () => {
      const id = el.dataset.openCard;
      const all = [...data.matched, ...data.needs_clarification];
      const found = all.find((x) => x.measure.id === id);
      if (found) openCardModal(found);
    });
  });
}

function renderMeasureCard(item) {
  const m = item.measure;
  const isMatch = item.match_level === "matched";
  const scopeLabel = m.scope === "federal" ? "Федеральная" : m.regions.join(", ");

  return `
    <div class="measure-item" data-open-card="${escapeHtml(m.id)}">
      <div class="measure-top">
        <span class="badge ${isMatch ? "badge-match" : "badge-clarify"}">
          ${isMatch ? "Подходит по ответам" : "Нужно уточнить"}
        </span>
        <span class="badge badge-cat">${escapeHtml(m.category)}</span>
        <span class="badge badge-demo">${escapeHtml(scopeLabel)}</span>
        ${m.is_demo ? '<span class="badge badge-demo">Демо-данные</span>' : ""}
      </div>
      <div class="measure-title">${escapeHtml(m.title)}</div>
      <div class="measure-desc">${escapeHtml(m.short_description)}</div>
      ${
        item.registration_note
          ? `<div style="font-size:12px;color:var(--primary);margin-bottom:6px">ℹ ${escapeHtml(item.registration_note)}</div>`
          : ""
      }
      <ul class="measure-reasons">
        ${item.reasons.map((r) => `<li>${escapeHtml(r)}</li>`).join("")}
        ${item.missing_or_clarify
          .map((c) => `<li style="color:var(--warn)"><strong>Уточнить:</strong> ${escapeHtml(c)}</li>`)
          .join("")}
      </ul>
    </div>
  `;
}

// Привязки карточки к закону в форме редактора: «159-FZ/8/1, 565-FZ/47, SMOL-89-Z/*»
// (акт/статья/пункт; пункт необязателен). Без привязки карточку нельзя опубликовать.
function legalRefsField() {
  let input = document.getElementById("ef-legal-refs");
  if (!input) {
    const field = document.createElement("div");
    field.className = "form-field";
    field.innerHTML = `<label for="ef-legal-refs">Привязка к закону: акт/статья/пункт через запятую (например, 159-FZ/8/1)</label>
      <input type="text" id="ef-legal-refs" placeholder="159-FZ/8/1, 565-FZ/47" />`;
    document.getElementById("ef-source-url").closest(".form-field").after(field);
    input = field.querySelector("input");
  }
  return input;
}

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
      <h3 style="margin:6px 0 0">${escapeHtml(m.title)}</h3>
    </div>
  `;

  document.getElementById("detail-body").innerHTML = `
    ${
      m.is_demo
        ? '<div class="alert alert-warn">Это демонстрационная карточка для прототипа: перед реальным пилотом она проходит проверку эксперта фонда «Дети наши».</div>'
        : ""
    }
    <p style="font-size:14px">${escapeHtml(m.short_description)}</p>

    <div class="detail-block">
      <h4>Размер выплаты или принцип расчёта</h4>
      <p style="font-size:14px;margin:0">${escapeHtml(m.amount_or_calc)}</p>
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
        ? `<div class="detail-block"><h4>Сроки</h4><p style="font-size:14px;margin:0">${escapeHtml(m.deadlines)}</p></div>`
        : ""
    }

    ${renderLegalBasis(item)}

    <div style="display:flex;flex-wrap:wrap;gap:10px;margin-top:16px">
      <a class="btn btn-primary" href="${escapeHtml(m.official_source.url)}" target="_blank" rel="noopener noreferrer" id="btn-official-link">
        Открыть официальный источник ↗
      </a>
      <button class="btn" id="btn-toggle-error-form">Сообщить о неточности</button>
    </div>

    <div id="error-report-box" style="display:none;margin-top:12px;padding:12px;border:1px solid var(--border);border-radius:12px;background:var(--surface-alt)">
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
      <span id="err-status" style="font-size:12px;margin-left:8px;color:var(--success)"></span>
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
  saveSurvey();
  currentStep = STEPS.length;
  renderChat();
  evaluateSurvey();
}

document.getElementById("preset-artem").addEventListener("click", () =>
  applyPreset({
    region: "Смоленская область",
    registration_region: "Смоленская область",
    age: 19,
    status: "grad_orphan",
    study_status: "full_time_budget",
    employment_status: "employed",
    housing_status: "no_housing",
  })
);

document.getElementById("preset-maria").addEventListener("click", () =>
  applyPreset({
    region: "Москва",
    registration_region: "Смоленская область",
    age: 21,
    status: "unknown",
    study_status: "not_studying",
    employment_status: "seeking_first_job",
    housing_status: "renting",
  })
);

document.getElementById("preset-daniil").addEventListener("click", () =>
  applyPreset({
    region: "Новосибирская область",
    registration_region: "Новосибирская область",
    age: 20,
    status: "orphan",
    study_status: "full_time_budget",
    employment_status: "skip",
    housing_status: "no_housing",
  })
);

document.getElementById("preset-conflict").addEventListener("click", () =>
  applyPreset({
    region: "Смоленская область",
    registration_region: "Смоленская область",
    age: 20,
    status: "orphan",
    study_status: "full_time_budget",
    employment_status: "seeking_first_job",
    housing_status: "no_housing",
  })
);

document.getElementById("btn-reset-chat").addEventListener("click", () => {
  survey = { ...DEFAULT_SURVEY };
  sessionStorage.removeItem(SESSION_KEY);
  currentStep = 0;
  lastEval = null;
  renderChat();
  document.getElementById("results-content").innerHTML = `
    <div class="alert alert-neutral">
      Анкета очищена. Ответьте на вопросы слева или выберите демо-профиль выше.
    </div>
  `;
});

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
            <div style="font-size:12px;color:var(--muted)">${escapeHtml(m.id)} • ${escapeHtml(m.category)} • v${m.version}</div>
          </td>
          <td>${m.scope === "federal" ? "Вся РФ" : escapeHtml(m.regions.join(", "))}</td>
          <td>
            ${statusBadge}
            <div style="font-size:11px;color:var(--muted);margin-top:4px">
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
              <div style="font-size:12px;color:var(--muted)">${escapeHtml(h.editor)} • ${escapeHtml(h.saved_at.slice(0, 19).replace("T", " "))} • статус: ${escapeHtml(h.snapshot.status)}</div>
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
  legalRefsField().value = legalRefsField().dataset.initial = formatLegalRefs(item ? item.legal_refs : []);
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
  const refsField = legalRefsField();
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
            <div style="font-size:12px;color:var(--muted)">${escapeHtml(r.detail)}</div>
          </div>
          <span class="badge ${r.passed ? "badge-match" : "badge-danger"}">${r.passed ? "PASS" : "FAIL"}</span>
        </div>
      `
    )
    .join("");
});

// Init
trackEvent("session_started");
renderChat();
if (survey.region !== null) {
  currentStep = STEPS.length;
  renderChat();
  evaluateSurvey();
}
