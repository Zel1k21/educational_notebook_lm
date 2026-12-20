import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const read = file => readFileSync(new URL("../frontend/" + file, import.meta.url), "utf8");
const html = read("rokfor-documents.html");
// Compile the complete script, including its HTML-producing template literals.
const source = html.slice(html.indexOf("<script>", html.indexOf('id="editor-template"')) + 8, html.lastIndexOf("</script>"));
new vm.Script(source);
const part = (a,b) => source.slice(source.indexOf(a),source.indexOf(b,source.indexOf(a)));
const context = vm.createContext({console});
vm.runInContext(part("const subjects = {}", "const views =") +
    part("const curriculumCache", "function createClass()") +
    part("function addServerTopic(", "async function loadHierarchy()") +
    part("async function addLessonFolder(", "function newButton("), context);
const {curriculumKey,topicMatches,topicWords} = context;
const data = {}, ids = new Set();
const counts = {math5:25,math6:34,algebra7:24,algebra8:24,algebra9:29,
    geometry7:11,geometry8:14,geometry9:11,probability7:4,probability8:10,probability9:11};
for (const [key,count] of Object.entries(counts)) {
    const raw = read("curriculum/"+key+".json");
    assert(!/[\uE000-\uF8FF]|ОБЩЕЕ КОЛИЧЕСТВО|Федеральная рабочая программа \|/.test(raw));
    const {topics,outcomes,plan} = JSON.parse(raw);
    data[key] = topics;
    assert.equal(new Set(topics.map(t=>t.content_code)).size,count);
    const titles = new Set();
    assert.equal(plan.reduce((n,b)=>n+b.hours,0), {math:170,algebra:102,geometry:68,probability:34}[key.slice(0,-1)]);
    let last = -1;
    for (const t of topics) {
        assert.equal(curriculumKey(t.grade+" класс",t.subject),key);
        assert(t.id.startsWith(key.slice(0,-1)+"-"+t.grade+"-") && !ids.has(t.id));
        assert(t.prerequisites.every(id=>ids.has(id)));
        ids.add(t.id);
        const name = t.title.toLowerCase().replaceAll("ё","е");
        assert(name.length<=80 && !titles.has(name),name);
        titles.add(name);
        const idx = plan.findIndex(b=>b.name===t.subsection);
        assert(idx>=last && idx>=0);
        last=idx;
        assert(t.learning_outcomes.length && t.learning_outcomes.every(k=>outcomes[k]?.text));
        assert(t.learning_activities.length && t.learning_activities.every(k=>plan[idx].activities[k]?.text));
        assert(t.official_content && t.source_page>=109 && t.source_page<=137 && t.hours===null);
        assert(topicMatches(t,topicWords("")) && topicMatches(t,topicWords(t.title)));
    }
}
for (const [key,q,expected] of [
    ["math5","дробями сложение","Сложение обыкновенных дробей"],["math5","ОБЪЕМ","Объём куба"],
    ["math6","НОК","Наименьшее общее кратное"],["math6","%","Понятие процента"],
    ["geometry8","a^2+b^2=c^2","Теорема Пифагора"],["probability9","!","Факториал"],
    ["algebra8","√х","График функции y = √x"],["algebra7","модуль","График функции y = |x|"],
    ["probability7","медиан","Медиана набора данных"]]) {
    assert(data[key].some(t=>t.title===expected && topicMatches(t,topicWords(q))),q);
}
assert.equal(curriculumKey("6 класс","Вероятность и статистика"),null);
assert.equal(curriculumKey("7 класс","Математика"),null);
const noop=()=>{};
const el=()=>({setAttribute:noop,removeAttribute:noop,focus:noop,setSelectionRange:noop,
    scrollIntoView:noop,click(){this.onclick()}});
const input=el(),button=el(),options={...el(),children:[],style:{removeProperty:noop},
    clientHeight:1,scrollHeight:0,replaceChildren(){this.children=[]},append(row){this.children.push(row)}};
const form={querySelector:q=>q==="input"?input:button};
const dialog={querySelector:q=>q==="form"?form:q==="#lesson-options"?options:el(),
    showModal(){this.open=true},close(){this.open=false},addEventListener:noop};
const projects=[],requests=[];
Object.assign(context,{$:()=>dialog,icon:noop,document:{createElement:el},ResizeObserver:class{observe(){}},
    fetch:async url=>({ok:true,json:()=>JSON.parse(read(url.slice(1)))}),
    ensureWorkspace:async()=>1,api:async (_,args)=>{const body=JSON.parse(args.body);requests.push(body);return {...body,id:requests.length}},
    projects,localProjectMetadata:new Map(),persist:noop,renderNav:noop,render:noop,openProject:noop});
for(const custom of [false,true]){
    context.createProject("probability8");
    await new Promise(resolve=>setImmediate(resolve));
    assert.deepEqual(options.children.map(r=>r.textContent), data.probability8.map(t=>t.title));
    input.onkeydown({key:"ArrowDown",preventDefault:noop});
    input.onkeydown({key:"Enter",preventDefault:noop});
    if(custom){input.value="Моя тема";input.oninput()}
    await form.onsubmit({preventDefault:noop});
    const expected=custom?null:data.probability8[0].id;
    assert.equal(requests.at(-1).curriculum_topic_id,expected);
    assert.equal(projects[0].curriculumTopicId,expected);
}
assert.equal(context.addServerTopic({id:999,name:"Старый урок"},"math5",1).curriculumTopicId,null);
console.log("OK",Object.keys(counts).length,"courses,",ids.size,"topics");
