"""Check dependency direction without importing application modules."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEGACY = {'legacy_web', 'config', 'db_mysql', 'editor_bp', 'translator_bp', 'translator',
          'template_manager', 'appearance', 'plugin_manager', 'plugin_web', 'plugin_api',
          'auth', 'presence', 'http_security', 'access_policy', 'realtime_access'}
COMPOSITION = {'bootstrap/factory.py', 'bootstrap/lifecycle.py'}
REMOVED_MODULES = {'legacy_web', 'scriptneko.runtime', 'template_manager', 'db_mysql', 'plugin_api', 'public_tunnel', 'translator', 'translation_service',
                   'msg_parser', 'scriptneko.adapters.msg_compat'}
REMOVED_PROXIES = {'plugin_manager.manager', 'scriptneko.adapters.persistence.projects.LegacyProjectCatalog'}
PUBLIC_SDK_MODULES = {'scriptneko.sdk', 'scriptneko.sdk.local_device', 'scriptneko.sdk.testing'}
PRIVATE_SDK_MODULES = {'contracts', 'services', 'manifest', '_scope'}


def violations(path, source):
    tree = ast.parse(source)
    found = []
    package = path.startswith('src/scriptneko/')
    relative = path.removeprefix('src/scriptneko/')
    extension = path.startswith(('plugins/', 'examples/plugins/'))
    for node in ast.walk(tree):
        removed_selector = isinstance(node, ast.keyword) and node.arg == 'by_folder'
        removed_selector |= isinstance(node, ast.arg) and node.arg in {'by_folder', 'project_or_folder'}
        if removed_selector:
            found.append((node.lineno, 'Project selectors use canonical IDs; resolve locations explicitly at the page/import boundary'))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imports = [n.name for n in node.names]
        elif isinstance(node, ast.ImportFrom):
            imports = [node.module or '']
            if extension and node.level:
                # Relative helpers belong to the extension, including a local
                # config.py; they do not import the host's config module.
                continue
            if extension and node.module == 'scriptneko':
                imports = ['scriptneko.' + alias.name for alias in node.names]
            if extension and node.module in PUBLIC_SDK_MODULES and any(alias.name.startswith('_') for alias in node.names):
                found.append((node.lineno, 'Extensions cannot import private SDK names'))
            if extension and node.module == 'scriptneko.sdk' and any(alias.name in PRIVATE_SDK_MODULES for alias in node.names):
                found.append((node.lineno, 'Extensions cannot import private SDK modules'))
        else:
            continue
        removed_candidates = list(imports)
        if isinstance(node, ast.ImportFrom) and node.module:
            removed_candidates.extend(node.module + '.' + alias.name for alias in node.names)
            if node.module == 'native_overlay' and any(alias.name == 'NativeOverlay' for alias in node.names):
                found.append((node.lineno, 'Removed renderer alias: use scriptneko.desktop.renderer'))
        if any(name == removed or name.startswith(removed + '.')
               for name in removed_candidates for removed in REMOVED_MODULES):
            found.append((node.lineno, 'Removed module: use the canonical SDK, services or format registry'))
        if REMOVED_PROXIES.intersection(removed_candidates):
            found.append((node.lineno, 'Removed runtime proxy: pass the owning application dependency explicitly'))
        for name in imports:
            base = name.split('.')[0]
            if base == 'app' and path != 'app.py':
                found.append((node.lineno, 'Do not import the process launcher'))
            if extension and (
                base in LEGACY or (base == 'scriptneko' and name not in PUBLIC_SDK_MODULES)
            ):
                found.append((node.lineno, 'Extensions may import only the public ScriptNeko SDK'))
            if relative.startswith('sdk/') and (
                base in {'flask', 'werkzeug', 'sqlite3', 'requests'}
                or name.startswith(('scriptneko.adapters', 'scriptneko.runtime', 'scriptneko.bootstrap'))
            ):
                found.append((node.lineno, 'Public SDK cannot depend on application adapters or runtime'))
            if package and base in LEGACY and relative not in COMPOSITION:
                found.append((node.lineno, 'Only composition root may import legacy modules'))
            if relative in {'desktop/controller.py', 'desktop/transport.py', 'desktop/drafts.py', 'desktop/preferences.py'} and (
                base in {'tkinter', 'ctypes', 'flask', 'windows', 'renderer'}
                or name.startswith(('scriptneko.desktop.windows', 'scriptneko.desktop.renderer'))
            ):
                found.append((node.lineno, 'Headless native layers cannot import Tk, Win32 or web runtime'))
            if package and relative == 'settings.py' and (base in {'flask', 'werkzeug', 'runtime', 'bootstrap'} or name.startswith(('scriptneko.runtime', 'scriptneko.bootstrap'))):
                found.append((node.lineno, 'Settings cannot depend on web/runtime'))
            if relative.startswith(('domain/', 'services/')) and (
                base in LEGACY | {'flask', 'werkzeug', 'sqlite3', 'requests'}
                or 'bootstrap' in name or name.startswith(('scriptneko.adapters', 'scriptneko.runtime'))
            ):
                found.append((node.lineno, 'Domain/services cannot import transports or composition'))
    return found


def main():
    errors = []
    paths = (sorted(ROOT.glob('*.py')) + sorted((ROOT / 'src').rglob('*.py'))
             + sorted((ROOT / 'plugins').rglob('*.py')) + sorted((ROOT / 'examples/plugins').rglob('*.py'))
             + sorted((ROOT / 'tools').rglob('*.py')))
    for path in paths:
        relative = path.relative_to(ROOT).as_posix()
        errors.extend(f'{relative}:{line}: {message}' for line, message in violations(relative, path.read_text(encoding='utf-8-sig')))
    for error in errors:
        print(error)
    print(f'Architecture: {len(paths)} modules, {len(errors)} violations')
    return bool(errors)


if __name__ == '__main__':
    raise SystemExit(main())
