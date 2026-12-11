// Карта спроса для сотрудников фонда. Самостоятельный модуль: сам встраивает свой блок во вкладку аналитики,
// не зависит от app.js и ничего не отправляет из анкеты — все события считает сервер.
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

  function mount() {
    const host = document.getElementById("tab-analytics") || document.querySelector("main") || document.body;
    root = document.createElement("section");
    root.id = "demand-map";
    root.setAttribute("aria-labelledby", "demand-title");
    const head = host.querySelector(":scope > .page-head");
    if (head) head.after(root);
    else host.prepend(root);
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
    const tab = document.querySelector('[data-tab="analytics"]');
    if (tab) tab.addEventListener("click", load);
  }

  async function fetchReport() {
    if (state.source === "demo") return fetch(`/api/demo/demand?days=${state.days}`);
    return fetch(`/api/editor/demand?days=${state.days}`, { headers: { "X-Editor-Token": state.token } });
  }

  async function load() {
    if (state.source === null) {
      // В production демо-адреса нет вовсе: тогда доступны только живые счётчики.
      const probe = await fetch("/api/demo/demand?days=7").catch(() => null);
      state.demoAvailable = Boolean(probe && probe.ok);
      state.source = state.demoAvailable ? "demo" : "live";
    }
    if (state.source === "live" && !state.token) return render(null, "Живые счётчики видят только сотрудники фонда. Введите токен редактора.");
    let res;
    try { res = await fetchReport(); } catch (err) { return render(null, "Сервер недоступен."); }
    if (res.status === 401 || res.status === 403) { state.token = ""; return render(null, "Токен не подошёл."); }
    if (!res.ok) return render(null, `Не удалось загрузить карту спроса (${res.status}).`);
    render(await res.json(), null);
  }

  function controls() {
    const source = state.demoAvailable ? `
      <fieldset>
        <legend>Источник</legend>
        <label><input type="radio" name="demand-source" value="demo" ${state.source === "demo" ? "checked" : ""}> Демо-набор (синтетика)</label>
        <label><input type="radio" name="demand-source" value="live" ${state.source === "live" ? "checked" : ""}> Живые счётчики</label>
      </fieldset>` : "";
    const days = [7, 30, 90].map((d) => `<option value="${d}" ${d === state.days ? "selected" : ""}>${d} дней</option>`).join("");
    const login = state.source === "live" && !state.token ? `
      <form>
        <label>Токен редактора <input type="password" name="demand-token" autocomplete="off"></label>
        <button type="submit">Показать</button>
      </form>` : "";
    return `<div class="demand-controls">${source}<label>Период <select name="demand-days">${days}</select></label>${login}</div>`;
  }

  function totals(r) {
    const t = r.totals;
    const items = [
      ["Открытий навигатора", t.sessions], ["Завершённых расчётов", t.surveys],
      ["Регион без региональной базы", t.unsupported_region], ["Расчётов без единой меры", t.no_result],
      ["Потерянных показов", t.lost_impressions], ["Противоречие в ответах", t.contradiction],
      ["Живут не там, где зарегистрированы", t.reg_differs],
    ];
    return `<dl class="demand-totals">${items.map(([label, n]) => `<div><dt>${label}</dt><dd>${num(n)}</dd></div>`).join("")}</dl>`;
  }

  function insights(r) {
    return `<h3>Что делать фонду</h3><ul class="demand-insights">${r.insights.map((i) => `
      <li><h4>${esc(i.title)}</h4><p>${esc(i.evidence)}</p><p><strong>Действие:</strong> ${esc(i.action)}</p></li>`).join("")}</ul>`;
  }

  function table(caption, head, rows, empty) {
    if (!rows.length) return `<h3>${caption}</h3><p class="demand-note">${empty || "Данных за период нет."}</p>`;
    const th = head.map(([label, cls]) => `<th scope="col"${cls ? ` class="${cls}"` : ""}>${label}</th>`).join("");
    return `<h3>${caption}</h3><div class="demand-scroll"><table><thead><tr>${th}</tr></thead><tbody>${rows.join("")}</tbody></table></div>`;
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
    return table("Где анкету бросают", [["Шаг"], ["Дошли", "num"], ["Ушли на этом шаге", "num"]], rows);
  }

  function questions(r) {
    const rows = r.questions.map((q) => `<tr><th scope="row">${esc(q.label)}</th>
      <td class="num">${num(q.known)}</td>
      <td class="num">${num(q.unknown)} · ${pct(q.unknown_share)}</td>
      <td class="num">${num(q.skip)} · ${pct(q.skip_share)}</td>
      <td class="num">${bar(q.unsure_share)}${pct(q.unsure_share)}</td>
      <td class="num">${num(q.clarify_impressions)}</td></tr>`);
    return table("На каких вопросах не отвечают", [["Вопрос"], ["Ответили", "num"], ["«Не знаю»", "num"],
      ["«Не хочу отвечать»", "num"], ["Без ответа", "num"], ["Из-за него мер в «нужно уточнить»", "num"]], rows);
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
    return table("Меры: что подходит, что остаётся под вопросом, что теряется", [["Карточка"], ["Подходит", "num"],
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
    let body = "";
    if (message) body = `<p role="status">${esc(message)}</p>`;
    if (report) {
      const banner = report.synthetic
        ? `<p class="demand-synthetic" role="note">${esc(report.notice)}</p>`
        : `<p class="demand-note" role="note">Живые счётчики этого стенда за ${report.period.days} дн. (${esc(report.period.from)} — ${esc(report.period.to)}).</p>`;
      body = banner + totals(report) + insights(report) + regions(report) + funnel(report) + questions(report)
        + measures(report) + privacy(report);
    }
    root.innerHTML = `<h2 id="demand-title">Карта спроса${report && report.synthetic ? " — демо-набор" : ""}</h2>
      <p class="demand-note">На что люди приходят и чего им не хватает. Только суточные счётчики, без персональных данных.</p>
      ${controls()}${body}`;
  }

  function start() { mount(); load(); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
