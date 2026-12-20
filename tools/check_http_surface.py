"""Audit registered HTTP contracts in a disposable application, never a live server.

Checks method/path coverage, duplicate dispatch and reviewed non-v1 boundaries.
Does not prove request/response schemas, authorization or dynamic client calls.
"""
import argparse
import inspect
import json
from pathlib import Path
import re
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
METHODS = {'get', 'post', 'put', 'patch', 'delete', 'head', 'options', 'trace'}
PAGES = {'/', '/my-projects', '/login', '/setup', '/plugins/', '/editor/{}/',
         '/editor/{}/access', '/editor/{}/stats', '/translator/{}', '/translator/{}/'}
ASSETS = {'/static/{}', '/appearance/assets/{}/{}', '/appearance/images/{}.jpg', '/plugins/assets/{}/{}'}
PROTOCOL = {
    ('GET', '/.well-known/oauth-protected-resource/mcp'),
    ('GET', '/.well-known/oauth-protected-resource'),
    ('GET', '/.well-known/oauth-authorization-server'),
    ('GET', '/oauth/authorize'), ('POST', '/oauth/consent'),
    ('GET', '/oauth/consent/projects'),
    ('POST', '/oauth/token'), ('POST', '/oauth/revoke'),
    ('GET', '/mcp'), ('POST', '/mcp'), ('DELETE', '/mcp'),
}


def normalize(path):
    path = re.sub(r'<(?:[^:>]+:)?[^>]+>', '{}', path)
    return re.sub(r'\{[^}]*\}', '{}', path)


def contract_paths(path):
    # Flask routes dispatch these two documented resources through one handler.
    # Do not treat arbitrary variable segments as wildcards for documentation.
    if '<conversation_kind>' in path:
        return [normalize(path.replace('<conversation_kind>', kind)) for kind in ('users', 'groups')]
    return [normalize(path)]


def category(method, path):
    canonical = normalize(path)
    if path.startswith('/api/v1/'):
        return 'v1'
    if (method, path) in PROTOCOL:
        return 'protocol'
    if method == 'GET' and canonical in PAGES:
        return 'page'
    if method == 'GET' and canonical in ASSETS:
        return 'asset'
    if (method, path) == ('GET', '/healthz'):
        return 'health'
    return 'unreviewed'


def audit(app, schema_root=ROOT / 'schemas'):
    declared = {}
    for file in sorted(schema_root.glob('*.openapi.json')):
        document = json.loads(file.read_text(encoding='utf-8'))
        for path, operations in document['paths'].items():
            for method in METHODS.intersection(operations):
                declared.setdefault((method.upper(), normalize(path)), []).append(file.name)
    actual, rows, errors = {}, [], []
    for rule in sorted(app.url_map.iter_rules(), key=lambda rule: (rule.rule, rule.endpoint)):
        view = inspect.unwrap(app.view_functions[rule.endpoint])
        file = Path(inspect.getsourcefile(view)).resolve()
        source = file.relative_to(ROOT).as_posix() if file.is_relative_to(ROOT) else file.name
        # Flask adds HEAD to GET rules. Audit it when the contract declares
        # HEAD explicitly, or when the route has no corresponding GET.
        methods = rule.methods - {'OPTIONS'}
        if 'GET' in methods and not any(('HEAD', path) in declared for path in contract_paths(rule.rule)):
            methods.discard('HEAD')
        for method in sorted(methods):
            kind = category(method, rule.rule)
            keys = [(method, path) for path in contract_paths(rule.rule)]
            for key in keys:
                if key in actual:
                    errors.append(f'Duplicate operation {key}: {actual[key]} / {rule.endpoint}')
                actual[key] = rule.endpoint
            if kind == 'unreviewed':
                errors.append(f'Unreviewed non-v1 operation: {method} {rule.rule}')
            if kind in {'v1', 'health'}:
                for key in keys:
                    if key not in declared:
                        errors.append(f'Missing OpenAPI operation: {key}')
            rows.append(dict(method=method, path=rule.rule, endpoint=rule.endpoint,
                             category=kind, source=source, line=inspect.getsourcelines(view)[1],
                             schemas=sorted({name for key in keys for name in declared.get(key, [])})))
    for key in declared.keys() - actual.keys():
        errors.append(f'OpenAPI operation has no handler: {key}')
    return dict(rules=len(list(app.url_map.iter_rules())), operations=len(rows),
                categories={kind: sum(row['category'] == kind for row in rows)
                            for kind in sorted({row['category'] for row in rows})},
                errors=sorted(errors), routes=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='Write a JSON inventory outside private data')
    args = parser.parse_args()
    from scriptneko import create_app
    with tempfile.TemporaryDirectory(prefix='scriptneko-http-audit-') as directory:
        app = create_app(directory, environ={}, testing=True)
        try:
            result = audit(app)
        finally:
            app.extensions['scriptneko'].close()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(f"HTTP surface: {result['rules']} rules, {result['operations']} operations; {result['categories']}")
    for error in result['errors']:
        print(error)
    print(f"Contract/routing errors: {len(result['errors'])}; no unversioned host API exceptions")
    return bool(result['errors'])


if __name__ == '__main__':
    raise SystemExit(main())
