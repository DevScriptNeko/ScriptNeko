"""Isolated UI fixture: real templates/scripts, synthetic data, no production DB/API.

Run with a Python environment containing Jinja2, then browse localhost:20134.
Only binds loopback. Mutations are kept in memory and never forwarded anywhere.
"""
import json
import re
import sys
import struct
import zlib
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

ROOT = Path(__file__).resolve().parents[1]
from jinja2 import Environment, FileSystemLoader, PrefixLoader, ChoiceLoader, select_autoescape

ENV = Environment(loader=ChoiceLoader([PrefixLoader({'@host': FileSystemLoader(ROOT / 'templates')}), FileSystemLoader(ROOT / 'appearance' / 'neko')]), autoescape=select_autoescape())
ENV.globals['url_for'] = lambda endpoint, filename: '/static/' + filename
ENV.globals['appearance_url'] = lambda filename, **query: '/appearance/assets/neko/' + filename
CONTEXT = dict(project_id='mobile-fixture', folder='MobileTest', project_name='MobileTest', username='Mobile QA', user_id=1,
               user_role='admin', is_admin=True, is_logged_in=True, user_roles=[],
               chat_enabled=True, can_download=True, presence_name='Mobile QA',
               server_python='python', server_appdir='test', local_overlay_allowed=False)
FILES = [dict(document_id=name, file_key=f'scenes/{name}.json', entry_count=3, translated_count=2,
              status='incomplete', pipeline_status='translated')
         for name in ['01_prologue', '02_a_very_long_filename_to_verify_mobile_truncation', '03_epilogue']]
DIALOGUES = [dict(id=i, project_id='mobile-fixture', document_id=FILES[0]['document_id'], revision=0, unit_id=str(i), source_text='Welcome to the Island. {name=Setsuna} [pause] ' + 'A long reference sentence. ' * 5,
                  target_text=f'Witaj na wyspie. Dialog {i}. {{name=Setsuna}} [pause]',
                  speaker='Setsuna', file_key=FILES[0]['file_key'], entry_status='translated',
                  is_locked=False, lock_note='', last_edited_by='Mobile QA', updated_at='2026-09-08T12:00:00')
             for i in range(1, 4)]
TASK = dict(id=1, title='Sprawdź długą wypowiedź i formatowanie tagów na telefonie', body='Opis testowy. ' * 30,
            revision=0, can_delete=True,
            status='todo', category='other', created_at='2026-09-08T12:00:00', creator_username='Mobile QA',
            assigned_to=1, assignee_username='Mobile QA', comment_count=1, file_key=FILES[0]['file_key'], entry_id=1)
BASE = dict(success=True, files=FILES, dialogues=DIALOGUES, terms=[dict(id=1, term='Island', translation='Wyspa', notes='Przykładowa notatka słownikowa. ' * 8)],
            groups=[], users=[dict(id=1, username='Mobile QA', role='admin', roles=['translator'], online=True)],
            speakers=[dict(speaker='Setsuna', has_avatar=False)], tasks=[TASK], task=TASK,
            attachments=[dict(id=1), dict(id=2)], comments=[], history=[], edits=[], results=[], suggestions=[],
            notifications=[], messages=[], total=0, unread_count=0, info_text='Testowy opis projektu. ' * 10,
            project=dict(total_files=3, completed_files=1, total_dialogues=9, translated_dialogues=6,
                         total_edits=120, total_words=24000, total_chars=160000,
                         pipeline_files=dict(untranslated=1, translated=1, approved=1),
                         pipeline_dialogues=dict(untranslated=3, translated=4, approved=2)), activity=[], leaderboard=[])

def render(template='editor.html', guest=False):
    context = CONTEXT | (dict(is_admin=False, is_logged_in=False, user_id=None, user_role='guest') if guest else {})
    return ENV.get_template(template).render(**context)

def validate():
    out = ROOT / '.mobile-test'
    out.mkdir(exist_ok=True)
    def chunk(name, data):
        return struct.pack('!I', len(data)) + name + data + struct.pack('!I', zlib.crc32(name + data))
    pixels = b''.join(b'\0' + bytes([224, 231, 255]) * 900 for _ in range(500))
    png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('!2I5B', 900, 500, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(pixels)) + chunk(b'IEND', b'')
    (out / 'annotation-fixture.png').write_bytes(png)
    for role in ['admin', 'guest']:
        html = render(guest=role == 'guest')
        ids = re.findall(r'\bid="([^"]+)"', html.split('<script>\nconst FOLDER')[0])
        assert len(ids) == len(set(ids)), 'Duplicate HTML IDs'
        assert all(name in ids for name in ['mobile-backdrop', 'mobile-files-toggle', 'editor-files', 'editor-project-tools'])
        scripts = [body for attrs, body in re.findall(r'<script([^>]*)>(.*?)</script>', html, re.S)
                   if 'application/json' not in attrs]
        (out / f'{role}-inline.js').write_text('\n;\n'.join(scripts), encoding='utf-8')
    stats = render('editor_stats.html')
    (out / 'stats-inline.js').write_text('\n;\n'.join(re.findall(r'<script(?:\s[^>]*)?>(.*?)</script>', stats, re.S)), encoding='utf-8')
    print('Admin/guest templates render; HTML IDs are unique.', flush=True)

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def respond(self, content, kind='application/json'):
        body = content.encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', kind + '; charset=utf-8')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if '/attachments/' in path and path.endswith('/content'):
            body = (ROOT / '.mobile-test' / 'annotation-fixture.png').read_bytes()
            self.send_response(200)
            self.send_header('Content-Type', 'image/png')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path.startswith(('/static/', '/appearance/assets/neko/')):
            package_asset = path.startswith('/appearance/')
            prefix = '/appearance/assets/neko/' if package_asset else '/static/'
            name = path.removeprefix(prefix)
            if name == 'socket.io.min.js':
                return self.respond('window.io = () => ({on(event, callback) {  }, emit() {}, timeout(){return this;}});', 'text/javascript')
            asset_root = ROOT / 'appearance' / 'neko' if package_asset else ROOT / 'static'
            file = (asset_root / name).resolve()
            if file.parent != asset_root or not file.is_file():
                self.send_error(404)
                return
            return self.respond(file.read_text(encoding='utf-8'), 'text/css' if name.endswith('.css') else 'text/javascript')
        if path.endswith('/stats'):
            return self.respond(render('editor_stats.html'), 'text/html')
        if '/api/' not in path and not path.startswith('/admin/'):
            html = render(guest='guest=1' in self.path)
            lang = parse_qs(urlparse(self.path).query).get('lang', [''])[0]
            if lang in ('en', 'pl'):
                html = html.replace('<head>', '<head><script>localStorage.setItem("gtr_lang", ' + json.dumps(lang) + ');</script>', 1)
            return self.respond(html, 'text/html')
        data = dict(BASE)
        query = parse_qs(urlparse(self.path).query)
        offset = int(query.get('offset', ['0'])[0])
        limit = int(query.get('limit', ['20'])[0])
        if path.endswith('/dialogue-search'):
            results = [DIALOGUES[i % 3] | dict(id=i+1, unit_id=str(i+1)) for i in range(45)]
            data.update(results=results[offset:offset+limit], total=len(results), snapshot='a'*64, offset=offset, next_offset=offset+limit if offset+limit<len(results) else None)
        if path.endswith('/entries'):
            data.update(dialogues=DIALOGUES[offset:offset+limit], total=len(DIALOGUES), snapshot='a'*64, offset=offset, next_offset=offset+limit if offset+limit<len(DIALOGUES) else None)
        if path.endswith('/hook-index'):
            rows = [row | {'document_id': FILES[0]['file_key'], 'unit_order': i} for i, row in enumerate(DIALOGUES)]
            data.update(entries=rows[offset:offset+limit], total=len(rows), snapshot='a'*64, offset=offset, next_offset=offset+limit if offset+limit<len(rows) else None)
        if path.endswith('/dialogue-matches'):
            data.update(matches=[],total=0,snapshot='a'*64,offset=offset,next_offset=None)
        if path.endswith('/activity'):
            edits = [dict(id=i, entry_id=1, file_key=FILES[0]['file_key'], unit_id='1', username='Mobile QA',
                          edited_at='2026-09-08T12:00:00', old_text='Previous text', new_text='Corrected text ' * 30) for i in range(65)]
            data.update(edits=edits[offset:offset+limit], total=len(edits))
        return self.respond(json.dumps(data))

    def do_POST(self):
        length = int(self.headers.get('Content-Length', 0))
        raw = self.rfile.read(length)
        if re.search(r'/documents/[^/]+/entries/[0-9]+$', self.path):
            data = json.loads(raw or b'{}')
            for dialogue in DIALOGUES:
                if dialogue['id'] == int(self.path.rsplit('/',1)[-1]):
                    dialogue.update(data.get('changes', {}))
                    dialogue['revision'] += 1
                    return self.respond(json.dumps(dict(success=True,entries=[dialogue],operation_id=data.get('operation_id'))))
        return self.respond(json.dumps(BASE))

    do_PATCH = do_POST

if __name__ == '__main__':
    validate()
    if '--validate' not in sys.argv:
        print('Isolated mobile preview: http://127.0.0.1:20134/editor/MobileTest/', flush=True)
        ThreadingHTTPServer(('127.0.0.1', 20134), Handler).serve_forever()
