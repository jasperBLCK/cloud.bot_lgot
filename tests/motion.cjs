// Проверка WebGL и запасных режимов. Тестовые события аналитики не отправляются.
const assert = require("node:assert/strict");
const { chromium } = require("playwright-core");

async function check(browser, mode) {
  const page = await browser.newPage({ viewport: {width: 1896, height: 920} });
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.setDefaultTimeout(12000);
  await page.route("**/api/analytics/event", route => route.fulfill({status:200,json:{}}));
  await page.addInitScript(mode => {
    if(mode !== "worker") delete HTMLCanvasElement.prototype.transferControlToOffscreen;
    if(mode === "poster"){
      const context=HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext=function(type,...args) {
        return type.startsWith("webgl") ? null : context.call(this,type,...args);
      };
    }
  },mode);
  try {
    await page.goto(process.env.DEMO_URL || "http://127.0.0.1:8766/");
    const region=page.locator(".globe");
    const orbit=page.locator(".topic-0");
    const frame=()=>page.screenshot({clip:{x:650,y:170,width:600,height:95}});
    const sample=()=>orbit.evaluate(el=>el.style.transform);
    await page.waitForSelector(".choice:enabled");
    if(mode!=="poster") await page.waitForSelector(".globe.rendered");
    assert.equal(await region.evaluate(el=>el.classList.contains("rendered")), mode!=="poster");
    assert.equal(page.workers().some(w=>w.url().endsWith("orb-worker.js")), mode==="worker");
    assert.equal(await page.locator(".directory-top").evaluate(el=>el.clientWidth),1160);
    await page.click(".pause");
    await page.waitForTimeout(300);
    const paused=await frame(), position=await sample();
    await page.waitForTimeout(180);
    assert.deepEqual(await sample(),position);
    assert((await frame()).equals(paused),"Остановленная сфера сдвинулась");
    await page.click(".pause");
    await page.waitForTimeout(480);
    assert.notEqual(await sample(),position);
    if(mode!=="poster")assert(!(await frame()).equals(paused),"Блики остались на месте");
    await page.locator(".ticket").scrollIntoViewIfNeeded();
    await page.waitForSelector(".guide.present");
    const flip=()=>page.locator(".ticket").evaluate(async ticket=>{
      const before=ticket.textContent;
      ticket.focus();
      ticket.dispatchEvent(new KeyboardEvent("keydown",{key:"ArrowRight",bubbles:true}));
      const animations=ticket.getAnimations();
      await Promise.all(animations.map(a=>a.finished));
      return {changed:ticket.textContent!==before,animated:animations.length>0};
    });
    assert.deepEqual(await flip(),{changed:true,animated:true});
    await page.emulateMedia({reducedMotion:"reduce"});
    await page.locator(".pause").waitFor({state:"hidden"});
    await page.setViewportSize({width:390,height:844});
    await page.waitForTimeout(250);
    assert.deepEqual(await flip(),{changed:true,animated:false});
    const fixed=await sample();
    await page.waitForTimeout(160);
    assert.equal(await sample(),fixed);
    for(const el of await page.locator(".topic").all()){
      const box=await el.boundingBox();
      assert(box.x>=0 && box.x+box.width<=390);
    }
    await page.click(".topic-0");
    await page.waitForSelector(".catalog-row");
    await page.keyboard.press("Escape");
    await page.click("[data-action=start]");
    await page.waitForSelector(".q-title");
    await page.waitForFunction(()=>!document.querySelector(".globe"));
    await page.click(".topline [data-home]");
    await page.waitForSelector(mode==="poster"?".globe":".globe.rendered");
    assert.deepEqual(errors,[]);
    console.log("OK",mode);
  } finally {await page.close();}
}
(async()=>{
  const browser=await chromium.launch({
    executablePath:process.env.CHROMIUM || "/usr/bin/chromium",
    args:["--enable-unsafe-swiftshader"]
  });
  try {
    for(const mode of ["worker","main","poster"])await check(browser,mode);
  } finally {await browser.close();}
})();
