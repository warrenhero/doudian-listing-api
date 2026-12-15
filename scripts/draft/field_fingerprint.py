"""Field fingerprint: stop writing when the Doudian page no longer matches the field rules. Pure functions."""
import hashlib
import json

# Type vocabulary mapping. Rule files use select (+ "multi": true), text, composition.
# Page discovery uses single / multi / search / text / composition.
#   rule select         -> single ; page single -> single
#   rule select + multi -> multi  ; page multi  -> multi
#   page search (searchable dropdown) is compatible with both single and multi, never with text.
#   page input/textarea -> text ; page select -> single
_PAGE_ALIAS = {'input': 'text', 'textarea': 'text', 'select': 'single'}


def _rule_type(f):
    if f.get('type') == 'select':
        return 'multi' if f.get('multi') else 'single'
    return f.get('type')


def _page_type(f):
    t = f.get('type')
    return _PAGE_ALIAS.get(t, t)


def _same_type(rule_t, page_t):
    return rule_t == page_t or (page_t == 'search' and rule_t in ('single', 'multi'))


def _opts(f):
    return sorted(f.get('options') or [])


def field_fingerprint(spec):
    items = sorted([f['label'], _rule_type(f), bool(f.get('required')), _opts(f)] for f in spec['fields'])
    raw = json.dumps(items, ensure_ascii=False, separators=(',', ':'))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:16]


def compare_page(page_fields, spec):
    page = {f['label']: f for f in page_fields}
    rules = {f['label']: f for f in spec['fields']}
    missing = [l for l in rules if l not in page]
    unexpected = [l for l, f in page.items() if l not in rules and f.get('required')]
    changed = []
    for label, rf in rules.items():
        pf = page.get(label)
        if pf is None:
            continue
        if not _same_type(_rule_type(rf), _page_type(pf)):
            changed.append({'label': label, 'what': f'type {_rule_type(rf)} -> {_page_type(pf)}'})
        if bool(rf.get('required')) != bool(pf.get('required')):
            changed.append({'label': label, 'what': f"required {bool(rf.get('required'))} -> {bool(pf.get('required'))}"})
        # composition options live in nested modules; not comparable here
        if rf.get('type') != 'composition' and _opts(rf) != _opts(pf):
            ro, po = set(_opts(rf)), set(_opts(pf))
            changed.append({'label': label, 'what': f'options +{sorted(po - ro)} -{sorted(ro - po)}'})
    return {'match': not (missing or unexpected or changed), 'missing_labels': missing,
            'unexpected_required': unexpected, 'changed': changed}
