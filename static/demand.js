// Карта спроса работает с готовыми счётчиками сервера и не читает ответы анкеты.
(function () {
  "use strict";

  const state = { source: null, days: 30, token: "", demoAvailable: false };
  let root = null;

  const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (ch) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
  const HIDDEN = '<span class="demand-hidden" title="Меньше порога — скрыто, чтобы по редкому случаю нельзя было узнать человека">&lt;\u202f5</span>';
  const num = (n) => (n === null || n === undefined ? HIDDEN : Number(n).toLocaleString("ru-RU"));
  const pct = (share) => (share === null || share === undefined ? "—" : `${Math.round(share * 100)}%`);
  const bar = (share) => (share === null || share === undefined ? "" : `<meter min="0" max="1" value="${share}"></meter> `);

  let revision = 0;
  let section = 0;
  function mount() {
    root = document.getElementById("demand-map");
    const css = document.createElement("link");
    css.rel = "stylesheet";
    css.href = "/static/demand.css";
    document.head.append(css);
    root.addEventListener("change", (event) => {
      if (event.target.name === "demand-source") { state.source = event.target.value; load(); }
      if (event.target.name === "demand-days") { state.days = Number(event.target.value); load(); }
    });
    root.addEventListener("submit", (event) => {
      event.preventDefault();
      state.token = root.querySelector("[name=demand-token]").value.trim();
      load();
    });
    root.addEventListener("click", event => {
      if (event.target.closest("[data-demand-logout]")) {
        state.token = "";
        return load();
      }
      const button = event.target.closest("[data-report]");
      if (!button) return;
      section = Number(button.dataset.report);
      root.querySelectorAll("[data-report]").forEach((el,index) => el.setAttribute("aria-pressed", String(index === section)));
      root.querySelectorAll(".demand-part").forEach((el,index) => el.hidden = index !== section);
    });
    for (const button of document.querySelectorAll('[data-tab="analytics"], #btn-refresh-analytics')) {
      button.addEventListener("click", load);
    }
  }

  async function load() {
    const current = ++revision;
    const finish = (report, message) => {
      if (revision !== current) return;
      root.removeAttribute("aria-busy");
      render(report, message);
    };
    root.setAttribute("aria-busy", "true");
    if (!root.firstChild) root.innerHTML = '<p role="status">Строим карту спроса…</p>';
    try {
      if (state.source === null) {
        const config = await (await fetch("/api/config")).json();
        if (revision !== current) return;
        state.demoAvailable = Boolean(config.environment && config.environment !== "production");
        state.source = state.demoAvailable ? "demo" : "live";
      }
      if (state.source === "live" && !state.token)
        return finish(null, "Для просмотра данных сайта введите токен сотрудника фонда.");
      const res = state.source === "live"
        ? await fetch(`/api/editor/demand?days=${state.days}`, {headers:{"X-Editor-Token":state.token}})
        : await fetch(`/api/demo/demand?days=${state.days}`);
      if (revision !== current) return;
      if (res.status === 401 || res.status === 403) { state.token = ""; return finish(null, "Проверьте токен доступа."); }
      if (!res.ok) return finish(null, "Карта спроса временно недоступна. Обновите данные чуть позже.");
      finish(await res.json(), null);
    } catch { finish(null, "Нет связи с сервером. Проверьте подключение и обновите данные."); }
  }

  function controls() {
    const source = state.demoAvailable ? `
      <fieldset aria-label="Источник данных">
        <label><input type="radio" name="demand-source" value="demo" ${state.source === "demo" ? "checked" : ""}> Демо</label>
        <label><input type="radio" name="demand-source" value="live" ${state.source === "live" ? "checked" : ""}> Данные сайта</label>
      </fieldset>` : "";
    const days = [7, 30, 90].map((d) => `<option value="${d}" ${d === state.days ? "selected" : ""}>${d} дней</option>`).join("");
    const login = state.source === "live" && !state.token ? `
      <form>
        <label>Токен редактора <input type="password" name="demand-token" autocomplete="off"></label>
        <button class="btn btn-primary" type="submit">Показать</button>
      </form>` : state.token ? '<button class="text-btn" data-demand-logout>Выйти из отчёта</button>' : "";
    return `<div class="demand-controls">${source}<label>Период <select name="demand-days">${days}</select></label>${login}</div>`;
  }

  function totals(r) {
    const t = r.totals;
    const items = [
      ["Открытий навигатора", t.sessions], ["Завершённых расчётов", t.surveys],
      ["Без региональных мер", t.unsupported_region], ["Без результата", t.no_result],
      ["Потерянных показов", t.lost_impressions], ["Противоречий в ответах", t.contradiction],
      ["Регистрация в другом регионе", t.reg_differs],
      ["Расчётов со скрытой мерой", t.hold_affected],
    ];
    return `<dl class="demand-totals">${items.map(([label, n]) => `<div><dt>${label}</dt><dd>${num(n)}</dd></div>`).join("")}</dl>`;
  }

  function insights(r) {
    if (!r.insights.length) return "";
    return `<h3>На что обратить внимание</h3><ul class="demand-insights">${r.insights.map((i) => `
      <li><h4>${esc(i.title)}</h4><p>${esc(i.evidence)}</p><p class="demand-action">${esc(i.action)}</p></li>`).join("")}</ul>`;
  }

  function table(caption, head, rows, empty) {
    if (!rows.length) return `<h3>${caption}</h3><p class="demand-note">${empty || "Данных за период нет."}</p>`;
    const th = head.map(([label, cls]) => `<th scope="col"${cls ? ` class="${cls}"` : ""}>${label}</th>`).join("");
    return `<h3>${caption}</h3><div class="demand-scroll" tabindex="0" role="region" aria-label="${caption}"><table><thead><tr>${th}</tr></thead><tbody>${rows.join("")}</tbody></table></div>`;
  }

  function regions(r) {
    const rows = r.regions.map((x) => `<tr>
      <th scope="row">${esc(x.label)}</th>
      <td>${x.supported === true ? "есть" : x.supported === false ? "<strong>нет</strong>" : "—"}</td>
      <td class="num">${bar(x.share)}${num(x.requests)}</td><td class="num">${pct(x.share)}</td>
      <td class="num">${num(x.completed)}</td><td class="num">${pct(x.completion)}</td></tr>`);
    if (r.regions_small && r.regions_small.hidden) {
      rows.push(`<tr><th scope="row">Остальные регионы (редкие, не называются)</th><td>—</td>
        <td class="num">${num(r.regions_small.requests)}</td><td></td><td></td><td></td></tr>`);
    }
    return table("Откуда приходят запросы", [["Регион проживания"], ["Региональная база"], ["Запросов", "num"],
      ["Доля", "num"], ["Дошли до конца анкеты", "num"], ["Доходят", "num"]], rows);
  }

  function funnel(r) {
    const first = r.funnel.length ? r.funnel[0].n : null;
    const rows = r.funnel.map((s) => `<tr><th scope="row">${esc(s.label)}</th>
      <td class="num">${bar(first && s.n !== null ? s.n / first : null)}${num(s.n)}</td>
      <td class="num">${s.lost_share === undefined ? "" : pct(s.lost_share)}</td></tr>`);
    return table("На каком шаге прекращают подбор", [["Шаг"], ["Дошли", "num"], ["Ушли на этом шаге", "num"]], rows);
  }

  function questions(r) {
    const rows = r.questions.map((q) => `<tr><th scope="row">${esc(q.label)}</th>
      <td class="num">${num(q.known)}</td>
      <td class="num">${num(q.unknown)} · ${pct(q.unknown_share)}</td>
      <td class="num">${num(q.skip)} · ${pct(q.skip_share)}</td>
      <td class="num">${bar(q.unsure_share)}${pct(q.unsure_share)}</td>
      <td class="num">${num(q.clarify_impressions)}</td></tr>`);
    return table("Какие вопросы вызывают затруднения", [["Вопрос"], ["Ответили", "num"], ["«Не знаю»", "num"],
      ["«Не хочу отвечать»", "num"], ["Без ответа", "num"], ["Уточнений по мерам", "num"]], rows);
  }

  function measures(r) {
    const rows = r.measures.map((m) => {
      const cause = m.causes.length ? `${esc(m.causes[0].label)} (${num(m.causes[0].n)})` : "—";
      const why = m.report_reasons.length ? `: ${esc(m.report_reasons[0].label)}` : "";
      const reasons = [["law_changed", "изменился закон"], ["review_overdue", "просрочена проверка"]]
        .filter(([key]) => m.lost_reasons[key] !== 0).map(([key, label]) => `${label}: ${num(m.lost_reasons[key])}`);
      const lost = m.lost === 0 ? "—" : `${num(m.lost)}${m.lost !== null && reasons.length ? ` (${reasons.join("; ")})` : ""}`;
      return `<tr><th scope="row">${esc(m.title)}${m.hidden_now ? " <em>(сейчас скрыта)</em>" : ""}</th>
        <td class="num">${num(m.matched)}</td>
        <td class="num">${num(m.clarify)} · ${pct(m.clarify_share)}</td>
        <td>${cause}</td>
        <td class="num">${num(m.views)} · ${pct(m.open_rate)}</td>
        <td class="num">${num(m.source_clicks)}</td>
        <td>${num(m.reports)}${why}</td>
        <td>${lost}</td></tr>`;
    });
    return table("Результаты по мерам поддержки", [["Карточка"], ["Подходит", "num"],
      ["Нужно уточнить", "num"], ["Главная причина уточнения"], ["Открыли", "num"], ["Перешли к источнику", "num"],
      ["Жалобы"], ["Потеряно показов"]], rows);
  }

  function privacy(r) {
    const p = r.privacy;
    return `<details><summary>Что хранится и чего в счётчиках нет</summary>
      <ul class="demand-note"><li><strong>Хранится.</strong> ${esc(p.stored)}</li>
      <li><strong>Не хранится.</strong> ${esc(p.not_stored)}</li>
      <li><strong>Малые числа.</strong> ${esc(p.small_numbers)}</li>
      <li><strong>Что считается.</strong> ${esc(p.counting)}</li></ul></details>`;
  }

  function render(report, message) {
    const active = root.contains(document.activeElement) ? document.activeElement.name : "";
    let body = `<p role="status">${esc(message)}</p>`;
    if (report) {
      const banner = report.synthetic
        ? `<details class="demand-synthetic"><summary>Учебный пример на синтетических данных</summary><p>${esc(report.notice)}</p></details>`
        : `<p class="demand-note" role="note">Данные сайта с ${esc(report.period.from)} по ${esc(report.period.to)}</p>`;
      const tabs = ["Регионы", "Этапы подбора", "Вопросы", "Карточки"];
      body = banner + totals(report) +
        `<div class="demand-tabs" role="group" aria-label="Раздел отчёта">${tabs.map((name,index) =>
          `<button class="btn btn-sm" data-report="${index}" aria-pressed="${index === section}">${name}</button>`
        ).join("")}</div>` +
        [regions, funnel, questions, measures].map((fn, index) =>
          `<section class="demand-part" ${index === section ? "" : "hidden"}>${fn(report)}</section>`
        ).join("") + insights(report) + privacy(report);
    }
    root.innerHTML = `<div class="staff-row"><h2 id="demand-title">Карта спроса</h2>${controls()}</div>${body}`;
    if (active === "demand-days" || active === "demand-source" || active === "demand-token") {
      root.querySelector(`[name=${active}]${active === "demand-source" ? ":checked" : ""}`)?.focus({preventScroll:true});
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", mount);
  else mount();
})();
