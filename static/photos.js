// Фото-слоты: если в static/img/ лежит настоящий снимок, показываем его поверх нарисованной сцены.
// Файл-заглушка (1×1 px) или отсутствующий файл оставляют сцену как есть.
(() => {
  "use strict";
  const root = document.documentElement;
  ["hero", "hero-mobile", "plan", "cabinet", "analytics"].forEach((name) => {
    const url = `/static/img/${name}.jpg`;
    const img = new Image();
    img.onload = () => {
      if (img.naturalWidth < 200) return;
      root.style.setProperty(`--photo-${name}`, `url("${url}")`);
      root.classList.add(`has-photo-${name}`);
    };
    img.onerror = () => {};
    img.src = url;
  });
})();
