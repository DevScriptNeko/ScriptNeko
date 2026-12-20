"""Static source/route/write-candidate inventory; no application imports or data reads."""
import argparse
import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRITE_CALLS = {"write", "write_text", "write_bytes", "writerow", "writerows", "dump", "replace", "remove", "unlink", "rmtree", "extractall", "copy", "copy2", "move"}


def inventory():
    files, routes, candidates = [], [], []
    paths = sorted(ROOT.glob("*.py")) + sorted((ROOT / "src").rglob("*.py")) + sorted((ROOT / "plugins").rglob("*.py"))
    for path in paths:
        source = path.read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
        name = path.relative_to(ROOT).as_posix()
        files.append({"file": name, "lines": len(source.splitlines())})
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                    continue
                if decorator.func.attr not in {"route", "get", "post", "put", "delete", "patch", "on"}:
                    continue
                routes.append({"file": name, "line": node.lineno, "function": node.name,
                               "decorator": ast.unparse(decorator)})
            reasons = set()
            for child in ast.walk(node):
                if isinstance(child, ast.Call):
                    func = child.func
                    called = func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""
                    if called in {'add_url_rule', 'on_event'}:
                        routes.append({'file': name, 'line': child.lineno, 'function': node.name,
                                       'decorator': ast.unparse(child)})
                    if called in WRITE_CALLS:
                        reasons.add(called)
                    if called == "open" and len(child.args) > 1 and isinstance(child.args[1], ast.Constant):
                        if any(mode in str(child.args[1].value) for mode in "wax+"):
                            reasons.add("open(write)")
                if isinstance(child, ast.Constant) and isinstance(child.value, str):
                    sql = child.value.lstrip().upper()
                    if sql.startswith(("INSERT ", "UPDATE ", "DELETE ", "CREATE TABLE", "ALTER TABLE")):
                        reasons.add("SQL write/schema")
            if reasons:
                candidates.append({"file": name, "line": node.lineno, "function": node.name, "signals": sorted(reasons)})
    return {"scope": "Active root and bundled plugin Python; static AST, no imports. Decorators include Socket.IO. Write candidates are heuristic, not complete data-flow analysis.",
            "files": files, "route_decorators": routes, "write_candidates": candidates}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/development/SOURCE_INVENTORY.json")
    args = parser.parse_args()
    result = inventory()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(result['files'])} Python files; {len(result['route_decorators'])} route/event decorators; {len(result['write_candidates'])} write candidates")


if __name__ == "__main__":
    main()
