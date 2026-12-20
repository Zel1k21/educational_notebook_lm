"""Presentation contract shared with the editor via tests/sync_presentation.py."""
import json
import re
from pathlib import Path

CATALOG = json.loads((Path(__file__).resolve().parents[1] / 'prompts/slide_catalog.json').read_text())
# Generation jobs do not provide a persistent asset_id -> image catalogue.
AVAILABLE = {k: t for k, t in CATALOG.items() if not t['images']}
VERSION = '1.0.0'


def contract(limits=None):
    lines = ['Объект {"schema_version":"1.0.0","slides":[{"id":"s1","template_id":"cover",'
             '"fields":{"title":"Тема","subtitle":"Подзаголовок"},"evidence":[]}]}',
             'Уникальные id s1, s2 и т.д. Все перечисленные поля обязательны. '
             'После имени поля максимум символов/строк. Числа 0–100 без %. '
             'quiz_question требует correct_option (целое 1–4 на уровне слайда), '
             'сразу затем только {"id":"s3","template_id":"quiz_answer","reveal_of":"s2"} '
             'со ссылкой на id вопроса. Сумма долей donut_chart равна 100. '
             'Не используй изображения. evidence оставь пустым, не выдумывай ссылки.']
    for name, t in AVAILABLE.items():
        slots = [k + (' %s/%s' % (f['maxLength'], f['maxLines']) if f['type']=='string' else ' число')
                 for k, f in t['fields'].items()]
        if name == 'hierarchy':
            slots.append('в каждом category_N_items ровно две непустые строки')
        if isinstance(limits, dict) and isinstance(limits.get(name), dict):
            for k, f in t['fields'].items():
                n = limits[name].get(k)
                if type(n) is int and 0 < n < f.get('maxLength', 0):
                    slots[list(t['fields']).index(k)] = f"{k} {n}/{f['maxLines']}"
        lines.append(f"{name} — {t['purpose']} {t['avoid']} " + ', '.join(slots))
    return '\n'.join(lines)


def slide_schema(name, t):
    props = {'id': {'type':'string','pattern':'^[A-Za-z0-9_-]{1,64}$'}, 'template_id': {'const':name}}
    if name == 'quiz_answer':
        props['reveal_of'] = props['id']
    else:
        fields = {}
        for key, spec in t['fields'].items():
            if spec['type']=='string':
                fields[key] = {'type':'string', 'maxLength':spec['maxLength'], 'pattern':spec.get('pattern',r'\S')}
            else:
                fields[key] = {'type':'number','minimum':spec['minimum'],'maximum':spec['maximum']}
        props['fields'] = {'type':'object','properties':fields,'required':list(fields),'additionalProperties':False}
        props['evidence'] = {'type':'array','maxItems':0}
        if name == 'quiz_question':
            props['correct_option'] = {'type':'integer','minimum':1,'maximum':4}
    return {'type':'object','required':list(props),'properties':props,'additionalProperties':False}


BRANCHES = {k:slide_schema(k,t) for k,t in AVAILABLE.items()}


def check_deck(content, count=None, limits=None, *, generated=False):
    if not isinstance(content, dict) or content.get('schema_version') != VERSION:
        raise ValueError('Требуется schema_version 1.0.0 и шаблоны редактора')
    slides = content.get('slides')
    if not isinstance(slides, list) or not 1 <= len(slides) <= 30 or (count is not None and len(slides)!=count):
        raise ValueError(f'Количество слайдов должно быть {count or "от 1 до 30"}')
    seen = set()
    for i, slide in enumerate(slides):
        path = f'slides.{i}'
        if not isinstance(slide,dict) or not isinstance(slide.get('template_id'),str):
            raise ValueError(f'{path}: требуется template_id')
        name = slide['template_id']
        if name not in AVAILABLE or ((generated or count is not None) and (i==0) != (name=='cover')):
            raise ValueError(f'{path}: недопустимый шаблон, cover только первым')
        if not isinstance(slide.get('id'),str) or slide['id'] in seen:
            raise ValueError(f'{path}: нужен уникальный id')
        seen.add(slide['id'])
        if name=='quiz_answer':
            if not i or slides[i-1]['template_id']!='quiz_question' or slide.get('reveal_of')!=slides[i-1]['id']:
                raise ValueError(f'{path}: неверная ссылка на вопрос')
            continue
        fields = slide.get('fields')
        specs = AVAILABLE[name]['fields']
        if not isinstance(fields,dict) or fields.keys()!=specs.keys():
            raise ValueError(f'{path}: обязательные поля {list(specs)}')
        for k, f in specs.items():
            v = fields[k]
            if f['type']=='string':
                cap = f['maxLength']
                if isinstance(limits, dict) and isinstance(limits.get(name), dict):
                    n = limits[name].get(k)
                    if type(n) is int and n > 0:
                        cap = min(cap, n)
                if 'pattern' in f and (not isinstance(v, str) or not re.fullmatch(f['pattern'], v)):
                    raise ValueError(f'{path}.fields.{k}: нужно две строки')
                if not isinstance(v,str) or not v.strip() or len(v)>cap or len(re.split(r'\r\n?|\n', v))>f['maxLines']:
                    raise ValueError(f"{path}.fields.{k}: сократи без потери смысла до {cap} знаков, {f['maxLines']} строк")
            elif type(v) not in (int,float) or not f['minimum']<=v<=f['maximum']:
                raise ValueError(f'{path}.fields.{k}: ожидается число 0–100')
        if name=='donut_chart' and abs(sum(fields[f'part_{j}_value'] for j in range(1,5))-100)>.01:
            raise ValueError(f'{path}: сумма долей должна быть 100')
        if name=='quiz_question':
            if len({fields[f'option_{j}_text'].strip().casefold() for j in range(1,5)})!=4:
                raise ValueError(f'{path}: варианты должны различаться')
            if i+1==len(slides) or not isinstance(slides[i+1],dict) or slides[i+1].get('template_id')!='quiz_answer':
                raise ValueError('После quiz_question нужен quiz_answer')
