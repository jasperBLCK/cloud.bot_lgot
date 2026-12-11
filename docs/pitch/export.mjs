// Exports the HTML sources. For PDF the only dependency is Playwright with Chromium.
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { readFile, mkdir } from 'node:fs/promises';
const require = createRequire(import.meta.url);
const { chromium } = require('playwright');
const root = path.dirname(fileURLToPath(import.meta.url));
const dest = path.resolve(process.env.OUTPUT_DIR || root);
await mkdir(dest, {recursive:true});
const browser = await chromium.launch({executablePath:process.env.CHROMIUM || undefined});
const page = await browser.newPage({viewport:{width:1280, height:720}});
const filteredArt = new Map();
let layout;
try {
  await page.emulateMedia({media:'print'});
  for (const name of ['MVP','slides']) {
    await page.goto(pathToFileURL(path.join(root,name+'.html')).href);
    await page.evaluate(() => document.fonts.ready);
    const missing = await page.evaluate(() => Array.from(document.images).filter(img=>!img.naturalWidth).map(img=>img.src));
    if (missing.length) throw Error('Нет изображений: '+missing.join(', '));
    if (name==='slides') {
      layout = await page.evaluate(()=> {
        const color = rgb=>'#'+rgb.match(/\d+/g).slice(0,3).map(n=>(+n).toString(16).padStart(2,'0')).join('');
        return [...document.querySelectorAll('section')].map(section=>({
          fill:color(getComputedStyle(section).backgroundColor),
          items:[...section.children].filter(element=>element.tagName!=='CANVAS').map(element=>{
            const style=getComputedStyle(element);
            const {left,top,width,height}=element.getBoundingClientRect();
            const relativeTop=top-section.getBoundingClientRect().top;
            if (left<0||relativeTop<0||relativeTop+height>721||left+width>1281||element.scrollWidth>width+1)
              throw Error('Элемент вне слайда: '+element.outerHTML);
            if (element.innerText?.trim() && style.color === getComputedStyle(section).backgroundColor)
              throw Error('Текст сливается с фоном: '+element.innerText);
            return {
              position:{left,top:relativeTop,width,height},
              center:style.textAlign==='center',text:element.innerText, href:element.href, src:element.src, alt:element.alt, round:element.classList.contains('phone'),
              filterClass:style.filter!=='none' && element.tagName==='IMG' ? element.className : null,
              size:parseFloat(style.fontSize), bold:parseInt(style.fontWeight)>=600, color:color(style.color), line:parseFloat(style.lineHeight)
            };
          })
        }));
      });
    } else {
      const px=await page.locator('article').evaluate(el=>el.offsetHeight);
      if (px>1120) throw Error('Описание не помещается на странице А4.');
    }
    await page.pdf({path:path.join(dest,name+'.pdf'),printBackground:true,preferCSSPageSize:true,tagged:true});
    // Let Chromium apply the site's colour filter to transparent glass icons in PowerPoint too.
    if (name==='slides' && process.argv.includes('--pptx')) {
      await page.addStyleTag({content:'body{background:transparent!important} main{display:none!important}'});
      for (const {src,filterClass} of layout.flatMap(s=>s.items)) {
        if (!filterClass || filteredArt.has(src)) continue;
        const size = filterClass==='orb' ? 1200 : 400;
        await page.setViewportSize({width:1280,height:Math.max(720,size)});
        await page.evaluate(async ({src,filterClass,size})=>{
          const icon = document.createElement('img');
          icon.className=filterClass;
          icon.src=src;
          icon.style.cssText='display:block;width:'+size+'px;height:'+size+'px';
          document.body.append(icon);
          await icon.decode();
        },{src,filterClass,size});
        filteredArt.set(src,await page.screenshot({clip:{x:0,y:0,width:size,height:size},omitBackground:true}));
        await page.locator('body > img').evaluate(img=>img.remove());
      }
    }
  }
} finally { await browser.close(); }

if (process.argv.includes('--pptx')) {
  const { Presentation, PresentationFile } = await import(require.resolve('@oai/artifact-tool'));
  const sharp = require('sharp');
  const deck = Presentation.create({slideSize:{width:1280,height:720}});
  const lines=(await readFile(path.join(root,'README.md'),'utf8')).split('## Выступление')[1].split('## Возможные вопросы')[0];
  const notes=lines.split(/^### /m).slice(1).map(s=>s.trim().replaceAll('*',''));
  const refs=[
    'Бриф фонда «Дети наши». Иллюстрации и знак из проекта «Сфе́ра».',
    'Сюжет вымышлен. Исходная ситуация из брифа, пример Артёма из демонстрационного набора.',
    'Веб-версия «Сфе́ра», поиск по фразе «ищу работу» и анкета. Демонстрация по адресу http://127.0.0.1:8765/ на компьютере с запущенным приложением.',
    'Веб-версия «Сфе́ра», план Артёма и памятка о стипендии. Карточка fed-social-stipend из data/measures.json.',
    'Демонстрационный пример Марии. Правила из app/engine.py. Синтетические проверки в tests/scenarios.py.',
    'Код проверки в app/legal.py и app/citations.py. Пример smol-housing-rent-comp из data/measures.json. Официальный портал https://pravo.gov.ru/.',
    'Предлагаемые критерии из раздела «Критерии готовности и приёмки» брифа на MVP. Данные технической проверки в docs/TESTS.md. Результатов пользовательского пилота пока нет.'
  ];
  for (const [i,{fill,items}] of layout.entries()) {
    const slide=deck.slides.add();
    slide.background.fill=fill;
    slide.speakerNotes.text=notes[i]+'\n\n'+refs[i];
    for (const item of items) {
      const {position,src,text,href,alt,round,size,bold,color,line,center}=item;
      if (src) {
        const bytes=filteredArt.get(src) || await sharp(fileURLToPath(src), {density:180}).png().toBuffer();
        slide.images.add({blob:bytes,contentType:'image/png',fit:'contain',position,
          alt:alt||'Иллюстрация проекта «Сфе́ра»',...(round?{geometry:'roundRect',borderRadius:24}:{})});
        continue;
      }
      const scale=size>=50?0.93:0.97;
      const fontSize=size*scale;
      const box=slide.shapes.add({geometry:'textbox',name:text.split('\n')[0],
        position:{...position,width:Math.min(1260-position.left,position.width+8),height:position.height+8},
        fill:'none',line:{fill:'none',width:0},...(href?{hyperlink:{uri:href,isExternal:true}}:{})});
      box.text=text;
      box.text.style={typeface:'Arial',fontSize,bold,color,wrap:'none',alignment:center?'center':'left',autoFit:'none',verticalAlignment:'top',
        insets:0,lineSpacing:line/(fontSize*1.14),...(href?{underline:'sng'}:{})};
    }
  }
  await (await PresentationFile.exportPptx(deck)).save(path.join(dest,'slides.pptx'));
}
