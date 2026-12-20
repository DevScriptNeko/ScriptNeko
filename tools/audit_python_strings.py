"""Inventory Python message candidates; never rewrite code or translate data.

An inventory is evidence for review, not a claim that every exception is UI text.
Protocol identifiers, docstrings, logging payloads and third-party code are excluded.
"""
import ast
from collections import Counter
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
EXCLUDED = {'.git', '.venv', 'node_modules', '.artifacts', 'tests', '__pycache__'}
CODED_ERRORS = {'EditError', 'ProjectError', 'AccountError', 'JobError', 'FormatError'}
UI_CALLS = {'askyesnocancel', 'showerror', 'showwarning', 'showinfo', '_settings_heading',
            '_set_status', '_button', '_checkbox', 'status'}
WORDS = re.compile(r'[A-Za-zĄąĆćĘęŁłŃńÓóŚśŹźŻż]{3}')


def text_node(node):
    return isinstance(node, ast.JoinedStr) or isinstance(node, ast.Constant) and isinstance(node.value, str)


def candidates(tree):
    found = []
    def add(node, category, value):
        if WORDS.search(value):
            found.append(dict(line=node.lineno, category=category, text=value))
    for node in ast.walk(tree):
        if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
            name = ast.unparse(node.exc.func).split('.')[-1]
            index = 1 if name in CODED_ERRORS else 0
            if len(node.exc.args) > index and text_node(node.exc.args[index]):
                add(node, 'api_diagnostic' if name.endswith('Error') else 'exception_diagnostic',
                    ast.unparse(node.exc.args[index]))
        elif isinstance(node, ast.Call):
            if ast.unparse(node.func).split('.')[-1] in UI_CALLS:
                values = [ast.unparse(value) for value in node.args if text_node(value)]
                if values:
                    add(node, 'native_ui', ' | '.join(values))
            for keyword in node.keywords:
                if keyword.arg in {'text', 'title', 'help', 'description'} and text_node(keyword.value):
                    value = keyword.value.value if isinstance(keyword.value, ast.Constant) else ast.unparse(keyword.value)
                    add(node, 'cli_help' if keyword.arg in {'help', 'description'} else 'native_ui', value)
        elif isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and key.value == 'error' and text_node(value):
                    add(node, 'api_diagnostic', ast.unparse(value))
    return sorted(found, key=lambda row: (row['line'], row['category'], row['text']))


def inventory():
    files = []
    for path in sorted(ROOT.rglob('*.py')):
        relative = path.relative_to(ROOT)
        if EXCLUDED.intersection(relative.parts):
            continue
        try:
            tree = ast.parse(path.read_text(encoding='utf-8-sig'))
        except (SyntaxError, UnicodeError) as error:
            files.append(dict(file=relative.as_posix(), parse_error=str(error)))
            continue
        files.append(dict(file=relative.as_posix(), findings=candidates(tree)))
    counts = Counter(finding['category'] for row in files for finding in row.get('findings', []))
    return dict(files_scanned=len(files), files_with_findings=sum(bool(row.get('findings')) for row in files),
                counts=dict(sorted(counts.items())), files=files)


def main():
    report = inventory()
    (ROOT / 'docs/v3/BACKEND_STRING_AUDIT.json').write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in report.items() if key != 'files'}, ensure_ascii=False))
    return int(any('parse_error' in row for row in report['files']))


if __name__ == '__main__':
    raise SystemExit(main())
