"""Derive the worker's compact catalogue from the editor (no frontend mount in Celery)."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / 'backend/app/prompts/slide_catalog.json'


def extract():
    html = (ROOT / 'frontend/rokfor-documents.html').read_text()
    editor = json.loads(html.split('id="editor-template" type="application/json">')[1].split('</script>')[0])
    manifest = json.JSONDecoder().raw_decode(editor.split('id="rokfor-manifest">')[1].strip())[0]
    result = {}
    for t in manifest['templates']:
        fields, counts = {}, {}
        for name, spec in t['fields'].items():
            match = re.match(r'([a-z]+)_(\d+)', name)
            if match:
                group, n = match.groups()
                counts[group] = max(counts.get(group, 0), int(n))
            f = {k: v for k, v in spec.items() if k in ('type','description','minimum','maximum','pattern')}
            if f['type'] == 'string':
                f.update(maxLength=spec['recommended_chars'], maxLines=spec['max_lines_hint'])
            fields[name] = f
        result[t['id']] = dict(name=t['name'], purpose=t['use_when'], avoid=t['avoid_when'],
                               content=t['group'], fields=fields, required=list(fields), optional=[],
                               fixed_counts=counts, formula='formula' in fields, table=t['id']=='table',
                               images=sum(f['type']=='image' for f in fields.values()))
    return result


if __name__ == '__main__':
    TARGET.write_text(json.dumps(extract(), ensure_ascii=False, indent=2)+'\n')
