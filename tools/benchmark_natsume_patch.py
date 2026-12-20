# SPDX-License-Identifier: GPL-3.0-only
"""Time a single Japanese dialogue edit through export and ZIP creation.

Uses a private application/database, never writes to the installation and
does not run the generated installer. Import and independent checks are
excluded from the two timed user operations.
"""
import argparse
from hashlib import file_digest
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, sleep
from uuid import uuid4
from zipfile import ZipFile

from benchmark_natsume_import import application_fixture, check, measure
from scriptneko.game_patches import delta, reader
from scriptneko.services.edits import Actor, Edit


def edit_one(rt, project, manifest):
    key = next(a['document_path'] for a in manifest['assets'] if a['member_name'] == 'tables/adv_page_ja.table')
    actor = Actor(1)
    plan = rt.document_imports.preview(actor, project, {'source_key': key})['plan']
    check(len(plan['changes']) == 19593, 'Unexpected scenario size')
    rt.document_imports.apply(actor, project, plan['id'], {'choices': {c['key']: 'import' for c in plan['changes']}})
    with rt.edit_work() as work:
        entry = work.connection.execute(
            """SELECT e.* FROM translator_editor_entries e JOIN documents d ON d.id=e.document_id
               WHERE d.project_id=? AND d.file_key=? ORDER BY e.unit_order LIMIT 1""", (project, key)).fetchone()
    target = 'Test PL ' + entry['source_text']
    change = Edit(project, entry['document_id'], entry['id'], entry['revision'], {'target_text': target})
    rt.edits.apply(actor, [change], uuid4().hex)
    return entry['unit_id'], target


def timed(label, start, status):
    begin = perf_counter()
    start()
    while True:
        job = status()
        elapsed = perf_counter() - begin
        if job['state'] in ('ready', 'failed', 'cancelled'):
            check(job['state'] == 'ready', str(job.get('error') or job['state']))
            print(label, 'seconds', round(elapsed, 2), flush=True)
            return job, elapsed
        sleep(.25)


def evidence(path):
    with path.open('rb') as stream:
        return {'size': path.stat().st_size, 'sha256': file_digest(stream, 'sha256').hexdigest()}


def verify(workspace, delivery, archive, package, outputs, edit):
    from plugins.vn_natsume.plugin import JA, CAT, Tables
    from plugins.vn_natsume.text import Text, CFG
    manifest = json.loads((workspace / 'workspace.json').read_bytes())
    original = {s['name']: s for s in manifest['sources']}
    receipts = {s['name']: {'sha256': s['sha256'], 'size': s['size']} for s in outputs}
    paths = {p.relative_to(delivery).as_posix() for p in delivery.rglob('*') if p.is_file()}
    check(paths == receipts.keys() == original.keys() and len(outputs) == len(paths) == 161, 'Native files differ')
    for name in paths:
        check(evidence(delivery / name) == receipts[name], 'Native output mismatch')
    with (delivery / JA).open('rb') as stream:
        units = Text().parse(Tables(stream).payload('adv_page_ja'), CFG).units
    check({u.key: u.source for u in units}[edit[0]] == edit[1], 'Missing edited text')
    check(evidence(archive) == {k: package[k] for k in ('size', 'sha256')}, 'Patch ZIP mismatch')
    with TemporaryDirectory() as scratch, ZipFile(archive) as z:
        check(z.testzip() is None, 'ZIP CRC mismatch')
        exe = Path(scratch) / 'ScriptNekoPatcher.exe'
        exe.write_bytes(z.read(exe.name))
        release = reader.load_release(exe)
        files = release['files']
        check(len(files) == len(paths) and {f['name'] for f in files} == paths, 'Patch inventory differs')
        check({f['name'] for f in files if f['payload']} == {JA, CAT}, 'Unexpected changed files')
        for f in files:
            name, payload = f['name'], f['payload']
            check(f['original'] == {k: original[name][k] for k in ('size', 'sha256')}, 'Wrong original')
            check(f['output'] == receipts[name], 'Wrong patch output')
            if payload:
                with (workspace / original[name]['original_path']).open('rb') as src, reader.checked_stream(
                        exe, payload['path'], payload) as data:
                    actual = delta.decode(src, data, BytesIO(), original_size=f['original']['size'],
                                          output_size=f['output']['size'], algorithm=payload['algorithm'])
                check(actual == receipts[name], 'Decoded patch differs from export')
    print('Verified 161 files, edited dialogue, ZIP, embedded manifest and both reconstructed files')


def benchmark(rt, job):
    pid = job['project']['id']
    workspace = rt.game_asset_projects._directory(job['import_id']) / 'workspace'
    edit = edit_one(rt, pid, json.loads((workspace / 'workspace.json').read_bytes()))
    ex, pr = rt.game_asset_exports, rt.game_patch_releases
    eid, rid = uuid4().hex, uuid4().hex
    branding = dict(title='Natsume test', version='1.0', author='Test', accent='#8b5cf6', welcome='Witaj',
                    instructions='Wybierz folder gry.', changelog='Test', credits='Test', completion='Gotowe', banner=None)
    body = dict(operation_id=rid, export_id=eid, branding=branding)
    exported, t1 = timed('Export', lambda: ex.prepare(1, pid, eid, include_images=False), lambda: ex.status(1, eid))
    check(exported['selection'] == dict(include_images=False, translated_units=1, localized_frames=0,
                                        original_frames=8935), 'Unexpected selection')
    release, t2 = timed('Patch', lambda: pr.prepare(1, pid, body), lambda: pr.status(1, pid, rid))
    print('Total seconds', round(t1 + t2, 2), 'below 180 s', t1 + t2 < 180, flush=True)
    verify(workspace, rt.game_asset_projects._directory(eid) / 'delivery', pr._directory(rid) / 'patch.zip',
           release['package'], exported['outputs'], edit)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('game', type=Path, help='Local Natsume Yujincho installation folder')
    folder = parser.parse_args().game.absolute()
    check(folder.is_dir(), 'Missing game installation folder')
    with application_fixture() as app:
        runtime = app.extensions['scriptneko']
        benchmark(runtime, measure(runtime, folder))
    print('Temporary application removed')
