"""Offline checks. Run with python3 tests/presentation_contract.py (also uses Node)."""
import copy
import json
import subprocess
import sys
from sync_presentation import ROOT, extract

sys.path.insert(0, str(ROOT / 'backend'))
from app.services.presentation import AVAILABLE, CATALOG, check_deck, contract
from app.services.pedagogy import check
from app.services.prompt_loader import build_prompt

assert extract() == CATALOG and len(CATALOG) == 36 and len(AVAILABLE) == 32
assert 'title 17/2' in contract({'cover': {'title': 17}})
prompt = build_prompt('presentation', {'slide_count':12,'curriculum_context':{}},'Площади')['user_prompt']
assert 'Самостоятельно выбери' in prompt and 'slide_count' not in prompt and 'ровно 12' not in prompt
slides = []
for i, (name, t) in enumerate(AVAILABLE.items()):
    slide = dict(id=f's{i}', template_id=name)
    if name == 'quiz_answer':
        slide['reveal_of'] = slides[-1]['id']
    else:
        slide.update(evidence=[], fields={})
        for k, f in t['fields'].items():
            slide['fields'][k] = (25 if f['type']=='number' else 'Луч\nУгол' if 'pattern' in f
                                  else 'Ответ '+k[7] if k.startswith('option_') else 'Угол')
        if name == 'quiz_question':
            slide['correct_option'] = 1
    slides.append(slide)

decks = [dict(schema_version='1.0.0', slides=slides[:25]),dict(schema_version='1.0.0', slides=slides[:1]+slides[25:])]
for d in decks:
    check_deck(d, generated=True)
    check('presentation',d)
for loc, k, value in [(0,'template_id','invalid'),(0,'fields',{}),(0,'id','s1'),(0,'fields',{'title':'А'*41,'subtitle':'Б'}),
                      (0,'fields',{'title':'А\nБ\nВ','subtitle':'Б'}),(0,'fields',{'title':'А','subtitle':'Б','extra':1}),
                      (0,'template_id','text_image'),(0,'fields',{'title':'2 · 3 = 5','subtitle':'Б'}),
                      (0,'fields',{'title':'  ','subtitle':'Б'}),(0,'fields',{'title':11,'subtitle':'Б'}),
                      (0,'fields',{'title':'А','subtitle':'Б'*84})]:
    d=copy.deepcopy(decks[0])
    d['slides'][loc][k]=value
    try:
        check_deck(d,len(d['slides']))
        check('presentation',d)
    except ValueError:
        continue
    raise AssertionError((k,value))

html=(ROOT/'frontend/rokfor-documents.html').read_text()
ed=json.loads(html.split('id="editor-template" type="application/json">')[1].split('</script>')[0])
runtime=ed.split('<script id="rokfor-runtime">')[1].split('</script>')[0]
data={k:ed.split('id="'+k+'">')[1].split('</script>')[0] for k in ('rokfor-manifest','rokfor-schema')}
js='const window={}, data='+json.dumps(data)+', document={getElementById:k=>({textContent:data[k]})};\n'+runtime
js+='\nconst RokforTemplates=window.RokforTemplates,decks='+json.dumps(decks)+';\n'
js+=ed[ed.index('function artifactContent('):ed.index('function queueArtifactSave(')]
js+="""
for(const d of decks){
 const errors=RokforTemplates.validateDeck(d);
 if(errors.length)throw Error(errors.join(' '));
 const doc={title:'Урок',kind:'presentation',blocks:d.slides.map(model=>({kind:'text',model}))};
 doc.blocks[0].model.fields.title='Изменённая тема';
 const saved=JSON.parse(JSON.stringify(artifactContent(doc).content));
 if(JSON.stringify(saved.slides)!==JSON.stringify(d.slides)||saved.editor_state.blocks[0].model.fields.title!=='Изменённая тема')throw Error('roundtrip');
}
const old=artifactContent({title:'Урок',kind:'presentation',blocks:[{kind:'text',value:'Заголовок\\nТекст'}]});
if(old.content.slides[0].body!=='Текст')throw Error('legacy');
"""
subprocess.run(['node'],input=js,text=True,check=True)
print('32 templates, 11 negative cases, legacy serialization and structured edit roundtrip OK')
