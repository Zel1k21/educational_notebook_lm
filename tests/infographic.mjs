import fs from 'node:fs';
import vm from 'node:vm';
import assert from 'node:assert/strict';
const html=fs.readFileSync(new URL('../frontend/rokfor-documents.html',import.meta.url),'utf8');
const h=JSON.parse(html.split('id="editor-template" type="application/json">')[1].split('</script>')[0]);
const slice=(a,b)=>h.slice(h.indexOf(a),h.indexOf(b,h.indexOf(a)));
let id=0;
const context={uid:()=>String(++id),structuredClone,state:{documents:[]},
  normalizeLessonMath:v=>v,activate:()=>{},save:()=>{},renderTabs:()=>{},
  window:{},escape:v=>String(v??'')};
vm.createContext(context);
vm.runInContext(slice('function igRender','function igBuild')+slice('function igLayouts','function igImport')+
  slice('function igVisual','window.importInfographic=')+
  slice('function artifactContent','function queueArtifactSave')+
  slice('function importBackendArtifact','function createDocument'),context);
for(const type of ['comparison','steps','timeline','cause_effect','cycle','hierarchy','bars','pie']){
  const chart=['bars','pie'].includes(type);
  const items=[{title:'A',text:'First',...(chart?{value:3,evidence:'A: 3'}:{})},
               {title:'B',text:'Second',...(chart?{value:2,evidence:'B: 2'}:{})}];
  context.importBackendArtifact('infographic',{id:'x',revision:1,title:'Lesson',content:{type,items}});
  const doc=context.state.documents.at(-1);
  const saved=JSON.parse(JSON.stringify(context.artifactContent(doc).content));
  assert.equal(saved.type,type);
  assert.deepEqual(saved.items,items);
  assert.ok(context.igVisual(doc,[]).includes('A'));
  context.importBackendArtifact('infographic',{id:'x',revision:2,title:'Lesson',content:saved});
  assert.equal(context.state.documents.at(-1).visual,type);
}
context.importBackendArtifact('infographic',{id:'old',title:'Old',content:{sections:[{heading:'A',text:'B'}]}});
assert.equal(context.artifactContent(context.state.documents.at(-1)).content.sections[0].heading,'A');
assert.throws(()=>context.igBuild({title:'Bad',type:'pie',items:[{label:'A',value:0}]}));
console.log('Infographic frontend round trips: 8 types and legacy OK');
