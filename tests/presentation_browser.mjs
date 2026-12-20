// Run with Node and Playwright installed. No backend, credentials or network required.
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import assert from 'node:assert/strict';
const {chromium}=createRequire(import.meta.url)('playwright');
const html=readFileSync(new URL('../frontend/rokfor-documents.html',import.meta.url),'utf8');
const editor=JSON.parse(html.split('id="editor-template" type="application/json">')[1].split('</script>')[0]);
const browser=await chromium.launch();
try{
  const page=await browser.newPage();
  await page.route('**/*',r=>r.fulfill({contentType:'text/html',body:editor}));
  await page.goto('http://localhost/');
  const result=await page.evaluate(async()=>{
    const limits=await measureSlideLimits();
    const deck={schema_version:'1.0.0',slides:[
      {id:'s1',template_id:'cover',fields:{title:'Площадь',subtitle:'Математика, 5 класс'},evidence:[]},
      {id:'s2',template_id:'formula_worked',fields:{title:'Площадь прямоугольника',formula:'S = a · b',variables:'a и b — длины сторон',solution_1_line:'a = 5 см',solution_2_line:'b = 3 см',solution_3_line:'S = 15 см²'},evidence:[]}
    ]};
    const doc=buildAIDeck(deck,{title:'Площадь'});
    const studio=document.createElement('div');document.body.append(studio);
    renderStudio(doc,studio);
    const f=studio.querySelector('.psframe [data-field="title"]');
    f.innerText='Площади';f.dispatchEvent(new Event('input',{bubbles:true}));
    const snapshot=JSON.parse(JSON.stringify(artifactContent(doc)));
    const reopened=snapshot.content.editor_state;
    const issues=await inspectPresentation(reopened);
    const bad=structuredClone(reopened);
    bad.blocks[0].model.fields.title='Прямоугольник '.repeat(60);
    const overflow=await inspectPresentation(bad);
    const published=await presentationPage(reopened);
    const pdf=await slideFile(reopened,false),ppt=await slideFile(reopened,true);
    return {limits,issues,overflow,title:reopened.blocks[0].model.fields.title,
      thumbs:studio.querySelectorAll('.psthumb').length,published:published.includes('Площади'),
      pdf:await pdf.slice(0,4).text(),ppt:await ppt.slice(0,2).text()};
  });
  console.log(JSON.stringify(result,null,2));
  assert.equal(result.title,'Площади');assert.equal(result.thumbs,2);assert(result.published);
  assert.equal(result.issues.length,0);assert(result.overflow.length>0);
  assert.equal(result.pdf,'%PDF');assert.equal(result.ppt,'PK');
}finally{await browser.close()}
