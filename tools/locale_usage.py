"""Find host locale usage conservatively without executing runtime source code.

Literal maps, DOM bindings and translation wrapper calls are static evidence.
Dynamic families are kept and reported separately; absence of a simple grep hit
is never sufficient to remove a key.
"""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import re
import subprocess

from source_snapshot import source_files

ROOT = Path(__file__).resolve().parents[1]
ATTR = re.compile(r'''data-i18n(?:-placeholder|-title|-aria-label|-label|-data-label)?\s*=\s*["']([^"']+)["']''')
TOKEN = re.compile(r'(?<![\w.])(?:[A-Za-z_][A-Za-z0-9_-]*\.)+[A-Za-z_][A-Za-z0-9_-]*(?![\w.])')


def runtime_files(root: Path) -> list[Path]:
    """Use the same reviewed inventory as the source distribution."""
    files = source_files(root)
    return [file for file in files if file.suffix in {'.js', '.py', '.html'}
            and not file.name.endswith('.min.js')
            and file.relative_to(root).parts[0] not in {'tools', 'tests', 'docs'}]


def python_usage(source: str, file: str, keys: set[str]) -> dict:
    result = {'references': [], 'families': [], 'forwarders': [], 'errors': []}
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        result['errors'].append({'file': file, 'line': error.lineno, 'error': str(error)})
        return result

    def patterns(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return [node.value]
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return [left + right for left in patterns(node.left) for right in patterns(node.right)]
        if isinstance(node, ast.IfExp):
            return patterns(node.body) + patterns(node.orelse)
        if isinstance(node, ast.JoinedStr):
            values = ['']
            for item in node.values:
                values = [left + right for left in values for right in patterns(item)]
            return values
        return ['*']

    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in keys:
            result['references'].append({'file': file, 'line': node.lineno, 'pattern': node.value,
                                         'key': node.value, 'kind': 'python-literal-map-or-argument'})
        if not isinstance(node, ast.Call) or not node.args:
            continue
        name = ast.unparse(node.func)
        if name not in {'tr', 'self.tr'} and not name.endswith(('localizations.text', 'localization.text')):
            continue
        for pattern in patterns(node.args[0]):
            evidence = {'file': file, 'line': node.lineno, 'pattern': pattern, 'kind': 'python-translation-call'}
            if '*' in pattern:
                result['forwarders' if pattern == '*' else 'families'].append(evidence)
            else:
                result['references'].append(dict(evidence, key=pattern))
    return result


def html_usage(source: str, file: str, keys: set[str]) -> dict:
    result = {'references': [], 'families': [], 'forwarders': [], 'errors': []}
    for match in TOKEN.finditer(source):
        if match[0] in keys:
            result['references'].append({'file': file, 'line': source[:match.start()].count('\n') + 1,
                                         'key': match[0], 'pattern': match[0], 'kind': 'html-or-jinja-binding'})
    for match in ATTR.finditer(source):
        if '{' not in match[1] and '$' not in match[1]:
            result['references'].append({'file': file, 'line': source[:match.start()].count('\n') + 1,
                                         'key': match[1], 'pattern': match[1], 'kind': 'html-attribute'})
        elif '{{' in match[1] and '{%' not in match[1]:
            # Jinja builds labels such as moduleAccess.module.{{ code }}.
            # Keep the anchored family; never execute a template or conclude
            # that a dynamic key is unused simply because it is not literal.
            pattern = re.sub(r'\{\{.*?\}\}', '*', match[1])
            if pattern != '*' and re.fullmatch(r'[\w.*-]+', pattern):
                result['families'].append({'file': file, 'line': source[:match.start()].count('\n') + 1,
                                           'pattern': pattern, 'kind': 'jinja-attribute-family'})
    return result


def bounded_domains(root: Path) -> dict[tuple[str, str, str], dict]:
    """Derive closed dynamic labels from their actual protocol declarations.

    A broad translator prefix includes states as well as ordinary captions. Its
    state renderer must not accidentally keep obsolete captions forever. These
    two expression bindings are reviewed application contracts; values come
    from runtime validators, never from a separately maintained enum list.
    If a source contract changes, the conservative family remains untouched.
    """
    path = root / 'static/workspace-translator.js'
    if not path.exists():
        return {}
    source = path.read_text(encoding='utf-8-sig')
    compact = re.sub(r'\s+', '', source)
    domains = {}
    label = "conststateLabel=state=>state==='not_started'?'notStarted':state==='export_pending'?'exportPending':state;"
    states = re.search(r'const\s+states\s*=\s*(\[[^\]]+\])', source)
    workflow = root / 'src/scriptneko/services/file_workflow.py'
    if label in compact and states and workflow.exists():
        statuses = None
        for node in ast.walk(ast.parse(workflow.read_text(encoding='utf-8-sig'))):
            if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == 'STATUSES' for target in node.targets):
                statuses = ast.literal_eval(node.value)
        if statuses and all(isinstance(value, str) for value in statuses):
            job_states = ast.literal_eval(states[1])
            keys = sorted({'v3.translator.' + {'not_started': 'notStarted', 'export_pending': 'exportPending'}.get(value, value)
                           for value in [*job_states, *statuses, 'not_started', 'missing']})
            domains[('static/workspace-translator.js', 'v3.translator.*', 'text(stateLabel(fileState))')] = {
                'keys': keys, 'evidence': ['static/workspace-translator.js:states/stateLabel',
                                         'src/scriptneko/services/file_workflow.py:STATUSES'],
                'reason': 'AI job states, file workflow states, missing file and not-started sentinels'}
    attempts = re.search(r'''(\[["'][^\]]+\])\.includes\(String\(item\.state\)\)''', source)
    if attempts:
        values = ast.literal_eval(attempts[1])
        if isinstance(values, list) and all(isinstance(value, str) for value in values):
            domains[('static/workspace-translator.js', 'v3.translator.attempt**',
                     "text('attempt'+item.state[0].toUpperCase()+item.state.slice(1))")] = {
                'keys': ['v3.translator.attempt' + value[0].upper() + value[1:] for value in values],
                'evidence': ['static/workspace-translator.js:translation-attempts response state validator'],
                'reason': 'Only validated translation-attempt states reach the dynamic caption'}
    return domains


def analyse(root: Path, english: dict[str, str], *, files: list[Path] | None = None,
            host_keys: set[str] | None = None) -> dict:
    inventory = files if files is not None else runtime_files(root)
    keys = set(english)
    host = keys if host_keys is None else host_keys
    js_files = [file for file in inventory if file.suffix == '.js']
    records = []
    if js_files:
        dom_bindings = {}
        for source_file in inventory:
            if source_file.suffix not in {'.html', '.js'}:
                continue
            source = source_file.read_text(encoding='utf-8-sig')
            for match in re.finditer(r'''data-(mobile-text|account-text|label-key)\s*=\s*["']([A-Za-z][\w.]*)["']''', source):
                name = re.sub(r'-([a-z])', lambda part: part[1].upper(), match[1])
                dom_bindings.setdefault(name, set()).add(match[2])
        input_data = {'keys': sorted(keys), 'domBindings': {key: sorted(value) for key, value in dom_bindings.items()},
                      'files': [{'path': str(file), 'relative': file.relative_to(root).as_posix()}
                                                     for file in js_files]}
        proc = subprocess.run(['node', str(ROOT / 'tools' / 'locale_usage_js.cjs')], input=json.dumps(input_data),
                              text=True, encoding='utf-8', capture_output=True, check=True, timeout=90)
        records.extend(json.loads(proc.stdout))
    for file in inventory:
        relative = file.relative_to(root).as_posix()
        source = file.read_text(encoding='utf-8-sig')
        if file.suffix == '.py':
            records.append(python_usage(source, relative, keys))
        elif file.suffix == '.html':
            records.append(html_usage(source, relative, keys))
    references = [reference for record in records for reference in record['references']]
    families = [family for record in records for family in record['families']]
    errors = [error for record in records for error in record['errors']]
    direct = {}
    dynamic = {}
    for reference in references:
        if reference['key'] in keys:
            direct.setdefault(reference['key'], []).append(reference)
    domains = bounded_domains(root)
    resolved_domains = []
    for family in families:
        identity = (family['file'], family['pattern'], family.get('expression', ''))
        contract = domains.get(identity)
        if contract:
            evidence = dict(family, **contract)
            resolved_domains.append(evidence)
            for key in contract['keys']:
                if key in keys:
                    dynamic.setdefault(key, []).append(evidence)
                else:
                    references.append(dict(family, key=key, kind='bounded-dynamic-contract'))
            continue
        pattern = re.compile('^' + re.escape(family['pattern']).replace(r'\*', '.*') + '$')
        for key in keys:
            if pattern.fullmatch(key):
                dynamic.setdefault(key, []).append(family)
    used = direct.keys() | dynamic.keys()
    missing = [reference for reference in references if reference['key'] not in keys]
    return {'schema_version': 1, 'sources': len(inventory), 'source_digest': hashlib.sha256(
                b''.join(file.relative_to(root).as_posix().encode() + b'\0' + file.read_bytes() + b'\0'
                         for file in inventory)).hexdigest(),
            'host_messages': len(host), 'retained_direct': {key: direct[key] for key in sorted(direct.keys() & host)},
            'retained_dynamic': {key: dynamic[key] for key in sorted(dynamic.keys() & host) if key not in direct},
            'dynamic_families': families,
            'bounded_dynamic_contracts': resolved_domains,
            'forwarding_boundaries': [value for record in records for value in record['forwarders']],
            'plugin_sdk_references': [reference for reference in references if reference['key'].startswith('plugins.')],
            'confirmed_unused': sorted(host - used), 'missing_references': missing, 'parse_errors': errors}
