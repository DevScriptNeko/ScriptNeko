"""Read-only source inventory; candidates require review, not an automatic PASS.

Never emits secret values. Does not import/start the application or read live DBs.
"""
import argparse
import ast
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re

SKIP = {'.git', '.venv', '.runtime', 'node_modules', '.artifacts', '.tooling', 'backups',
        'projects', '__pycache__', '.pytest_cache', '.ruff_cache', 'translator',
        'dist', 'build', '.mobile-test', 'bin'}
SOURCE = {'.py', '.js', '.cjs', '.mjs', '.html', '.css', '.json', '.ps1',
          '.toml', '.yaml', '.yml', '.bat', '.cmd', '.sh', '.md', '.txt', '.svg'}
SECRET_NAME = re.compile(r'(?:password|api_?key|secret|access_?token)', re.I)
SECRET_PATTERNS = {
    'provider-key': re.compile(r'\bsk-[A-Za-z0-9_-]{20,}'),
    'google-key': re.compile(r'\bAIza[0-9A-Za-z_-]{35}'),
    'aws-access-id': re.compile(r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b'),
    'slack-token': re.compile(r'\bxox[bpars]-[0-9A-Za-z-]{20,}'),
    'private-key': re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
}


def files(root):
    for directory, folders, names in os.walk(root):
        folders[:] = sorted(name for name in folders if name not in SKIP and not name.endswith('.egg-info'))
        for name in sorted(names):
            path = Path(directory, name)
            if path.suffix.lower() in SOURCE:
                yield path


def scan(root):
    inventory, sql, literals, issues, credential_patterns = [], [], [], [], []
    for path in files(root):
        relative = path.relative_to(root).as_posix()
        blob = path.read_bytes()
        inventory.append({'file':relative, 'bytes':len(blob), 'sha256':hashlib.sha256(blob).hexdigest(),
                          'kind':'test' if relative.startswith('tests/') else 'source'})
        decoded = blob.decode('utf-8-sig', errors='replace')
        for label, pattern in SECRET_PATTERNS.items():
            for match in pattern.finditer(decoded):
                credential_patterns.append({'file':relative, 'line':decoded.count('\n', 0, match.start())+1,
                                            'kind':label, 'value':'[REDACTED]',
                                            'fixture':relative.startswith('tests/')})
        if path.suffix != '.py' or relative.startswith('tests/'):
            continue
        try:
            tree = ast.parse(blob.decode('utf-8-sig'), filename=relative)
        except (SyntaxError, UnicodeError) as error:
            issues.append({'file':relative, 'error':type(error).__name__})
            continue
        parents = {}
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                parents[child] = node
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.args:
                if node.func.attr in {'execute', 'executemany', 'executescript'}:
                    argument = node.args[0]
                    function = node
                    while function in parents and not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        function = parents[function]
                    constant = isinstance(argument, ast.Constant) and isinstance(argument.value, str)
                    sql.append({'file':relative, 'line':node.lineno, 'method':node.func.attr,
                                'function':getattr(function, 'name', '<module>'),
                                'kind':'constant' if constant else type(argument).__name__,
                                'expression':None if constant else ast.unparse(argument)[:2000]})
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                value = node.value
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    label = ast.unparse(target)
                    if (SECRET_NAME.search(label) and isinstance(value, ast.Constant)
                            and isinstance(value.value, str) and len(value.value) >= 12):
                        literals.append({'file':relative, 'line':node.lineno,
                                         'label':label, 'value':'[REDACTED]', 'length':len(value.value)})
    return {'notice':'Inventory and candidates only; dynamic SQL and literals require manual review.',
            'summary':{'files':len(inventory), 'extensions':dict(Counter(Path(i['file']).suffix for i in inventory)),
                       'sql_calls':len(sql), 'nonliteral_sql_calls':sum(s['kind']!='constant' for s in sql),
                       'parse_errors':len(issues), 'secret_literal_candidates':len(literals),
                       'credential_pattern_candidates':len(credential_patterns)},
            'inventory':inventory, 'sql_calls':sql, 'secret_literal_candidates':literals,
            'credential_pattern_candidates':credential_patterns, 'parse_errors':issues}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = scan(args.root.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(report['summary'], ensure_ascii=False))
    return bool(report['parse_errors'])


if __name__ == '__main__':
    raise SystemExit(main())
