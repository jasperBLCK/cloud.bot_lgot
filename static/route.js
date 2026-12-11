// Визуальный слой «Маршрут»: линия маршрута на первом экране и слоты под фотографии.
// Логики анкеты здесь нет: модуль только рисует.
(function () {
  "use strict";

  const NS = "http://www.w3.org/2000/svg";
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  function buildHero(el, labels, doneCount, animate) {
    const width = Math.max(280, Math.round(el.clientWidth));
    const wide = width >= 720;
    const n = labels.length + 1; // остановки и финиш
    const pts = [];
    let height;
    if (wide) {
      height = 210;
      const pad = 64;
      for (let i = 0; i < n; i += 1) pts.push([pad + (i * (width - pad * 2)) / (n - 1), i % 2 ? 140 : 70]);
    } else {
      const gap = 58;
      height = 40 + gap * (n - 1) + 40;
      for (let i = 0; i < n; i += 1) pts.push([i % 2 ? width - 34 : 34, 40 + i * gap]);
    }
    let d = `M${pts[0][0]} ${pts[0][1]}`;
    for (let i = 1; i < n; i += 1) {
      const [x0, y0] = pts[i - 1];
      const [x1, y1] = pts[i];
      d += wide
        ? ` C${(x0 + x1) / 2} ${y0} ${(x0 + x1) / 2} ${y1} ${x1} ${y1}`
        : ` C${x0} ${(y0 + y1) / 2 + 6} ${x1} ${(y0 + y1) / 2 - 6} ${x1} ${y1}`;
    }
    const stops = labels
      .map((label, i) => {
        const [x, y] = pts[i];
        let tx = x;
        let ty = y;
        let anchor = "middle";
        if (wide) ty = i % 2 ? y + 36 : y - 24;
        else {
          tx = i % 2 ? x - 24 : x + 24;
          ty = y + 5;
          anchor = i % 2 ? "end" : "start";
        }
        return `<g class="route-stop${i < doneCount ? " is-done" : ""}" style="--i:${i}">
          <circle cx="${x}" cy="${y}" r="13"></circle>
          <text class="route-n" x="${x}" y="${y + 4}" text-anchor="middle">${i + 1}</text>
          <text x="${tx}" y="${ty}" text-anchor="${anchor}">${esc(label)}</text>
        </g>`;
      })
      .join("");
    const [fx, fy] = pts[n - 1];
    const fw = 118;
    const rx = wide ? fx - fw / 2 : fx - fw + 20;
    el.innerHTML = `<svg xmlns="${NS}" viewBox="0 0 ${width} ${height}" role="img" aria-label="Маршрут: ${labels.length} вопросов, в конце личный план">
      <path class="route-road" d="${d}" stroke-width="${wide ? 22 : 18}"></path>
      <path class="route-path" d="${d}" pathLength="1" stroke-width="5"></path>
      ${stops}
      <g class="route-finish" style="--i:${n - 1}">
        <rect x="${rx}" y="${fy - 19}" width="${fw}" height="38" rx="19"></rect>
        <text x="${rx + fw / 2}" y="${fy + 5}" text-anchor="middle">Ваш план</text>
      </g>
    </svg>`;
    el.classList.toggle("is-drawing", Boolean(animate));
  }

  let heroState = null;
  let resizeTimer = null;

  function hero(el, labels, doneCount) {
    if (!el) return;
    heroState = { el, labels, doneCount, width: el.clientWidth };
    buildHero(el, labels, doneCount, true);
  }

  window.addEventListener("resize", () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      if (!heroState || !heroState.el.isConnected) return;
      if (heroState.el.clientWidth === heroState.width) return;
      heroState.width = heroState.el.clientWidth;
      buildHero(heroState.el, heroState.labels, heroState.doneCount, false);
    }, 150);
  });

  // Слоты под фото. Пока в static/img лежит заглушка 1×1, остаётся нарисованная карта.
  const photoCache = {};

  function probe(name) {
    if (!photoCache[name]) {
      photoCache[name] = new Promise((resolve) => {
        const img = new Image();
        img.onload = () => resolve(img.naturalWidth > 8 && img.naturalHeight > 8);
        img.onerror = () => resolve(false);
        img.src = `/static/img/${name}.jpg`;
      });
    }
    return photoCache[name];
  }

  function photos(root) {
    (root || document).querySelectorAll("[data-photo]").forEach((el) => {
      const name = el.dataset.photo;
      probe(name).then((ok) => {
        if (!ok) return;
        el.style.backgroundImage = `url("/static/img/${name}.jpg")`;
        el.classList.add("has-photo");
      });
    });
  }

  window.Route = { hero, photos };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => photos(document));
  else photos(document);
})();
