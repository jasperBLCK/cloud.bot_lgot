// Проверяем те же пять слайдов на сервере и при полном отключении сети.
const assert=require("node:assert/strict");
const fs=require("node:fs/promises");
const {resolve}=require("node:path");
const {pathToFileURL}=require("node:url");
const {chromium}=require("playwright-core");

async function check(browser,url,width){
  const local=url.startsWith("file:");
  const page=await browser.newPage({viewport:{width,height:width>500?900:844},reducedMotion:"reduce"});
  const errors=[];
  page.on("pageerror",error=>errors.push(error.message));
  page.on("console",message=>{if(message.type()==="error")errors.push(message.text().slice(0,200));});
  if(local)await page.context().setOffline(true);
  async function save(button){
    const [download]=await Promise.all([page.waitForEvent("download"),page.click(button)]);
    return fs.readFile(await download.path());
  }
  async function next(i){
    await page.keyboard.press("ArrowRight");
    await page.waitForSelector('body[data-scene="'+i+'"]');
    assert.equal(new URL(page.url()).hash,"#"+i);
    assert.equal(new URL(page.url()).pathname,new URL(url).pathname);
    assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth && document.body.scrollHeight<=innerHeight+2));
  }
  try{
    await page.goto(url);
    await page.evaluate(()=>document.fonts.ready);
    assert.equal(await page.locator("section").count(),5);
    await next(2);
    await page.fill(".search input","нужен юрист");
    assert.match(await page.getAttribute(".ticket img","alt"),/юридич/);
    for(const id of ["work","home","legal"]){
      await page.click("[data-file="+id+"]");
      assert.equal((await save("#save")).subarray(0,8).toString("hex"),"89504e470d0a1a0a");
    }
    await next(3);
    await page.click("[data-case=work]");
    assert.match(await page.textContent(".scenario strong"),/4 меры/);
    await page.click("[data-case=study]");
    assert.match(await page.textContent(".scenario strong"),/8 мер/);
    await next(4);
    await page.click(".visit .topics button:nth-child(2)");
    assert.match(await page.textContent("blockquote"),/документов/);
    const reminder=(await save("#calendar")).toString("utf8");
    assert.match(reminder,/BEGIN:VALARM/);
    assert.doesNotMatch(reminder,/стипенд|сирот|пособи|Артём/i);
    await next(5);
    for(const id of ["fund-map","fund-law","fund-qr"]){
      await page.click("[aria-controls="+id+"]");
      await page.waitForSelector("#"+id);
    }
    assert.equal(await page.getAttribute(".qr","href"),"https://sphera.makhkets.ru/");
    assert.deepEqual(errors,[]);
    console.log("OK",local?"offline":"server",width);
  } finally {await page.close();}
}
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM || "/usr/bin/chromium"});
  try{
    await check(browser,"http://127.0.0.1:8766/present",1440);
    const filename=process.argv[2]||"presentation/index.html";
    await check(browser,pathToFileURL(resolve(filename)).href,390);
  } finally {await browser.close();}
})();
