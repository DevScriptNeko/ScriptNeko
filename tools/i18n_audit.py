"""Inventory every repository file and classify runtime string literals.

Run from any directory: python tools/i18n_audit.py --output report.json
The report is evidence for manual review, not a claim that every natural-language
literal is a defect. It excludes ignored local data/secrets through Git's file
inventory, never imports application code, and records source hashes.
"""
from __future__ import annotations
import argparse
import ast
from collections import Counter
import hashlib
from html.parser import HTMLParser
from html import unescape
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
RUNTIME_ROOTS = {'src', 'static', 'appearance', 'templates', 'plugins', 'examples'}
NATURAL = re.compile(r'[A-Za-zÀ-ž가-힣]{2,}(?:[ ,;:—–]+)[A-Za-zÀ-ž가-힣]{2,}')
TOKEN = re.compile(r'^[\w.:/#@+*%<>=!?&|\\,;\[\]{}()\-]+$')
PROTOCOL_LABELS = {'none', 'error', 'warning', 'success', 'pending', 'required', 'stopped', 'starting', 'running',
                   'comment_id', 'server_id', 'project_id', 'project_name', 'actor_id', 'role', 'aria-modal',
                   'aria-label', 'tabindex', 'storage', 'conflict', 'confirmation', 'g1', 'g2', 'flex'}
UI_SINK = re.compile(r'(?:^|[.:])(?:toast|alert|confirm|prompt|status|_button|_checkbox|_check|_settings_heading|_scale_row|_color_row|clearDetail)$|(?:\.textContent|\.innerText|\.innerHTML|\.title)$|messagebox\.|attribute:(?:title|placeholder|aria-label|alt)$', re.I)
TRANSLATION = re.compile(r'^(?:call:)?(?:t|ui|I18N\.t|[^:]*\.text|[^:]*\.label|[^:]*\.translate|self\.tr|self\.t)$')
PURE_JINJA_EXPRESSION = re.compile(r'\s*\{\{(?:(?!\{\{|\}\}).)*\}\}\s*', re.S)


def classify(value: str, context: str, kind: str) -> tuple[str, str]:
    if kind == 'catalog':
        return 'catalog', 'External language data'
    if kind == 'localized_markup':
        return 'localized_fallback', 'Markup has an explicit data-i18n binding'
    if kind == 'dynamic_markup':
        return 'dynamic_presentation', 'Attribute displays a template-supplied value without static label text'
    if TRANSLATION.match(context) and TOKEN.fullmatch(value):
        return 'translation_key', 'Lookup key, not displayed prose'
    if context == 'docstring':
        return 'documentation', 'Python documentation literal'
    if context == 'comparison':
        return 'technical', 'Compared state/protocol identifier, not presented text'
    if context.lower() in {'call:status','property:status','assign:status'} and re.fullmatch(r'[a-z][A-Za-z0-9_.:-]*',value):
        return 'technical','Machine status token or named lookup key passed to a status renderer'
    if value.strip('— -') in {'ScriptNeko V3','ScriptNeko Editor','SDK Workbench'}:
        return 'technical','Application/product proper name'
    if value in PROTOCOL_LABELS or value.strip() in {'KiB', 'MiB', 'JSON', 'XML', 'CSV', 'XPath', 'UTF-8 / BOM', 'Shift JIS', 'UTF-16 LE', 'UTF-16 BE', 'UTF-32 LE', 'UTF-32 BE'}:
        return 'technical', 'Reviewed protocol token, unit or format name'
    if 'GTR Native Overlay' in value or value=='GTR Overlay Launcher':
        return 'technical', 'Internal native window identity; launcher reuses this exact title'
    if value in {'use strict', 'ok', 'err'} or re.search(r'className|classList|querySelector|getElementById|matches$|closest$|\.before\b|\.after\b|listen$|addEventListener|removeEventListener', context):
        return 'technical', 'Code directive, DOM selector/class/event or severity token'
    if re.search(r'system_instruction|system_message|(?:property|assign):.*prompt', context, re.I):
        return 'business_content', 'AI instruction/prompt; language is project/provider content'
    if re.match(r'^\s*(SELECT|INSERT|UPDATE|CREATE|ALTER|DELETE|PRAGMA|WITH|BEGIN)\b', value, re.I):
        return 'technical', 'SQL statement'
    if re.search(r'logger|logging|print|console\.', context):
        return 'diagnostic', 'Developer/operator diagnostic output'
    if not value.strip() or not any(character.isalpha() for character in value):
        return 'technical', 'Empty value, symbol, numeric value or icon'
    if re.fullmatch(r'\{[A-Za-z_][A-Za-z0-9_]*\}',value):
        return 'technical', 'Interpolation parameter token, not displayed prose'
    if re.search(r'(?:<[/A-Za-z]|\bdata-i18n=|\baria-label=)',value):
        parser=MarkupAudit('');parser.feed(value)
        visible=[item['value'] for item in parser.results if item['kind']=='unlocalized_markup']
        if not any(NATURAL.search(item) or (item.isalpha() and len(item)>1) for item in visible):
            return 'technical', 'HTML fragment containing no static natural-language label'
    if re.search(r'https?://|^[/\\]|^[A-Z]:[\\/]|\.exe(?:\b|$)|^\.[\w-]+$|^#[0-9a-fA-F]{3,8}$|^(?:GET|POST|PUT|PATCH|DELETE)$', value):
        return 'technical', 'URL, path, color or HTTP method'
    if TOKEN.fullmatch(value) and not UI_SINK.search(context):
        return 'technical', 'Identifier/token without a user-interface sink'
    if re.fullmatch(r'`(?:\$\{[^}]+\}|[^A-Za-zÀ-ž가-힣])*`', value):
        return 'dynamic_presentation', 'Only dynamic values and numeric punctuation are displayed'
    if UI_SINK.search(context) or kind in {'unlocalized_markup','css'}:
        return 'user_interface', 'User-visible sink without an explicit localization binding'
    if re.search(r'error|message|detail|raise:', context, re.I) and NATURAL.search(value):
        return 'user_error', 'Error/result prose may reach a user; review transport versus display ownership'
    if kind == 'plugin_metadata':
        return 'metadata_fallback', 'Plugin metadata is English fallback; translated by namespaced catalog'
    if NATURAL.search(value):
        return 'review', 'Natural-language literal without a proven sink'
    return 'technical', 'Constant without evidence of a displayed sentence'


def python_literals(path: Path, relative: str) -> list[dict]:
    source = path.read_text(encoding='utf-8-sig')
    tree = ast.parse(source, filename=relative)
    parents = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
    result = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Constant, ast.JoinedStr)):
            continue
        if isinstance(node, ast.Constant) and not isinstance(node.value, str):
            continue
        if isinstance(parents.get(node), (ast.JoinedStr, ast.FormattedValue)):
            continue
        value = node.value if isinstance(node, ast.Constant) else ast.get_source_segment(source, node)
        parent = parents.get(node)
        context = ''
        if isinstance(parent, ast.Expr) and isinstance(parents.get(parent), (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            owner = parents[parent]
            if owner.body and owner.body[0] is parent:
                context = 'docstring'
        if isinstance(parent, ast.Dict):
            for key, item in zip(parent.keys, parent.values):
                if item is node and isinstance(key, ast.Constant):
                    context = 'property:' + str(key.value)
                    break
        if isinstance(parent, ast.keyword):
            context = 'property:' + str(parent.arg)
        for _ in range(4):
            if context or parent is None:
                break
            if isinstance(parent, ast.Call):
                context = 'call:' + ast.unparse(parent.func)
            elif isinstance(parent, ast.Raise):
                context = 'raise:' + ast.unparse(parent.exc.func) if isinstance(parent.exc, ast.Call) else 'raise'
            elif isinstance(parent, ast.Assign):
                context = 'assign:' + ','.join(ast.unparse(item) for item in parent.targets)
            parent = parents.get(parent)
        result.append(dict(file=relative, line=node.lineno, column=node.col_offset + 1, value=value or '', context=context, kind='python'))
    return result


class MarkupAudit(HTMLParser):
    def __init__(self, relative: str):
        super().__init__(convert_charrefs=True)
        self.relative, self.nodes, self.results = relative, [], []

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        if tag not in {'input', 'img', 'meta', 'link', 'br', 'hr', 'source', 'wbr', 'area', 'base', 'embed', 'param', 'track', 'col'}:
            self.nodes.append((tag, data))
        for name in ['title', 'placeholder', 'aria-label', 'alt']:
            if data.get(name):
                localized = 'data-i18n-' + name in data
                self.record(data[name], 'attribute:' + name, localized)

    def handle_endtag(self, tag):
        for index in range(len(self.nodes) - 1, -1, -1):
            if self.nodes[index][0] == tag:
                del self.nodes[index:]
                break

    def handle_data(self, data):
        value = data.strip()
        if not value or any(tag in {'script', 'style'} for tag, _ in self.nodes):
            return
        if any(attrs.get('aria-hidden') == 'true' for _, attrs in self.nodes):
            return
        if self.nodes and 'data-i18n' in self.nodes[-1][1]:
            kind='localized_markup'
        elif re.search(r'\{%|\{\{|%\}|\}\}', value):
            # The template runtime supplies these values; record separately.
            kind = 'template_expression'
        else:
            kind = 'unlocalized_markup'
        self.results.append(dict(file=self.relative, line=self.getpos()[0], column=self.getpos()[1] + 1,
                                 value=value, context='text:' + (self.nodes[-1][0] if self.nodes else ''), kind=kind))

    def record(self, value, context, localized):
        kind = ('localized_markup' if localized else
                'dynamic_markup' if PURE_JINJA_EXPRESSION.fullmatch(value) else 'unlocalized_markup')
        self.results.append(dict(file=self.relative, line=self.getpos()[0], column=self.getpos()[1] + 1,
                                 value=value, context=context, kind=kind))


def json_literals(value, relative, location=''):
    if isinstance(value, dict):
        for key, child in value.items():
            yield from json_literals(child, relative, location + '/' + str(key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from json_literals(child, relative, location + '/' + str(index))
    elif isinstance(value, str):
        kind = 'catalog' if '/locales/' in '/' + relative or relative.startswith('locales/') else (
            'plugin_metadata' if relative.endswith('/plugin.json') and location.split('/')[-1] in {'name', 'description', 'label', 'placeholder', 'help'} else 'json')
        yield dict(file=relative, line=None, column=None, location=location, value=value, context='property:' + location, kind=kind)


def audit(*, excluded_outputs: set[str] | None = None) -> dict:
    inventory = subprocess.run(['git', 'ls-files', '-z', '-c', '-o', '--exclude-standard'], cwd=ROOT,
                               check=True, capture_output=True).stdout.decode('utf-8').split('\0')
    files, findings, javascript = [], [], []
    for relative in sorted(set(filter(None, inventory))):
        if relative in (excluded_outputs or set()):
            continue  # Generated audit outputs cannot hash themselves.
        path = ROOT / relative
        if not path.is_file():
            continue
        runtime = relative.split('/')[0] in RUNTIME_ROOTS or '/' not in relative or relative.startswith('locales/')
        row = dict(path=relative, bytes=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                   scope='runtime' if runtime else 'development', status='not_runtime' if not runtime else 'asset_or_configuration')
        files.append(row)
        if not runtime:
            continue
        try:
            if path.suffix == '.py':
                findings.extend(python_literals(path, relative)); row['status'] = 'parsed_python_ast'
            elif path.suffix in {'.js', '.cjs', '.mjs'}:
                javascript.append(dict(path=str(path), relative=relative)); row['status'] = 'parsed_ecmascript_ast'
            elif path.suffix in {'.html', '.svg'}:
                parser = MarkupAudit(relative); parser.feed(path.read_text(encoding='utf-8-sig'))
                findings.extend(parser.results); row['status'] = 'parsed_markup'
            elif path.suffix == '.json':
                findings.extend(json_literals(json.loads(path.read_text(encoding='utf-8-sig')), relative)); row['status'] = 'parsed_json'
            elif path.suffix == '.css':
                row['status'] = 'css_no_program_strings'
                source = path.read_text(encoding='utf-8-sig')
                for match in re.finditer(r'content\s*:\s*([\'\"])(.*?)\1', source, re.S):
                    findings.append(dict(file=relative, line=source[:match.start()].count('\n') + 1, column=None,
                                         value=match[2], context='css:content', kind='css'))
        except (SyntaxError, UnicodeError, ValueError) as exc:
            row['status'] = 'parse_error'; row['error'] = str(exc)
    if javascript:
        extracted = subprocess.run(['node', str(ROOT / 'tools/i18n_audit_js.cjs')],
                                   input=json.dumps(javascript), text=True, encoding='utf-8',
                                   check=True, capture_output=True)
        findings.extend(json.loads(extracted.stdout))
    for finding in findings:
        value = finding['value']
        if finding['kind']=='template_expression':
            value=re.sub(r'\{(?:%.*?%|\{.*?\}|#.*?#)\}', '',value,flags=re.S).strip()
            if not value:
                finding['classification'],finding['reason']='technical','Template control/include/expression without static displayed text'
                continue
            finding['kind']='unlocalized_markup';finding['static_display_fragments']=[value]
        fragments = finding.get('static_fragments')
        if fragments is not None and not any(character.isalpha() for character in unescape(fragments.replace('{dynamic}',''))):
            finding['classification'],finding['reason']='dynamic_presentation','Only dynamic values, symbols and punctuation are displayed'
            continue
        if fragments and re.search(r'<[A-Za-z][^>]*>', fragments):
            markup = MarkupAudit(finding['file']); markup.feed(fragments)
            visible = [item['value'].replace('{dynamic}', '').strip() for item in markup.results
                       if item['kind'] == 'unlocalized_markup']
            visible = [item for item in visible if NATURAL.search(item) or re.fullmatch(r'[A-Za-zÀ-ž가-힣]{2,}', item)]
            finding['static_display_fragments'] = visible
            if not visible:
                finding['classification'], finding['reason'] = 'dynamic_presentation', 'Generated markup uses dynamic text or explicit localization bindings'
                continue
            value = ' '.join(visible)
        finding['classification'], finding['reason'] = classify(value, finding['context'], finding['kind'])
        if finding['file'].endswith('.svg') and finding['context']=='text:title':
            finding['classification'],finding['reason']='artwork_metadata','Embedded artwork description; decorative images are hidden from application UI/accessibility'
        if finding['kind']=='python' and finding['classification']=='user_error':
            if finding['file']=='src/scriptneko/desktop/launcher.py':
                finding['classification'],finding['reason']='cli_diagnostic','Launcher usage/recovery diagnostic, separate from native widget labels'
            elif finding['file'].startswith('src/scriptneko/desktop/'):
                finding['classification'],finding['reason']='native_diagnostic','Native transport/draft validation diagnostic; controller localizes visible failure states'
            else:
                finding['classification']='api_diagnostic'
                finding['reason']='Server/SDK error prose; wire diagnostic, separate from localized UI presentation'
        if finding['file'].endswith('.min.js'):
            finding['classification'],finding['reason']='third_party','Vendored upstream library constant/message; do not rewrite dependencies for localization'
        if finding['file'] in {'src/scriptneko/bootstrap/cli.py','src/scriptneko/desktop/launcher.py'} and finding['context'] in {'property:help','property:description','call:parser.exit'}:
            finding['classification'],finding['reason']='cli_help','Operator CLI help/recovery text; separate from the application UI language'
    findings.sort(key=lambda row: (row['file'], row['line'] or 0, row['column'] or 0, row.get('location', '')))
    return dict(schema_version=1, policy='Literal inventory with explicit sink classification; review is not an automatic defect verdict',
                inventory_policy='git ls-files -c -o --exclude-standard; ignored runtime data, secrets and installed dependencies are excluded',
                counts=dict(files=len(files), runtime_files=sum(row['scope'] == 'runtime' for row in files), strings=len(findings),
                            classifications=dict(sorted(Counter(row['classification'] for row in findings).items()))),
                files=files, findings=findings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--inventory-output', type=Path, help='Smaller committed per-file inventory without source literal bodies')
    parser.add_argument('--findings-output', type=Path, help='Reviewable UI/error candidates and per-file diagnostic counts')
    args = parser.parse_args()
    excluded=set()
    for output in (args.output,args.inventory_output,args.findings_output):
        if output:
            try:excluded.add(output.resolve().relative_to(ROOT).as_posix())
            except ValueError:pass
    report = audit(excluded_outputs=excluded)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # Source literals may intentionally exercise unpaired Unicode surrogates.
    # JSON escaping preserves those bytes as data without a lossy replacement.
    args.output.write_text(json.dumps(report, ensure_ascii=True, indent=2) + '\n', encoding='utf-8')
    if args.inventory_output:
        grouped = {}
        for finding in report['findings']:
            grouped.setdefault(finding['file'], Counter())[finding['classification']] += 1
        inventory = dict(schema_version=1, policy=report['inventory_policy'], counts=report['counts'],
                         files=[row | {'string_classifications': dict(sorted(grouped.get(row['path'], {}).items()))}
                                for row in report['files']])
        args.inventory_output.parent.mkdir(parents=True, exist_ok=True)
        args.inventory_output.write_text(json.dumps(inventory, ensure_ascii=True, indent=2) + '\n', encoding='utf-8')
    if args.findings_output:
        diagnostics={}
        diagnostic_kinds={'api_diagnostic','native_diagnostic','cli_diagnostic','cli_help','diagnostic'}
        for finding in report['findings']:
            if finding['classification'] in diagnostic_kinds:
                diagnostics.setdefault(finding['file'],Counter())[finding['classification']]+=1
        projection=dict(schema_version=1,policy='Candidates require manual consumer review; an exception literal is not automatically an untranslated widget',
            source_inventory=args.inventory_output.as_posix() if args.inventory_output else None,
            candidates=[finding for finding in report['findings'] if finding['classification'] in {'user_interface','user_error'}],
            diagnostic_files=[dict(file=file,classifications=dict(sorted(counts.items()))) for file,counts in sorted(diagnostics.items())])
        args.findings_output.parent.mkdir(parents=True,exist_ok=True)
        args.findings_output.write_text(json.dumps(projection,ensure_ascii=True,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report['counts'], ensure_ascii=False))
    if any(row['status'] == 'parse_error' for row in report['files']):
        raise SystemExit('Audit has parse errors; inspect file inventory before accepting it')


if __name__ == '__main__':
    main()
