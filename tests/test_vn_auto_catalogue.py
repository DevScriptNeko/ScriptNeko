"""Static local discovery with real bundled adapters and synthetic documents."""
from dataclasses import replace
from hashlib import sha256
from importlib import import_module
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

import pytest

import test_plugin_app as host
from scriptneko.formats import FormatRegistry
from scriptneko.game_assets import GameAssetRegistry
from scriptneko.game_assets.contracts import GameAssetError, GamePackage, profile_from_dict, profile_to_dict
from scriptneko.game_library.models import DiscoveryResult
from scriptneko.sdk import PluginContext
from scriptneko.vn_auto import catalogue
from scriptneko.vn_auto.scan import scan, validate_plan, layout_digest
from test_nscript_nsp import NAMES, name_table, story


def providers(ids):
    assets, formats = GameAssetRegistry(), FormatRegistry()
    for pid in ids:
        context = PluginContext(pid)
        import_module('plugins.' + pid + '.plugin').setup(context)
        for group, register in (('archive_codecs', assets.register_archive_codec),
                                ('image_codecs', assets.register_image_codec),
                                ('package_codecs', assets.register_package_codec),
                                ('formats', formats.register)):
            for codec in getattr(context, group).values():
                register(codec)
    assert not assets.list_profiles()
    return assets, formats


def nsp(root):
    folder = (root / NAMES).parent
    folder.mkdir(parents=True)
    (root / NAMES).write_bytes(name_table())
    for i in range(1, 8):
        (folder / f'session1_{i}.nsp').write_bytes(story())


def pair(root):
    (root / 'lang_jp.ini').write_bytes('%story.one%\tこんにちは\r\n'.encode())
    (root / 'lang_extra_jp.ini').write_bytes('%ui.one%\t開始\n'.encode())


def test_complete_native_package_from_static_index(tmp_path):
    nsp(tmp_path)
    before = {f.relative_to(tmp_path).as_posix(): sha256(f.read_bytes()).hexdigest()
              for f in tmp_path.rglob('*.nsp')}
    result = scan(tmp_path, providers, source_locale='en', target_locale='pl')
    assert result.profile and result.lines == result.speaker_lines == 7
    assert result.profile.source_locales == ('en',)
    assert len(result.witnesses) == 8
    item, = result.profile.sources
    assert isinstance(item, GamePackage)
    assert {file.name: file.sha256 for file in item.files} == before
    assert validate_plan(profile_from_dict(profile_to_dict(result.profile))) == ('vn_nscript_nsp',)
    proof, = result.evidence
    assert proof['original_sha256'] == proof['noop_sha256'] == before
    assert proof['edited_sha256'] != before
    assert proof['edited_sha256'][NAMES] == before[NAMES]
    assert 'Avery' not in str(result.public())
    assert layout_digest(before.keys()) != layout_digest([*before, 'new.nsp'])
    for file, digest in before.items():
        assert sha256((tmp_path / file).read_bytes()).hexdigest() == digest
    (tmp_path / NAMES).unlink()
    assert not scan(tmp_path, providers, source_locale='en').profile


def test_generic_loose_script_requires_syntax_and_resolves_only_one_binding(tmp_path):
    file = tmp_path / 'part.txt'
    file.write_text('Some text\nAnother line', encoding='utf-8')
    assert not scan(tmp_path, providers, source_locale='ja').profile
    file.write_bytes(b'OutputLine(NULL, "jp one", NULL, "original", Line_Normal);\r\n')
    hit = scan(tmp_path, providers, source_locale='ja', target_locale='en')
    assert hit.profile and hit.lines == 1
    assert hit.evidence[0]['edited_sha256'] != hit.evidence[0]['original_sha256']
    assert validate_plan(hit.profile) == ('vn_mgscript_guard',)
    # Both MGScript readers admit the English literal. Never pick by plugin order.
    other = scan(tmp_path, providers, source_locale='en', target_locale='pl')
    assert other.issues['ambiguous'] and not other.profile
    assert not other.witnesses and not other.lines


def test_incomplete_or_wrong_language_never_creates_a_plan(tmp_path):
    pair(tmp_path)
    assert not scan(tmp_path, providers).profile
    assert not scan(tmp_path, providers, source_locale='en').profile
    ok = scan(tmp_path, providers, source_locale='ja')
    assert ok.profile and ok.lines == 2
    source, = ok.profile.sources
    archive = replace(source.archive, config={'variant': 'untrusted'})
    with pytest.raises(GameAssetError, match='compatibility'):
        validate_plan(replace(ok.profile, sources=(replace(source, archive=archive),)))
    (tmp_path / 'lang_jp.ini').unlink()
    assert not scan(tmp_path, providers, source_locale='ja').profile


def test_cancel_is_not_mistaken_for_a_malformed_file(tmp_path):
    pair(tmp_path)

    def cancel():
        raise InterruptedError

    with pytest.raises(InterruptedError):
        scan(tmp_path, providers, source_locale='ja', check=cancel)


def test_hint_and_image_only_never_activate_a_plugin(tmp_path):
    rows, hints = catalogue._load()
    active = {ext for row in rows if catalogue._has_text(row) for ext in row['extensions']}
    sample = sorted(hints - active - catalogue._COMMON - {'.rpa', '.asar', '.ami', '.hfa', '.nsa', '.sar'})[0]
    (tmp_path / ('static' + sample)).touch()
    (tmp_path / 'art.png').touch()
    hit = scan(tmp_path, lambda ids: pytest.fail(str(ids)))
    assert not hit.profile and not hit.lines and not hit.images
    assert hit.issues == {'profile_hint': 1}


def test_gmd_cross_directory_language_selection_and_scope(tmp_path):
    from test_rewrite_gmd import fixture
    for sub in ('BB/msg', 'GO/script/output'):
        folder = tmp_path / 'nativeDX11x64' / sub
        folder.mkdir(parents=True)
        (folder / 'same_jpn.gmd').write_bytes(fixture(['Original']))
        (folder / 'same_eng.gmd').write_bytes(fixture(['English', 'Another line']))
    ja = scan(tmp_path, providers, source_locale='ja', target_locale='pl')
    assert ja.profile and ja.lines == 2 and ja.issues['language_variant'] == 2
    assert all(f.name.endswith('_jpn.gmd') for f in ja.profile.sources)
    en = scan(tmp_path, providers, source_locale='en', target_locale='pl')
    assert en.profile and en.lines == 4 and len(en.witnesses) == 2
    missing = scan(tmp_path, providers, source_locale='ko')
    assert not missing.profile and missing.issues['source_language'] == 1
    (tmp_path / 'different_jpn.gmd').write_bytes(fixture())
    assert not scan(tmp_path, providers, source_locale='ja').profile


@pytest.mark.parametrize(('locale', 'expected'), [('en', 'ENG'), ('ko', 'KOR'), ('zh-Hans', 'CHN'),
                                                 ('zh-Hant', None), ('ja', None), (None, None)])
def test_stsc_slot_selection_does_not_guess_a_language_or_precedence(locale, expected):
    row = {'codec_id': 'vn_filename_texture:pck'}
    matches = [slot for slot in ('ENG', 'KOR', 'CHN') if catalogue._selected(
        row, f'Data/{slot}/Script/Script.pck', locale)]
    assert matches == ([expected] if expected else [])


@pytest.mark.parametrize(('head', 'expected'), [
    (b'Filename' + b' ' * 12, 'vn_filename_texture:pck'),
    (b'GDPC', 'vn_godot_container:pck'),
    (b'Filename   ', None),
    (b'MZGDPC', None),
])
def test_pck_header_rejects_unrelated_formats_before_full_read(head, expected):
    rows = (r for r in catalogue._load()[0] if '.pck' in r['extensions'])
    assert {r['codec_id'] for r in rows if catalogue._plausible(r, 'data.pck', head)} == (
        {expected} if expected else set())


def test_unavailable_bundle_and_multiple_families_fail_closed(tmp_path):
    pair(tmp_path)

    def unavailable(ids):
        raise GameAssetError('plugin_unavailable', 'Unavailable')

    unavailable_hit = scan(tmp_path, unavailable, source_locale='ja')
    assert not unavailable_hit.profile and unavailable_hit.issues['codec_unavailable']
    (tmp_path / 'script.txt').write_bytes(b'OutputLine(NULL, "jp", NULL, "en", Line_Normal);')
    result = scan(tmp_path, providers, source_locale='ja')
    assert not result.profile and result.issues['ambiguous']


class CatalogueIntakeTests(host.AppTestCase):
    def wait(self, call):
        end = monotonic() + 40
        while monotonic() < end:
            value = call()
            if value['state'] in ('ready', 'failed', 'cancelled'):
                self.assertEqual(value['state'], 'ready', value)
                return value
            sleep(.02)
        self.fail('Native import timeout')

    def test_native_group_through_folder_selection_import_and_export(self):
        self._native_pair_roundtrip(nested=False)

    def test_native_group_through_wrapper_folder_selection_import_and_export(self):
        self._native_pair_roundtrip(nested=True)

    def _native_pair_roundtrip(self, nested):
        base = '/api/v1/local-game-library/'
        rt = host.application._get_current_object()
        client = rt.app.test_client()
        host.authenticate(client)
        selected = rt.paths.root / 'unknown'
        root = selected / 'Game' / 'Release' if nested else selected
        root.mkdir(parents=True)
        pair(root)
        for value in (None, '', 5, 'ja_JP', 'x' * 129):
            response = client.post(base + 'vn-detections', json={'source_locale': value})
            self.assertEqual(response.status_code, 400)
        # Supply the library capability and the picker as a unit on every OS.
        with patch.object(rt.game_library, 'discover', return_value=DiscoveryResult(())), \
                patch('scriptneko.adapters.local_game_native.WindowsDirectoryPicker') as picker:
            picker.return_value.return_value = selected
            req = {'source_locale': 'ja', 'target_locale': 'pl'}
            response = client.post(base + 'vn-detections', json=req)
            self.assertEqual(response.status_code, 202, response.json)
            detection = self.wait(lambda: rt.game_library.status(1, response.json['detection_id']))
        self.assertEqual(detection['vn'].get('nested', False), nested)
        candidate, = detection['candidates']
        self.assertEqual(len(candidate['files']), 2)
        token = {'selection_id': candidate['selection_id']}
        active = client.post(base + 'vn-activate', json=token)
        self.assertEqual(active.status_code, 200, active.json)
        item, = active.json['items']
        self.assertEqual(item['source_locales'], ['ja'])
        self.assertEqual(len(item['sources'][0]['files']), 2)
        operation = uuid4().hex
        plan = dict(**token, **req, operation_id=operation, name='Pair', folder='Native-pair',
                    import_kinds=['dialogue'])
        job = client.post(base + 'imports', json=plan)
        self.assertIn(job.status_code, (200, 202), job.json)
        receipt = self.wait(lambda: rt.game_asset_projects.status(1, operation))
        self.assertTrue(receipt['inspection']['native_export_supported'])
        self.assertEqual(len(receipt['files']), 2)
        project = receipt['project']['id']
        exports = rt.game_asset_exports
        key = uuid4().hex
        exports.prepare(1, project, key, include_images=True)
        outputs = self.wait(lambda: exports.status(1, key))['outputs']
        self.assertEqual(len(outputs), 2)
        for output in outputs:
            path = exports.file(1, project, key, output['name'])[0]
            self.assertEqual(path.read_bytes(), (root / output['name']).read_bytes())
