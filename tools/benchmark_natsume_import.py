# SPDX-License-Identifier: GPL-3.0-only
"""Measure a real, local Natsume JA import in an isolated ScriptNeko app.

Run from the source root using the development environment. The test fixture
creates its own database and removes its data after verification. No game
binary is launched. The only discovery result supplied is the chosen folder.
"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter, sleep
from types import SimpleNamespace
from uuid import uuid4

from test_plugin_app import application_fixture

BASELINE = '7b17ffd68b6881b1e9f9ceb5d863814939d4098116bf311194f9d7453d0aba33'


def check(ok, label):
    if not ok:
        raise RuntimeError(label)


def verify(runtime, directory, project):
    manifest = json.loads((directory / 'workspace' / 'workspace.json').read_bytes())
    published = json.loads((directory / 'publication.json').read_bytes())
    assets = manifest['assets']
    checksum = sha256(json.dumps(assets, sort_keys=True).encode()).hexdigest()
    print('assets SHA-256', checksum)
    check(checksum == BASELINE, 'Manifest differs from the R16 reference output')
    sources = manifest['sources']
    check(len(sources) == 161 and sum(s['size'] for s in sources) == 3368172907, 'Source inventory mismatch')
    images = {f['image_path']: f['png_sha256'] for a in assets if a['kind'] == 'image' for f in a['frames']}
    docs = {a['document_path']: a['native_sha256'] for a in assets if a['kind'] == 'dialogue'}
    check(len(assets) == 4510 and len(images) == 8935 and len(docs) == 22, 'Incomplete asset inventory')
    check(published['images'].keys() == images.keys(), 'Publication images differ')
    check(published['documents'].keys() == docs.keys(), 'Publication documents differ')
    for path, digest in docs.items():
        dest = runtime.paths.projects / project['folder'] / path
        check(sha256(dest.read_bytes()).hexdigest() == digest, 'Published dialogue changed')

    key = (project['id'],)
    with runtime.project_work() as work:
        db = work.connection
        print('SQLite page size', db.execute('PRAGMA page_size').fetchone()[0])
        check(db.execute('PRAGMA quick_check').fetchone()[0] == 'ok', 'SQLite integrity failure')
        check(db.execute('PRAGMA foreign_key_check').fetchone() is None, 'Foreign key failure')
        baselines = dict(db.execute('''SELECT d.file_key,b.source_hash FROM documents d
            JOIN document_baselines b ON b.document_id=d.id WHERE d.project_id=?''', key))
        check(baselines == docs, 'Dialogue baselines differ')
        receipts = {r[0] for r in db.execute(
            'SELECT operation_id FROM project_graphic_operations WHERE project_id=?', key)}
        check(receipts == {sha256((directory.name + '\0' + p).encode()).hexdigest()[:32] for p in images},
              'Graphic receipt set differs')
        versions = {}
        for path, graphic, version, digest, blob in db.execute('''SELECT g.game_path,g.id,v.id,v.sha256,b.sha256
                FROM project_graphics g JOIN project_graphic_versions v ON g.current_source_version_id=v.id
                JOIN project_graphic_blobs b ON v.blob_id=b.id WHERE g.project_id=?''', key):
            check(blob == digest and path not in versions, 'Graphic version mismatch')
            check(published['images'].get(path) == {'graphic_id': graphic, 'source_version_id': version},
                  'Publication binding mismatch')
            versions[path] = digest
        check(versions == images, 'Graphic digest inventory differs')
        count = size = 0
        for digest, data in db.execute('SELECT sha256,content FROM project_graphic_blobs WHERE project_id=?', key):
            check(sha256(data).hexdigest() == digest, 'Damaged graphic content')
            count += 1
            size += len(data)
        check((count, size) == (5409, 4564581096), 'Graphic storage inventory differs')
    print('Verified 161 sources, 22 dialogues, 8935 frames and receipts, 5409 distinct images, SQLite OK')


def measure(runtime, root):
    ids = ('vn_unity_container', 'vn_natsume', 'profile_natsume')
    runtime.config.update({'PLUGINS': {k: {'enabled': True} for k in ids}})
    for plugin in ids:
        runtime.plugins.load(plugin)
    library = runtime.game_library
    owner = runtime.game_asset_projects
    installation = SimpleNamespace(store='steam', store_id='3344960', root=root,
                                   name='Natsume Yujincho', manifest_evidence={})
    library.discover = lambda: SimpleNamespace(installations=(installation,), diagnostics=())
    item = library.scan(1)['items'][0]
    detection = perf_counter()
    status = library.detect(1, item['installation_id'])
    while status['state'] == 'detecting':
        sleep(.1)
        status = library.status(1, status['detection_id'])
    print('Detection seconds (separate)', round(perf_counter() - detection, 2))
    candidate = next((c for c in status.get('candidates', [])
                      if c['profile_id'] == 'profile_natsume:steam-windows-ja'), None)
    check(candidate is not None, 'The reference Japanese Steam profile was not detected')
    operation = uuid4().hex
    start = perf_counter()
    library.start_import(1, dict(operation_id=operation, selection_id=candidate['selection_id'],
                                 name='Bench', folder='Bench', source_locale='ja', target_locale='pl',
                                 import_kinds=['dialogue', 'image']))
    last = None
    tick = 0
    while True:
        job = owner._load(operation)
        elapsed = perf_counter() - start
        progress = job.get('progress') or {}
        phase = job['state'], progress.get('phase')
        if phase != last or elapsed >= tick:
            print(round(elapsed, 2), *phase, progress.get('done'), progress.get('total'), flush=True)
            last, tick = phase, elapsed + 25
        if job['state'] in ('ready', 'failed', 'cancelled'):
            break
        sleep(.35)
    check(job['state'] == 'ready', str(job.get('error') or job['state']))
    print('Import seconds', round(elapsed, 2), 'below 360 s', elapsed < 360, flush=True)
    verify(runtime, owner._directory(operation), job['project'])
    return job


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path, help='Local Natsume Yujincho installation folder')
    folder = parser.parse_args().game.absolute()
    check(folder.is_dir(), 'Missing game installation folder')
    with application_fixture() as app:
        measure(app.extensions['scriptneko'], folder)
    print('Temporary application removed')
