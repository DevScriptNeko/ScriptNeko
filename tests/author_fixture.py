"""Disposable theme assembled from the documented API 4 include contract."""
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]


def write_author_theme(collection):
    theme = Path(collection) / 'author_mint'
    theme.mkdir(parents=True, exist_ok=False)
    pages = ['index', 'translator', 'editor', 'editor_stats', 'editor_access',
             'login', 'my_projects', 'appearance_settings', 'plugins']
    # The qualified include is an explicit Neko dependency, not implicit asset
    # inheritance. Keep this fixed set in Neko's declared public namespace.
    inherited_assets = """{% macro inherited_asset(filename) -%}
{{ url_for('appearance.asset', tid='neko' if filename in ['InterVariable.woff2', 'project-share.css', 'editor-actions.css', 'neko-sidebar.png'] else ui_appearance.id, name=filename, **kwargs) }}
{%- endmacro %}
"""
    for page in pages:
        source = "{% include 'neko/" + page + ".html' %}\n"
        if page in {'editor', 'editor_access'}:
            source = inherited_assets + '{% with appearance_url=inherited_asset %}' + source + '{% endwith %}\n'
        (theme / (page + '.html')).write_text(source, encoding='utf-8')
    (theme / 'theme.css').write_text("@import url('../neko/theme.css');\n:root, :root[data-theme=dark] { --primary: #247b64; }\n")
    (theme / 'overlay-editor.css').write_text("@import url('../neko/overlay-editor.css');\n:root.overlay-editor { --ov-bg-body: #152c25; }\n")
    shutil.copy2(ROOT / 'appearance/neko/scriptneko-mascot.png', theme / 'scriptneko-mascot.png')
    (theme / 'template.json').write_text(json.dumps({'id': 'author_mint', 'name': 'Author Mint',
        'api_version': 4, 'dom_contract': 2, 'css': [], 'templates': [p + '.html' for p in pages],
        'assets': ['theme.css', 'overlay-editor.css', 'scriptneko-mascot.png']}))
    return theme
