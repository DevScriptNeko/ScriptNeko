# SPDX-License-Identifier: GPL-3.0-only
"""Project qualified feed author names without changing stored native references."""

from functools import lru_cache
from hashlib import sha256

from scriptneko.adapters.native_game_binding import validate_import_binding
from scriptneko.game_assets.workspace import load_workspace
from scriptneko.paths import within
from scriptneko.sdk import FormatError, GameAssetError


VERSION = '1.10.0'
PROFILE_PREFIX = 'profile_until_then_localization:windows-steam-1574820-pck-'
RAW_PINS = {
    'de': 'fd32d663f8644615e8d9231a352c2bab5d4f302ace3147b078363a3c60629a45',
    'en': 'f60a7a0323e4da8a50c2872150f69ddd8b1b6fcab01f22d62e9397d70766b5a8',
    'es': 'e6ee105841f521d882d3c47f9002c0db39c545bd36fe0b7a8905fa597604ca64',
    'fil': '009a4c6d89649be9ee6ec9e9ac58081fa7d886cbe78dc5441fb62698893f9aa0',
    'fr': '02ca90d79643c3a5eb5f94d0bb08fd5d227368bc419ee354ca38bfb07691aba8',
    'it': '0dd126be70802827fa2fdd2891dcdc0897c26337be285c24d6084a7ffafc2ba0',
    'ja': 'a2385542bc9fe0e8e8e4cc39f0d107e8afdc671d7ee600725ce312d4e4aeded0',
    'zh-CN': '6af56cb3495892472f59be29daf1866d4bd5b62d2202f67e8050f1704b557dd6',
}
STABLE = {'codec_id': 'vn_until_then_social:stable-feed-authors-and-names', 'version': '1.0.0',
          'config': {'variant': 'until-then-stable-author-refs-and-fb-labels-v1'}}
LEGACY = 'vn_until_then_social:feed-with-choices'
LEGACY_CONFIG = {'variant': 'until-then-pck-fb-messages-and-choices-v2'}
LIMIT = 2 * 1024**2


def target_for(job):
    profile, intent = job.get('profile', {}), job.get('intent', {})
    locale = intent.get('source_locale')
    if (job.get('state') != 'ready' or locale not in RAW_PINS or profile.get('version') not in (VERSION, '1.11.0', '1.15.0', '1.16.0', '1.17.0', '1.18.0')
            or profile.get('profile_id') != PROFILE_PREFIX + locale.lower() + ('-v11' if profile.get('version') == VERSION else '-v12' if profile.get('version') == '1.11.0' else '-v16' if profile.get('version') == '1.15.0' else '-v17' if profile.get('version') == '1.16.0' else '-v18' if profile.get('version') == '1.17.0' else '-v19')):
        return None
    member = 'assets/databases/fb' + ('' if locale == 'en' else '_' + locale) + '.json'
    return member, RAW_PINS[locale]


def text_pin(text):
    return sha256(text.encode('utf-8')).hexdigest()


class StableAuthorDisplay:
    def __init__(self, runtime):
        self.runtime = runtime
        self.labels = lru_cache(maxsize=8)(self._labels)

    def _labels(self, raw):
        formats = self.runtime.templates.registry
        stable = formats.parse(STABLE['codec_id'], raw, STABLE['config'])
        legacy = formats.parse(LEGACY, raw, LEGACY_CONFIG)
        if len(legacy.units) != 1129 or len(stable.units) != 3199:
            return {}
        labels = {}
        for author, display in zip(stable.units[:len(legacy.units)], legacy.units, strict=True):
            if (author.key != display.key or author.source != display.source or not author.speaker
                    or not display.speaker or len(display.speaker.encode('utf-8')) > 512
                    or not display.speaker.isprintable()):
                return {}
            labels[author.key] = author.speaker, text_pin(author.source), display.speaker
        return labels

    def __call__(self, connection, project, rows):
        identity = project.metadata.get('_game_assets_import')
        candidates = [row for row in rows if isinstance(row.get('speaker'), str)
                      and row['speaker'].startswith('fb://') and isinstance(row.get('source_text'), str)]
        if not identity or not candidates:
            return
        try:
            imports = self.runtime.game_asset_projects
            job = imports._load(identity)
            target = target_for(job)
            if target is None:
                return
            member, expected = target
            workspace = load_workspace(within(imports._directory(identity), 'workspace'))
            validate_import_binding(job, workspace, project)
            asset = next((item for item in workspace.manifest['assets']
                          if item['kind'] == 'dialogue' and item['member_name'] == member and item['codec'] == STABLE), None)
            if asset is None or asset['native_sha256'] != expected:
                return
            with within(workspace.root, asset['document_path']).open('rb') as stream:
                raw = stream.read(LIMIT+1)
            if len(raw) > LIMIT or sha256(raw).hexdigest() != expected:
                return
            labels = self.labels(raw)
            for row in candidates:
                if row.get('file_key') != asset['document_path']:
                    continue
                label = labels.get(row.get('unit_id'))
                if label and label[:2] == (row['speaker'], text_pin(row['source_text'])):
                    row['speaker_display_label'] = label[2]
        except (OSError, ValueError, TypeError, KeyError, GameAssetError, FormatError):
            return
