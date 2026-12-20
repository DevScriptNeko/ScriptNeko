"""Opt-in DOM contract 2 for theme API 4; static diagnostics, not a sandbox.

Keep the contract versioned independently from CSS and page layout. Jinja
branches are checked as source; rendered role/state behavior needs UI tests.
"""
from html.parser import HTMLParser
import json
from pathlib import Path
import re

from jinja2 import Environment, meta
from scriptneko.resources import application_root

ROOT = application_root()


class Markup(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.elements, self.slots, self.scripts, self.handlers = {}, set(), [], []
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.handlers.extend(value for key, value in attrs.items() if key.startswith('on') and value)
        identity = attrs.get('id', '')
        if identity and '{{' not in identity:
            self.elements[identity] = {'tag': tag, **{key: attrs[key] for key in
                ('name', 'type', 'aria-controls') if key in attrs}}
        if attrs.get('data-ui-slot'):
            self.slots.add(attrs['data-ui-slot'])
        if tag == 'script' and attrs.get('src'):
            match = re.search(r"filename=['\"]([^'\"]+)['\"]", attrs['src'])
            if match:
                self.scripts.append(match[1])


class _SourceCache:
    """One validation call's source/parse results; never a package trust cache."""
    def __init__(self):
        self.environment = Environment()
        self.parsed = {}

    def read(self, path):
        # Keep the original open/read semantics for every requested path.
        # Reuse parsing only while that resolved file's bytes are unchanged.
        source = path.read_text(encoding='utf-8')
        key = path.resolve()
        if key not in self.parsed or self.parsed[key][0] != source:
            references = tuple(meta.find_referenced_templates(self.environment.parse(source)))
            self.parsed[key] = source, references
        return self.parsed[key]


def expanded_source(root, name, chain=(), *, _sources=None):
    key = (root.resolve(), name)
    if key in chain or len(chain) > 30:
        raise ValueError('Cyclic or overly deep theme includes')
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError('Missing template or include outside package: ' + name)
    sources = _sources if _sources is not None else _SourceCache()
    source, references = sources.read(path)
    host = []
    expanded = source
    for reference in references:
        if reference is None:
            raise ValueError('DOM contract requires literal template references')
        if reference.startswith('@host/'):
            host.append(reference)
            continue
        child_root, child_name = root, reference
        if reference.startswith('neko/'):
            child_root, child_name = ROOT / 'appearance/neko', reference[5:]
        child, dependencies = expanded_source(child_root, child_name, chain + (key,), _sources=sources)
        expanded += '\n' + child
        host.extend(dependencies)
    return expanded, host


def validate_package(root, manifest):
    if manifest.get('dom_contract') != 2 or type(manifest.get('dom_contract')) is not int:
        raise ValueError('Unsupported DOM contract; expected 2')
    if manifest.get('api_version') != 4:
        raise ValueError('DOM contract 2 requires theme API 4')
    contract = json.loads((ROOT / 'schemas/theme-dom-v2.json').read_text(encoding='utf-8'))
    errors = []
    # Includes must be loadable by the actual registry, not merely readable by
    # this static scanner. Otherwise a valid-looking package can render a 500.
    declared = set(manifest.get('templates', []))
    sources = _SourceCache()
    for template in declared:
        _, references = sources.read(root / template)
        for reference in references:
            if reference and not reference.startswith(('@host/', 'neko/')) and reference not in declared:
                errors.append(f'{template}: undeclared template include: {reference}')
    if not set(contract['assets']).issubset(manifest.get('assets', [])):
        errors.append('Declare theme.css and overlay-editor.css assets')
    for name, page in contract['pages'].items():
        if name not in manifest.get('templates', []):
            errors.append('Missing template: ' + name)
            continue
        source, host = expanded_source(root, name, _sources=sources)
        markup = Markup(source)
        if name == 'editor.html':
            actions = set(contract['editor_actions'])
            for handler in markup.handlers:
                used = set(re.findall(r'ScriptNekoEditor\.actions\.([A-Za-z_$][\w$]*)\s*\(', handler))
                if used - actions:
                    errors.append(f'{name}: unknown editor actions: {sorted(used - actions)}')
                for action in actions:
                    if re.search(r'(?<![\w.])' + re.escape(action) + r'\s*\(', handler):
                        errors.append(f'{name}: use ScriptNekoEditor.actions.{action}; legacy globals are unavailable')
        for identity, attributes in page['elements'].items():
            actual = markup.elements.get(identity, {})
            if any(actual.get(key) != value for key, value in attributes.items()):
                errors.append(f'{name}: #{identity} requires {attributes}')
        for slot in page['slots']:
            if slot not in markup.slots:
                errors.append(f'{name}: missing data-ui-slot="{slot}"')
        if host != page['host_includes']:
            errors.append(f'{name}: host includes or their order differ from DOM contract 2')
        if markup.scripts != page['scripts']:
            errors.append(f'{name}: shared scripts or their order differ from DOM contract 2')
    if errors:
        raise ValueError('\n'.join(errors))
