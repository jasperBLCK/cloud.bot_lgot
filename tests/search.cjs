// Проверка локального поиска без сервера и зависимостей браузера.
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const env={
  document:{querySelectorAll:()=>[],getElementById:()=>({}),addEventListener(){}},
  displayPrefs:{apply(){}},
  fetch(url) {
    // При подключении UI запрашивает только настройки деморежима.
    assert.equal(url,"/api/config");
    return Promise.resolve({json:()=>({})});
  },
};
vm.runInNewContext(fs.readFileSync(require.resolve("../static/ui.js"),"utf8"),env);
const items=require("../data/measures.json")
  .filter(m=>m.status==="published" && m.next_review_at>="2026-12-12")
  .map(measure=>({measure}));
const search=(query,category="",list=items)=>Array.from(env.filterMeasures(list,category,query),row=>row.measure.id);
const housing=["fed-housing-right","fed-housing-payment"];
assert.deepEqual(search(""),items.map(i=>i.measure.id));
for (const query of ["где жить?", "у меня нет своей квартиры", "Снимаю квартиру", "Мне негде жить", "Нужна помощь с жильём"]) {
  assert.deepEqual(search(query),housing,query);
}
for (const [query,id] of [
  ["проезд","smol-transport-benefit"],
  ["бесплатный автобус","smol-transport-benefit"],
  ["ИЩУ работу!","fed-unemployment-benefit"],
  ["Центр занятости","fed-unemployment-benefit"],
  ["Смоленская область","smol-transport-benefit"],
  ["пособие по безработице","fed-unemployment-benefit"],
  ["выплата на жилье","fed-housing-payment"],
  ["нужен юрист","fed-free-legal-aid"],
  ["отказали в жилье","fed-free-legal-aid"],
  ["деньги на учебники","fed-study-materials"],
  ["академический отпуск","fed-study-leave"],
]) assert.deepEqual(search(query),[id],query);
assert.equal(search("деньги на учёбу")[0],"fed-social-stipend");
assert.equal(search("учусь в колледже")[0],"fed-social-stipend");
assert.equal(search("стипендия","",[...items].reverse())[0],"fed-social-stipend");
assert.deepEqual(search("проезд","Учёба"),["smol-transport-benefit"]);
assert.deepEqual(search("юрист","Жильё"),[]);
assert.deepEqual(search("без результатов"),[]);
assert.deepEqual(search("нужен юрист","",[]),[]);
const renamed=[{measure:{...items[0].measure,id:"new-card",category:"Работа",title:"Вакансии",rules:{}}}];
assert.deepEqual(search("ищу работу","",renamed),["new-card"]);
assert.deepEqual(search("снимаю квартиру","",renamed),[]);
console.log("OK · поиск по ситуациям, порядок выдачи, темы, пустой каталог");
