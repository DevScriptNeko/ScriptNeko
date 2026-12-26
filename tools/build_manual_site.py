"""Build/check the static English manual. No application import or runtime install.

SPDX-License-Identifier: GPL-3.0-only
"""
from __future__ import annotations
import argparse
from base64 import b64encode
from collections import Counter
import hashlib
import io
from html import escape, unescape
from html.parser import HTMLParser
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
from string import Template
import sys
import stat
import zipfile
from urllib.parse import unquote, urlsplit, quote

from source_snapshot import source_files, EXCLUDED_PARTS, EXCLUDED_NAMES

ROOT = Path(__file__).resolve().parents[1]
SUPPORT = Path(__file__).resolve().parent / 'manual-site'
GENERATOR = 'scriptneko-manual-site-v1'
MISTUNE_VERSION = '3.4.0'
MAX_DOCUMENT_BYTES = 2_000_000
SUPPORT_FILES = frozenset({'template.html','requirements.txt','MISTUNE-LICENSE.txt','provenance.json','assets/site.css','assets/site.js','assets/theme-init.js','assets/no-script.css','assets/logo.png','assets/logo.svg','assets/home.css','assets/jakarta-latin.woff2','assets/JAKARTA-LICENSE.txt'})
GUIDE_METADATA = frozenset({'docs/en/navigation.json', 'docs/en/navigation.user.json'})
CURRENT_TECHNICAL_DOCUMENTS = frozenset({'docs/plugin-sdk.d.ts', 'docs/frontend-sdk.d.ts'})
TECHNICAL_SOURCE_SUFFIXES = frozenset({'.py', '.js', '.cjs', '.mjs', '.ts', '.json', '.toml', '.yaml', '.yml',
    '.ps1', '.sh', '.bat', '.cmd', '.html', '.htm', '.css', '.svg', '.txt', '.c', '.h', '.cpp', '.hpp', '.cs', '.rs', '.go', '.java'})
PRACTICE_FILES = {
    'docs/en/examples/moon-archive.json': 'examples/moon-archive.json',
    'docs/en/examples/moon-archive.ocr.json': 'examples/moon-archive.ocr.json',
}
USER_DOWNLOADS = {
    **PRACTICE_FILES,
    'LICENSE': 'notices/LICENSE.txt',
    'docs/licenses/a2wsgi-1.10.10.md': 'notices/a2wsgi-1.10.10.md',
    'docs/licenses/mcp-2.2.0.md': 'notices/mcp-2.2.0.md',
    'docs/licenses/js-sha256-1.0.0.md': 'notices/js-sha256-1.0.0.md',
    'docs/licenses/papaparse-5.7.0.md': 'notices/papaparse-5.7.0.md',
    'docs/licenses/socket.io-client-4.8.4.md': 'notices/socket.io-client-4.8.4.md',
    'tools/deployment/scriptneko.service': 'examples/scriptneko.service',
    'tools/deployment/nginx.conf.example': 'examples/nginx.conf.example',
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def safe_name(name):
    p = PurePosixPath(name)
    if not name or p.is_absolute() or '..' in p.parts or '\\' in name or ':' in name:
        raise ValueError('Unsafe output path: ' + name)
    return p


def relative_url(source, target):
    return quote(os.path.relpath(target, str(PurePosixPath(source).parent)).replace('\\', '/'), safe='/.-_')


class TextOnly(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
    def handle_data(self, value):
        self.parts.append(value)


def plain(html):
    parser = TextOnly(); parser.feed(html)
    return ' '.join(' '.join(parser.parts).split())


def slug(value):
    return re.sub(r'[^\w\- ]', '', unescape(value).lower()).replace(' ', '-') or 'section'


class DocumentHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ids = set(); self.links = []; self.assets = []
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if 'id' in attrs:
            if attrs['id'] in self.ids:
                raise ValueError('Duplicate HTML id: ' + attrs['id'])
            self.ids.add(attrs['id'])
        if tag == 'a' and 'href' in attrs:
            self.links.append(attrs['href'])
        if tag in {'script', 'img', 'link'}:
            url = attrs.get('src') if tag != 'link' else attrs.get('href')
            if url: self.assets.append(url)



SOURCE_README = """# ScriptNeko documentation preferred source

This download contains the manual Markdown/navigation, generator and helper,
original template/assets/notices, and exact editable code/schema downloads.
It excludes historical documentation, generated sites, build.json, application
binaries and private data. HTML publication contains only selected current guides.

Use a separate Python build environment and install the hash-pinned requirements:

    python -m venv .docs-builder
    .docs-builder/Scripts/python -m pip install --require-hashes -r tools/manual-site/requirements.txt
    .docs-builder/Scripts/python tools/build_manual_site.py --source-bundle
    .docs-builder/Scripts/python tools/build_manual_site.py --source-bundle --check

On Linux use .docs-builder/bin/python. Open docs/site/index.html after building.
This command builds the complete illustrated website, including the gallery and
all user, administration and developer chapters. The optional --profile user
selects the smaller embedded help used inside the application.

The renderer is a documentation build tool, never an application-startup dependency.

MANUAL_SOURCE.json records the original preferred-file hashes and the exact
selected public file set needed to rebuild this guide
publication without the complete application repository. It is not a publisher signature.
Existing text may be edited before rebuilding; fresh outputs contain fresh hashes.
When adding a new referenced source, add its path to allowlisted_names as well.
The --source-bundle mode uses this manifest instead of the full application
source-manifest.json. Non-guide Markdown is not part of the publication.

Original ScriptNeko work retains GPL-3.0-only; see LICENSE and included notices.
Third-party works retain their own terms. No generated output ZIP is nested here.
"""

def compatibility(markdown, *, edition_help=False):
    """Render the checked English Markdown snapshot without needing a live server."""
    intro, table = markdown.split('\n| Game | Steam App ID |', 1)
    rows = []
    totals = Counter()
    seen = set()
    formats = {
        'Yes': ('yes', '&#10003;', 'Verified'),
        'Partial': ('partial', '&#9680;', 'Partial'),
        '—': ('unknown', '&mdash;', 'Not confirmed'),
    }
    headings = ('Dialogue', 'Graphics', 'Speakers', 'Videos')
    for line in table.splitlines()[2:]:
        if not line.startswith('| ') or not line.endswith(' |'):
            raise ValueError('Unexpected compatibility row')
        name, app, version, status, *flags = line[2:-2].split(' | ')
        standalone = app == '—' and version.startswith('Standalone · ')
        row_id = 'standalone-' + str(len(rows)) if standalone else 'steam-' + app
        row_key = 'standalone-' + name.casefold() if standalone else app
        if (not name or (not standalone and not app.isdigit()) or row_key in seen or len(flags) != 4
                or status not in ('Verified', 'Partial', 'Unverified')):
            raise ValueError('Invalid compatibility entry: ' + app)
        seen.add(row_key)
        # Unrated recipes may exist locally. Keep them out of both the directory and its search index.
        if status == 'Unverified':
            continue
        totals[status] += 1
        if status == 'Verified' and flags[:3] != ['Yes'] * 3:
            raise ValueError('Incomplete compatibility evidence: ' + app)
        has_video = int(flags[-1] in ('Yes', 'Partial'))
        status_class = status.lower()
        markers = []
        for feature, level in zip(headings, flags):
            css, mark, label = formats[level]
            markers.append(f'<td data-feature="{feature}"><span class="game-mark {css}" role="img" '
                           f'aria-label="{feature}, {label.lower()}" title="{label}">{mark}</span></td>')
        version_label = 'Steam' if version == '—' else 'Steam · ' + escape(version)
        app_label = f'<span aria-hidden="true"> · </span><span class="game-id">App ID {app}</span>'
        if standalone:
            version_label = escape(version)
            app_label = '<span class="game-id"> · Windows</span>'
        guide = ''
        if edition_help and standalone and name in {
            'FLOOD OF TEARS', 'The Poor Little Bird', 'Visions from the Other Side',
            'Plain Song', 'Plain Song Christmas Special', 'From the Bottom of the Heart',
        }:
            guide = '<a href="#standalone-windows-editions">Required files</a>'
        rows.append(f'<tr id="{row_id}" data-state="{status_class}" data-video="{has_video}">'
                    f'<th scope="row"><strong>{escape(name)}</strong><small>{version_label}'
                    f'{app_label}</small>{guide}</th>'
                    f'<td><span class="game-status {status_class}">{status}</span></td>'
                    + ''.join(markers) + '</tr>')
    if not rows:
        raise ValueError('Missing game compatibility entries')
    size = len(rows)
    buttons = ''.join(
        f'<button type="button" aria-pressed="{str(key == "All").lower()}" '
        f'data-scope="{key.lower()}">{key} <span>{size if key == "All" else totals[key]}</span></button>'
        for key in ('All', 'Verified', 'Partial'))
    # When JavaScript is unavailable every row and all descriptive text remain visible.
    edition_link = (' <a href="../administration/plugins.html#check-a-game-edition">Check a game edition</a>'
                    if edition_help else '')
    return intro, f"""
<div id="game-list">
 <div class="game-tools" hidden>
  <div class="game-search">
   <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="10.5" cy="10.5" r="7"/><path d="m16 16 5 5"/></svg>
   <input type="search" aria-label="Search games by title or Steam App ID" placeholder="Search by game or Steam App ID" autocomplete="off">
  </div>
  <label><input type="checkbox" id="game-video"> Video preview</label>
  <div class="game-scopes" role="group" aria-label="Profile status">{buttons}</div>
  <span role="status" id="game-count"></span>
 </div>
 <div class="game-grid">
  <table aria-label="Game compatibility">
   <thead><tr><th scope="col">Game</th><th scope="col">Profile</th>
   {''.join('<th scope="col">'+label+'</th>' for label in headings)}</tr></thead>
   <tbody>{''.join(rows)}</tbody>
  </table>
  <div class="game-empty" hidden>No matching games. <button type="button">Clear filters</button>{edition_link}</div>
 </div>
 <div class="game-key">
  <span><i class="game-mark yes" aria-hidden="true">&#10003;</i>Verified</span>
  <span><i class="game-mark partial" aria-hidden="true">&#9680;</i>Partial</span>
  <span><i class="game-mark unknown" aria-hidden="true">&mdash;</i>Not confirmed</span>
 </div>
</div>"""


class ManualSite:
    def __init__(self, root=ROOT, support=SUPPORT, source_bundle=False, profile='full'):
        if profile not in {'full', 'user'}: raise ValueError('Unknown manual profile')
        self.profile = profile
        self.root = Path(root).resolve(); self.support = Path(support).resolve()
        self.manual = self.root / 'docs/en'
        self.bundle_path=self.root/'MANUAL_SOURCE.json' if source_bundle else None
        self.bundle_sha=None; self.binary_references={}; self.directory_references=set()
        if source_bundle:
            raw=self.bundle_path.read_bytes()
            if len(raw)>MAX_DOCUMENT_BYTES: raise ValueError('Source bundle manifest too large')
            metadata=json.loads(raw);self.bundle_sha=sha(raw)
            if metadata.get('format')!=1: raise ValueError('Unsupported manual source bundle')
            selected=[]
            for name in metadata['allowlisted_names']:
                safe_name(name);parts=PurePosixPath(name).parts
                if set(parts)&EXCLUDED_PARTS or parts[-1]in EXCLUDED_NAMES or parts[-1].startswith('.env.'):
                    raise ValueError('Private path in manual source bundle')
                target=self.root/name
                if not target.resolve().is_relative_to(self.root): raise ValueError('Source bundle escapes root')
                selected.append(target)
            for name,item in metadata['binary_references'].items():
                safe_name(name)
                if not re.fullmatch('[a-f0-9]{64}',item['sha256'])or not isinstance(item['bytes'],int)or item['bytes']<0: raise ValueError('Invalid binary reference metadata')
            self.binary_references=metadata['binary_references'];self.directory_references=set(metadata['directories'])
            for name in self.directory_references:safe_name(name)
        else:
            selected = source_files(self.root)
        selected=[p for p in selected if not any(p.resolve().is_relative_to(self.root/name) for name in ('docs/site','docs/user-site'))]
        for selected_path in selected:
            if any(parent.is_symlink() for parent in [selected_path,*selected_path.parents] if parent != self.root and self.root in parent.parents):
                raise ValueError('Release source must not pass through symlinks')
        self.allowed = {p.resolve() for p in selected}
        self.inputs = {}; self.outputs = {}; self.downloads = {}; self.images = {}; self.preferred_sources = {}
        self.helper_path=Path(__file__).with_name('source_snapshot.py');self.helper_bytes=self.helper_path.read_bytes()
        support_entries=list(self.support.rglob('*'))
        if any(p.is_symlink()for p in support_entries): raise ValueError('Build support must not contain symlinks')
        support_names={p.relative_to(self.support).as_posix()for p in support_entries if p.is_file()}
        if support_names!=SUPPORT_FILES: raise ValueError('Unexpected or missing builder support file; update the explicit reviewed support allowlist')
        self.support_bytes = {p.relative_to(self.support).as_posix():p.read_bytes() for p in sorted(support_entries) if p.is_file()}
        self.template = Template(self.support_bytes['template.html'].decode('utf-8-sig'))
        self.generator_sha256 = sha(Path(__file__).read_bytes())
        nav = json.loads(self.read(self.manual / ('navigation.user.json' if profile == 'user' else 'navigation.json')))
        if nav.get('version') != 1 or nav.get('language') != 'en':
            raise ValueError('Expected English navigation format 1')
        self.navigation = nav; self.pages = []
        self.add_page('Overview', nav['home'], 'Overview')
        for section in nav['sections']:
            for entry in section['pages']:
                self.add_page(entry['title'], entry['path'], section['title'])
        names = [p['source'] for p in self.pages]
        if len(set(names)) != len(names): raise ValueError('Duplicate navigation page')
        self.manual_outputs = {p['source']: p['output'] for p in self.pages}
        self.current = None
        self.community_link = None

    def remember(self, path, data):
        name=path.relative_to(self.root).as_posix();fingerprint=sha(data)
        if name in self.inputs and self.inputs[name]!=fingerprint: raise ValueError('Source changed during build: '+name)
        self.inputs[name]=fingerprint

    def read(self, path, limit=MAX_DOCUMENT_BYTES):
        path = Path(path)
        if path.is_symlink() or not path.resolve().is_relative_to(self.root):
            raise ValueError('Source escapes repository: ' + path.name)
        path = path.resolve()
        if path not in self.allowed:
            raise ValueError('Reference is not release-allowlisted: ' + str(path.relative_to(self.root)))
        data = path.read_bytes()
        if len(data) > limit: raise ValueError('Document too large: ' + path.name)
        self.remember(path,data)
        text=data.decode('utf-8-sig');self.preferred_sources[path.relative_to(self.root).as_posix()]=data
        return text

    def add_page(self, title, name, section):
        safe_name(name)
        source = (self.manual / name).resolve()
        if source.suffix != '.md' or not source.is_relative_to(self.manual):
            raise ValueError('Navigation must reference Markdown inside docs/en')
        output = 'index.html' if name == self.navigation['home'] else str(PurePosixPath(name).with_suffix('.html'))
        self.pages.append(dict(title=str(title), source=source, output=output, section=str(section)))

    def normalized_url(self, value):
        value = unescape(value)
        for _ in range(4):
            decoded = unquote(value)
            if decoded == value: break
            value = decoded
        if value != value.strip() or any(ord(c) < 32 or ord(c) == 127 for c in value) or '\\' in value:
            raise ValueError('Unsafe link URL')
        return value

    def link_url(self, value, image=False):
        value = self.normalized_url(value); parts = urlsplit(value)
        if parts.scheme:
            if image or parts.scheme.lower() not in {'https', 'http', 'mailto'}:
                raise ValueError('Unsupported URL scheme: ' + parts.scheme)
            if parts.scheme != 'mailto' and (not parts.hostname or parts.username or parts.password):
                raise ValueError('Invalid external URL')
            return value
        if parts.netloc or parts.path.startswith('/') or parts.query:
            raise ValueError('Unsupported local URL: ' + value)
        source = self.current['source']
        if not parts.path:
            return '#' + quote(parts.fragment, safe='-_.') if parts.fragment else '#'
        target = (source.parent / parts.path).resolve()
        original = source.parent / parts.path
        if not target.is_relative_to(self.root) or any(p.is_symlink() for p in [original,*original.parents]):
            raise ValueError('Link escapes source root')
        if image:
            if self.profile == 'user' and not target.is_relative_to(self.manual):
                raise ValueError('User manual images must be inside docs/en')
            if target not in self.allowed or target.suffix.lower() not in {'.png', '.jpg', '.jpeg', '.gif', '.webp'}:
                raise ValueError('Only allowlisted local PNG/JPEG/GIF/WebP images are supported')
            data = target.read_bytes()
            valid = data.startswith((b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff', b'GIF87a', b'GIF89a')) or data.startswith(b'RIFF') and data[8:12] == b'WEBP'
            if not valid or len(data) > 10_000_000: raise ValueError('Invalid or oversized image')
            name = 'media/' + sha(data)[:20] + target.suffix.lower()
            self.images[name] = data; self.remember(target,data);self.preferred_sources[target.relative_to(self.root).as_posix()]=data
            return relative_url(self.current['output'], name)
        generated = next((self.root/name for name in ('docs/site','docs/user-site') if target.is_relative_to(self.root/name)),None)
        if generated:
            output=target.relative_to(generated).as_posix()
            if output=='.': output='index.html'
            if output not in self.manual_outputs.values():
                label = 'User manual link' if self.profile == 'user' else 'Manual link'
                raise ValueError(label + ' is not a selected current guide: ' + value)
        elif target in self.manual_outputs:
            output = self.manual_outputs[target]
        else:
            name = target.relative_to(self.root).as_posix()
            if name in USER_DOWNLOADS and target in self.allowed:
                output = USER_DOWNLOADS[name]
            elif self.profile == 'user':
                raise ValueError('User manual link is not a selected guide or explicit download: ' + name)
            else:
                if target.suffix.lower() in {'.md', '.markdown', '.rst'} or target.is_dir() or name in self.directory_references:
                    raise ValueError('Manual link must target a selected current guide, not other documentation or a directory: ' + name)
                if target.is_relative_to(self.root / 'docs') and name not in GUIDE_METADATA | CURRENT_TECHNICAL_DOCUMENTS:
                    raise ValueError('Documentation records are outside the current guide publication: ' + name)
                if target.suffix.lower() not in TECHNICAL_SOURCE_SUFFIXES:
                    raise ValueError('Only current code/schema/type text may be a technical source download: ' + name)
                if target not in self.allowed:
                    raise ValueError('Link is missing or not release-allowlisted: ' + name)
                text = self.read(target)
                if '\0' in text:
                    raise ValueError('Technical source downloads must be UTF-8 text: ' + name)
                output = 'downloads/source/' + name
                if target.suffix.lower() in {'.html', '.htm', '.svg'}:
                    output += '.txt'
                self.downloads[output] = self.preferred_sources[name]
            if parts.fragment:
                raise ValueError('Download links cannot use document anchors: ' + name)
        return relative_url(self.current['output'], output) + ('#' + quote(parts.fragment, safe='-_.') if parts.fragment else '')

    def render(self, page, markdown):
        try:
            import mistune
        except ImportError as error:
            raise ValueError('Install docs-only dependencies from tools/manual-site/requirements.txt into a dedicated build environment') from error
        if mistune.__version__ != MISTUNE_VERSION:
            raise ValueError('Docs build requires pinned Mistune ' + MISTUNE_VERSION)
        site = self; headings = []; seen = Counter({name:1 for name in ['main-content','navigation','theme-toggle','search-dialog','search-heading','search-input','search-count','search-results','search-index']})
        class Renderer(mistune.HTMLRenderer):
            def heading(self, text, level, **attrs):
                label = plain(text); base = slug(label); n = seen[base]; seen[base] += 1
                # Keep the original fragment when fixing Markdown emphasis in SDK constructors.
                if page['output'] == 'development/sdk-reference.html':
                    constructor = re.fullmatch(r'(\w+)\.<strong>init</strong>', text)
                    if constructor:
                        label = constructor[1] + '.__init__'
                        text = '<code>' + escape(label) + '</code>'
                anchor = base + ('-' + str(n) if n else '')
                headings.append((level, anchor, label))
                return f'<h{level} id="{escape(anchor, quote=True)}">{text}<a class="heading-anchor" href="#{escape(anchor, quote=True)}" aria-label="Link to {escape(label, quote=True)}">#</a></h{level}>\n'
            def link(self, text, url, title=None):
                resolved = site.link_url(url); attrs = {'href': resolved}
                if (page['output'] == 'index.html' and text == 'Join Discord'
                        and re.fullmatch(r'https://discord\.gg/[a-zA-Z0-9_-]+', resolved)):
                    # The Markdown invitation supplies both the cover and article footers.
                    icon = ('<svg viewBox="0 0 24 24" aria-hidden="true">'
                            '<path d="M7 18.5 3.5 21v-6a9 9 0 0 1-1-4c0-5 4-8.5 9.5-8.5s9.5 3.5 9.5 8.5S17.5 19.5 12 19.5c-1.8 0-3.5-.3-5-1Z"/>'
                            '<path d="M8 11h.2M12 11h.2M16 11h.2" stroke-width="2.6"/></svg>')
                    attrs.update({'class': 'discord-link', 'target': '_blank',
                                  'rel': 'noopener noreferrer', 'title': 'Join the ScriptNeko Discord (opens in a new tab)'})
                    site.community_link = '<a' + self.render_attrs(attrs) + '>' + icon + text + '</a>'
                    return site.community_link
                if (page['output'] == 'index.html' and text == 'Download'
                        and resolved == 'https://github.com/DevScriptNeko/ScriptNeko'):
                    attrs.update({'class': 'cover-download', 'target': '_blank',
                                  'rel': 'noopener noreferrer', 'title': 'Download ScriptNeko on GitHub (opens in a new tab)'})
                    icon = ('<svg viewBox="0 0 24 24" aria-hidden="true">'
                            '<path d="M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/></svg>')
                    return '<a' + self.render_attrs(attrs) + '>' + icon + text + '</a>'
                if (page['output'] == 'index.html' and text == 'Watch video'
                        and re.fullmatch(r'https://www\.youtube\.com/watch\?v=[a-zA-Z0-9_-]{11}', resolved)):
                    # Keep the guide offline until the reader follows the link.
                    attrs.update({'class': 'video-link', 'target': '_blank',
                                  'rel': 'noopener noreferrer', 'title': 'Watch on YouTube (opens in a new tab)'})
                    icon = ('<svg viewBox="0 0 24 24" aria-hidden="true">'
                            '<circle cx="12" cy="12" r="10" fill="currentColor"/>'
                            '<path fill="#fff" d="M10 7.5 17 12l-7 4.5z"/></svg>')
                    return '<a' + self.render_attrs(attrs) + '>' + icon + text + '</a>'
                if urlsplit(resolved).scheme: attrs['rel'] = 'noreferrer noopener'
                else:
                    sample = next((name for name, output in PRACTICE_FILES.items()
                                   if resolved == relative_url(page['output'], output)), None)
                    if sample or '/downloads/source/' in '/' + resolved:
                        attrs['download'] = PurePosixPath(urlsplit(resolved).path).name
                    if sample:
                        # Local file origins cannot reliably download a neighbouring JSON file.
                        site.read(site.root / sample)
                        attrs['data-sample'] = b64encode(site.preferred_sources[sample]).decode('ascii')
                if title: attrs['title'] = title
                return '<a' + self.render_attrs(attrs) + '>' + text + '</a>'
            def image(self, text, url, title=None):
                attrs = dict(src=site.link_url(url, image=True), alt=plain(text), loading='lazy')
                if title: attrs['title'] = title
                return '<img' + self.render_attrs(attrs) + ' />'
        self.current = page
        parser = mistune.create_markdown(renderer=Renderer(escape=True), plugins=['table', 'strikethrough', 'task_lists'])
        parser.renderer.register('table', lambda renderer, text: '<div class="table-wrap" tabindex="0" role="region" aria-label="Scrollable table"><table>\n' + text + '</table></div>\n')
        if page['output'] == 'getting-started/game-compatibility.html':
            listing, marker, guidance = markdown.partition('\n## My game is not listed')
            intro, directory = compatibility(listing.rstrip(), edition_help='administration/plugins.html' in self.manual_outputs.values())
            body = parser(intro) + directory + (parser(marker + guidance) if marker else '')
        else:
            body = parser(markdown)
        if page['output'] == 'index.html' and {
            'start-here', 'explore-the-guides', 'common-questions'
        }.issubset({anchor for level, anchor, _ in headings if level == 2}):
            body = self.overview(body)
        if page['output'] == 'getting-started/installation.html':
            # Leave account setup visible. Keep advanced steps linkable in collapsed sections.
            body = re.sub(r'<h3 id="(try-the-first-run-wizard-again-safely|browser-setup-on-a-server)">(.*?)</h3>(.*?)(?=<h[23] |$)',
                          lambda m: f'<details class="setup-extra" id="{m[1]}"><summary>{escape(plain(m[2].split("<a ",1)[0]))}</summary>{m[3]}</details>\n',
                          body, flags=re.S)
        # Keep the two introductory walkthroughs visual even in the standard guide.
        # The illustrated edition adds its own annotated gallery in render().
        chapter = PurePosixPath(page['output']).stem
        if (chapter in {'first-translation', 'shared-project', 'first-project'} and self.profile == 'full'
                and not self.has_gallery and (catalog := self.root / 'illustrated/shots.json') in self.allowed):
            pictures = {item['section']: item for item in json.loads(self.read(catalog))
                        if item['chapter'] == chapter and (chapter != 'first-project' or item['id'].startswith('tunnel-'))}
            sections = re.split(r'(?=<h[2-6] id=")', body)
            for i, section in enumerate(sections):
                shot = pictures.pop(section.split('"', 2)[1], None) if i else None
                if shot:
                    if not re.fullmatch('[a-z0-9-]+', shot['id']):
                        raise ValueError('Invalid screenshot ID')
                    path = self.root / 'illustrated/screens' / (shot['id'] + '.png')
                    url = self.link_url(os.path.relpath(path, page['source'].parent).replace(os.sep, '/'), image=True)
                    label = escape(shot['title'])
                    sections[i] += (f'<figure class="starter-shot" id="screen-{shot["id"]}">'
                                    f'<a href="{url}"><img loading="lazy" src="{url}" alt="{label}"></a>'
                                    f'<figcaption>{label}</figcaption></figure>\n')
            if pictures:
                raise ValueError(f'Unmatched screenshot sections in {chapter}')
            body = ''.join(sections)
        return body, headings

    has_gallery = False

    def live_preview(self):
        """The illustrated edition links a native window to its gallery entry."""
        return ''

    def overview(self, body):
        """Compose the handbook cover from rendered Markdown and the current edition."""
        intro, start, directory, questions = re.split(
            r'(?=<h2 id="(?:start-here|explore-the-guides|common-questions)">)', body)
        intro, heading, live = intro.partition('<h2 id="translate-as-you-play">')
        spotlight = ''
        if heading:
            spotlight = ('<section class="live-guide" aria-labelledby="translate-as-you-play">'
                         '<div><span class="live-platform">Windows preview</span>' +
                         heading + live + '</div>' + self.live_preview() + '</section>')
        _, lead = intro.split('</h1>', 1)
        title = ('<h1 class="cover-title" id="scriptneko-documentation">Game localization.<br>'
                 '<em>Beautifully <span>simple.</span></em></h1>')
        lead_parts = re.findall(r'<p>.*?</p>', lead, re.S)
        action_links = re.findall(r'<a\b[^>]*>.*?</a>', lead_parts[-1], re.S)
        primary = next(link for link in action_links if 'getting-started/installation.html' in link)
        primary = primary.replace('<a ', '<a class="home-primary" ', 1).replace(
            '</a>', '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 12h16m-7-7 7 7-7 7"/></svg></a>')
        video = next(link for link in action_links if 'video-link' in link)
        download = next(link for link in action_links if 'cover-download' in link)
        download = download.replace('<a ', '<a aria-label="Download ScriptNeko on GitHub (opens in a new tab)" ', 1)
        discord = next(link for link in action_links if 'discord-link' in link).replace('Join Discord</a>', 'Discord</a>')
        lead = lead_parts[0] + '<p class="home-cta">' + primary + download + discord + video + '</p>'
        # Curves use the cover coordinate space, independent of the text column.
        waves = ''.join(
            f'<path d="M0 {458+i*3} C530 {520-i*8} 750 {555+i*3} 1030 {250+i*5} S1370 {60+i*7} 1620 {-125+i*12}"/>'
            for i in range(32))
        stars = ''.join(
            f'<path transform="translate({x} {y}) scale({size})" d="M0 -10Q1 -1 9 0Q1 1 0 10Q-1 1 -9 0Q-1 -1 0 -10Z"/>'
            for x,y,size in [(78,94,.42),(681,60,.55),(870,171,.34),(878,89,1),
                             (932,331,.5),(1273,77,.53),(1330,260,1.1),(1436,152,.4),
                             (820,403,.55),(1137,432,.35),(1508,369,.52)])
        cover = (
            '<div class="cover"><svg class="sky" viewBox="0 0 1600 470" '
            'preserveAspectRatio="xMidYMid slice" aria-hidden="true">'
            f'<g class="silk">{waves}</g><g class="sparkles">{stars}</g></svg>'
            f'<div class="cover-inner"><div class="cover-copy">{title}{lead}</div>'
            '<img src="assets/logo.svg" width="814" height="737" alt=""></div></div>')
        icons = (
            'M21 13a4 4 0 0 1-4 4H9l-6 4V7a4 4 0 0 1 4-4h10a4 4 0 0 1 4 4z M8 8h8M8 12h5',
            'M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2z M3 17l5-5 4 4 4-5 5 6 M14 8a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
            'M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2z M10 8l5 3-5 3z M7 17h4m2 0h4')
        for path in icons:
            start = start.replace('"><strong>', '"><svg viewBox="0 0 24 24" aria-hidden="true">'
                                  f'<path d="{path}"/></svg><strong>', 1)
        # A local introduction for each audience. The app manual excludes developer material.
        developer = ('development/plugin-tutorial.html' if self.profile == 'full'
                     else 'https://github.com/DevScriptNeko/ScriptNeko')
        paths = (
            ('I’m new to ScriptNeko', 'Select a game in my Steam library', 'getting-started/first-translation.html'),
            ('I have a folder or files', 'Import a game folder, ZIP or script', 'getting-started/first-project.html#choose-the-right-source'),
            ('My game has no profile', 'Try the experimental VN scan', 'features/game-detection.html'),
            ('Play my translation', 'Apply saved changes and launch the game', 'features/export-and-patch.html#apply-translation-to-your-game'),
            ('Create a patch for players', 'Build a Windows installer to share', 'features/export-and-patch.html#create-a-patch-for-players'),
            ('Install a patch', 'Use the player ZIP or restore the original', 'features/export-and-patch.html#install-a-player-patch'),
            ('I’m a translator', 'Open a shared project and start editing', 'getting-started/shared-project.html'),
            ('I’m an administrator', 'Set up accounts and project access', 'administration/users-and-sharing.html#give-access-deliberately'),
            ('I’m a developer', 'Build your first plugin' if self.profile == 'full' else 'Find the source on GitHub', developer),
        )
        routes = ''.join(
            f'<a href="{url}"><strong>{text}</strong><span>{detail}</span></a>'
            for text, detail, url in paths)
        if 'getting-started/first-translation.html' in self.manual_outputs.values():
            start = start.replace('<ul>', '<nav class="reading-paths" aria-label="Choose a starting point">' +
                                  routes + '</nav><nav class="task-help" aria-label="Guide shortcuts">'
                                  '<a href="getting-started/find-your-task.html">Find a feature</a>'
                                  '<a href="getting-started/game-compatibility.html">Game compatibility</a>'
                                  '<a href="features/import-json.html">Practice without a game</a>'
                                  '<a href="features/projects.html">Manage my projects</a>'
                                  '<a href="features/collaboration.html#human-chat">Chat with a teammate</a>'
                                  '<a href="operations/quick-fixes.html">Fix a problem</a></nav><ul>', 1)
        groups = []
        aliases = {'Administration': 'administer-an-installation', 'Reference': 'licenses-and-source'}
        for section in self.navigation['sections']:
            anchor = ' id="' + aliases[section['title']] + '"' if section['title'] in aliases else ''
            links = ''.join(f'<a href="{relative_url("index.html", page["output"])}">{escape(page["title"])}</a>'
                            for page in self.pages[1:] if page['section'] == section['title'])
            groups.append(f'<section{anchor}><h3>{escape(section["title"])}</h3><div>{links}</div></section>')
        index = '<nav aria-label="All guides" class="guide-index">' + ''.join(groups) + '</nav>'
        # Keep previous public fragments useful after replacing the two long tables.
        return (cover + '<div class="cover-content">' + spotlight + start +
                '<span id="work-on-a-project"></span>' + directory + index +
                '<span id="common-distinctions"></span><div class="answers">' + questions + '</div></div>')

    def nav_html(self, current, output):
        home = self.pages[0]
        entries = [f'<a class="nav-home" href="{relative_url(output, home["output"])}"'+(' aria-current="page"' if current == home['source'] else '')+'>Overview</a>']
        for section in self.navigation['sections']:
            pages = [p for p in self.pages if p['section'] == section['title']]
            opened = any(p['source'] == current for p in pages) or current == home['source'] and section == self.navigation['sections'][0]
            items = ''.join('<a href="'+relative_url(output,p['output'])+'"'+(' aria-current="page"'if p['source']==current else '')+'>'+escape(p['title'])+'</a>' for p in pages)
            entries.append('<details'+(' open'if opened else '')+'><summary>'+escape(section['title'])+'<span aria-hidden="true">⌄</span></summary><div>'+items+'</div></details>')
        return ''.join(entries)

    def shell(self, page, body, headings, search, previous=None, following=None):
        output = page['output']; base = relative_url(output, 'index.html').removesuffix('index.html')
        home_page = output == 'index.html' and body.startswith('<div class="cover">')
        home_navigation = ('<nav class="home-nav" aria-label="On this page">'
                           '<a href="#main-content" aria-current="page">Overview</a>'
                           '<a href="#translate-as-you-play">Overlay</a>'
                           '<a href="#explore-the-guides">Guides</a>'
                           '<a href="#common-questions">FAQ</a>'
                           '<a href="https://discord.gg/YjjMU93gKR" target="_blank" rel="noopener noreferrer">Discord ↗</a></nav>') if home_page else ''
        header_download = ('' if home_page else
            '<a class="download-link" href="https://github.com/DevScriptNeko/ScriptNeko" target="_blank" rel="noopener noreferrer" '
            'aria-label="Download ScriptNeko on GitHub (opens in a new tab)" title="Download ScriptNeko on GitHub">'
            '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/></svg>'
            '<span>Download</span></a>')
        toc = ''.join(f'<li class="toc-level-{level}"><a href="#{escape(anchor,quote=True)}">{escape(label)}</a></li>' for level,anchor,label in headings if 2 <= level <= 3)
        if not toc: toc = '<li><a href="#main-content">Page content</a></li>'
        pages = []
        for label, target in [('Previous',previous),('Next',following)]:
            if target: pages.append(f'<a class="page-step" href="{relative_url(output,target["output"])}"><span>{label}</span><strong>{escape(target["title"])}</strong></a>')
        # Community access also remains at the end of each guide.
        footer_links = self.community_link or ''
        return self.template.substitute(title=escape(page['title']), base=base, section=escape(page['section']),
            nav=self.nav_html(page['source'],output), body=body, toc=toc, pagination=''.join(pages),
            search=search, home=relative_url(output,'index.html'), footer_links=footer_links,
            home_navigation=home_navigation, header_download=header_download,
            home_assets=('<link rel="stylesheet" href="assets/home.css">' if home_page else ''),
            home_font_policy=(" font-src 'self';" if home_page else ''),
            language_label='English', edition_label='English documentation',
            reading=str(max(1,math.ceil(len(plain(body).split())/220))),
            page_kind=('manual-page home-page' if body.startswith('<div class="cover">')
                       else 'manual-page game-page' if output == 'getting-started/game-compatibility.html'
                       else 'manual-page'))

    def source_archive(self):
        for name in ['LICENSE','docs/en/navigation.user.json',*USER_DOWNLOADS]:
            path=self.root/name
            if path.is_file()and path.resolve()in self.allowed:self.read(path)
        if 'LICENSE'not in self.preferred_sources: raise ValueError('A release-allowlisted project LICENSE is required')
        preferred=dict(self.preferred_sources)
        preferred['tools/build_manual_site.py']=Path(__file__).read_bytes()
        preferred['tools/source_snapshot.py']=self.helper_bytes
        for name,raw in self.support_bytes.items():preferred['tools/manual-site/'+name]=raw
        preferred['MANUAL_SOURCE_README.md']=SOURCE_README.encode()
        metadata=dict(format=1,renderer='mistune-'+MISTUNE_VERSION,
            allowlisted_names=sorted(preferred), directories=[], binary_references={},
            preferred_files={name:sha(raw)for name,raw in sorted(preferred.items())})
        preferred['MANUAL_SOURCE.json']=(json.dumps(metadata,ensure_ascii=False,indent=2)+'\n').encode()
        buffer=io.BytesIO()
        with zipfile.ZipFile(buffer,'w',compression=zipfile.ZIP_STORED)as archive:
            for name,raw in sorted(preferred.items()):
                safe_name(name);info=zipfile.ZipInfo(name,(1980,1,1,0,0,0));info.create_system=3
                info.external_attr=(stat.S_IFREG|0o644)<<16;info.compress_type=zipfile.ZIP_STORED
                archive.writestr(info,raw)
        return buffer.getvalue()

    def search_record(self, page, body, headings):
        """Keep phrases, API operations and snippets within their own section."""
        url = page['output']
        parts = re.split(r'(?=<(?:h[2-6] id="|details class="setup-extra" id="))', body)
        chunks = [plain(part) for part in parts]
        offset = len(chunks[0]) + 1
        targets = []
        for (_, anchor, label), chunk in zip(
                (item for item in headings if item[0] >= 2), chunks[1:], strict=True):
            targets.append(dict(title=label, id=anchor, offset=offset))
            offset += len(chunk) + 1
        by_id = {target['id']: target for target in targets}
        if url == 'reference/api.html':
            # Only index contracts the guide already links to in this edition.
            # Keep each verb, path and response code tied to its own operation.
            seen = set()
            for target, part in zip(targets, parts[1:], strict=True):
                for name in re.findall(r'href="(?:\.\./)*(downloads/source/schemas/[\w.-]+\.openapi\.json)"', part):
                    if name in seen:
                        continue
                    seen.add(name)
                    contract = json.loads(self.downloads[name])
                    for path, methods in contract.get('paths', {}).items():
                        for verb, spec in methods.items():
                            if verb not in {'get', 'put', 'post', 'delete', 'options', 'head', 'patch', 'trace'}:
                                continue
                            operation = spec.get('operationId', '')
                            section = by_id.get('edit-one-dialogue', target) if operation == 'updateEntry' else target
                            codes = [code for code in spec.get('responses', {}) if re.fullmatch(r'[1-5]\d\d', code)]
                            section.setdefault('operations', []).append([operation, verb.upper(), path, ' '.join(codes)])
        if url == 'getting-started/game-compatibility.html':
            # Game rows come before the guidance below the table.
            for app, raw_name in re.findall(r'<tr id="steam-([0-9]+)"[^>]*><th scope="row"><strong>(.*?)</strong>', body):
                name = unescape(raw_name)
                position = chunks[0].index('App ID ' + app + ' ')
                targets.append(dict(title=name + ' App ID ' + app, id='steam-' + app,
                                    offset=chunks[0].rindex(name, 0, position)))
            targets.sort(key=lambda target: target['offset'])
        text = ' '.join(chunks)
        # JS String.slice uses UTF-16 code units, including both halves of an emoji.
        if not text.isascii():
            start = extra = 0
            for target in targets:
                end = target['offset']
                extra += len(text[start:end].encode('utf-16-le')) // 2 - (end - start)
                target['offset'] += extra
                start = end
        return dict(title=page['title'], section=page['section'], url=url, headings=targets, text=text)

    def build(self):
        rendered = []; search = []
        for page in self.pages:
            markdown = self.read(page['source']); body, headings = self.render(page,markdown)
            rendered.append((page,body,headings))
            search.append(self.search_record(page, body, headings))
        search_json = json.dumps(search,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026').replace('\u2028','\\u2028').replace('\u2029','\\u2029')
        for index,(page,body,headings) in enumerate(rendered):
            previous=self.pages[index-1]if index else None;following=self.pages[index+1]if index+1<len(self.pages)else None
            self.outputs[page['output']] = self.shell(page,body,headings,search_json,previous,following).encode()
        for name,raw in self.support_bytes.items():
            if name.startswith('assets/'):
                if '/' in name.removeprefix('assets/'): raise ValueError('Unexpected nested site asset')
                self.outputs[name] = raw
        self.outputs.update(self.images)
        self.outputs.update(self.downloads)
        self.outputs['assets/MISTUNE-LICENSE.txt'] = self.support_bytes['MISTUNE-LICENSE.txt']
        if self.profile == 'user':
            self.outputs['.assetsignore'] = b'build.json\n.assetsignore\n'
        if self.profile == 'full':
            self.outputs['downloads/manual-source.zip']=self.source_archive()
        for source,output in USER_DOWNLOADS.items():
            path=self.root/source
            if self.profile == 'user' or path.is_file() and path.resolve() in self.allowed:
                self.read(path)
                self.outputs[output]=self.preferred_sources[source]
        for name,expected in self.inputs.items():
            if self.bundle_path and name in self.binary_references:continue
            if sha((self.root/name).read_bytes())!=expected: raise ValueError('Source changed during build: '+name)
        support_hashes={name:sha(raw)for name,raw in self.support_bytes.items()}
        current_support={p.relative_to(self.support).as_posix():sha(p.read_bytes()) for p in sorted(self.support.rglob('*')) if p.is_file()}
        if self.bundle_path and sha(self.bundle_path.read_bytes())!=self.bundle_sha: raise ValueError('Source bundle metadata changed during build')
        if sha(self.helper_path.read_bytes())!=sha(self.helper_bytes): raise ValueError('Builder helper changed during build')
        if current_support!=support_hashes or sha(Path(__file__).read_bytes())!=self.generator_sha256: raise ValueError('Builder support changed during build')
        manifest=dict(generator=GENERATOR,profile=self.profile,publication='current-guides-only',renderer='mistune-'+MISTUNE_VERSION,generator_sha256=self.generator_sha256,build_helpers={'tools/source_snapshot.py':sha(self.helper_bytes)},build_support=support_hashes,manual_pages=len(self.pages),source_reference_pages=0,source_downloads=len(self.downloads),source_inputs=dict(sorted(self.inputs.items())),files={name:sha(raw)for name,raw in sorted(self.outputs.items())})
        self.outputs['build.json'] = (json.dumps(manifest,ensure_ascii=False,indent=2,sort_keys=True)+'\n').encode()
        self.check_links()
        return self.outputs,manifest

    def check_links(self):
        parsed = {}
        for name,raw in self.outputs.items():
            if name.endswith('.html'):
                parser=DocumentHTML();parser.feed(raw.decode());parsed[name]=parser
        for name,document in parsed.items():
            for href in document.links+document.assets:
                parts=urlsplit(href)
                if parts.scheme or parts.netloc: continue
                target=PurePosixPath(os.path.normpath(str(PurePosixPath(name).parent/unquote(parts.path))).replace('\\','/')).as_posix() if parts.path else name
                if target not in self.outputs: raise ValueError(f'Broken generated link: {name} -> {href}')
                if parts.fragment and target in parsed and unquote(parts.fragment)not in parsed[target].ids:
                    raise ValueError(f'Broken generated anchor: {name} -> {href}')


def publish(output, files, check=False):
    output=Path(output).absolute()
    if output.is_symlink()or any(p.is_symlink()for p in [output,*output.parents]): raise ValueError('Output must not use symlinks')
    existing = list(output.rglob('*')) if output.is_dir() else []
    if any(p.is_symlink() for p in existing): raise ValueError('Managed output contains symlinks')
    if check:
        actual={p.relative_to(output).as_posix():sha(p.read_bytes())for p in output.rglob('*')if p.is_file()}if output.is_dir()else{}
        expected={name:sha(raw)for name,raw in files.items()}
        if actual!=expected: raise ValueError('Generated site is stale or has unexpected files; rebuild it')
        return
    old={}
    if output.exists()and any(output.iterdir()):
        marker=output/'build.json'
        if not marker.is_file(): raise ValueError('Refusing to overwrite unmanaged output')
        data=json.loads(marker.read_text(encoding='utf8'))
        if data.get('generator')!=GENERATOR: raise ValueError('Unrecognized output owner')
        old=data['files']|{'build.json':''}
        present={p.relative_to(output).as_posix()for p in output.rglob('*')if p.is_file()}
        if present!=set(old): raise ValueError('Output has untracked or missing files; preserve them before rebuilding')
    for name,raw in files.items():
        safe_name(name);target=output/name
        if not target.resolve().is_relative_to(output.resolve())or any(p.is_symlink()for p in [target,*target.parents]): raise ValueError('Output path escapes managed directory')
        target.parent.mkdir(parents=True,exist_ok=True)
        temporary=target.with_name(target.name+'.building');temporary.write_bytes(raw);os.replace(temporary,target)
    for name in set(old)-set(files):
        safe_name(name);target=output/name
        if not target.resolve().is_relative_to(output.resolve())or target.is_symlink(): raise ValueError('Unsafe stale generated file')
        target.unlink()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT);parser.add_argument('--output',type=Path)
    parser.add_argument('--profile',choices=('full','user'),default='full',help='Selected current developer guides (default), or selected end-user guides')
    parser.add_argument('--check',action='store_true');parser.add_argument('--source-bundle',action='store_true',help='Rebuild extracted preferred source using MANUAL_SOURCE.json instead of the full app allowlist');args=parser.parse_args()
    try:
        root = args.root.resolve()
        builder = ManualSite
        # Import only the co-located builder. Never execute files from an arbitrary --root.
        if root == ROOT and (ROOT / 'illustrated/build.py').is_file():
            sys.path.insert(0, str(ROOT))
            from illustrated.build import Illustrated
            builder = Illustrated
        site = builder(root, source_bundle=args.source_bundle, profile=args.profile)
        files, manifest = site.build()
        output = args.output or root/('docs/user-site' if args.profile == 'user' else 'docs/site')
        publish(output,files,args.check)
    except (OSError,ValueError,KeyError)as error: parser.exit(1,str(error)+'\n')
    print(json.dumps(dict(status='CHECKED'if args.check else'BUILT',output=str(output),manual_pages=manifest['manual_pages'],reference_pages=manifest['source_reference_pages'],files=len(files)),indent=2))

if __name__=='__main__':main()
