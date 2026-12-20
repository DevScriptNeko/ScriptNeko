# SPDX-License-Identifier: GPL-3.0-only
"""Source-bound display labels for the optional 1.11 Ink speaker identities."""
import json
from functools import lru_cache
from hashlib import sha256

from scriptneko.game_assets.workspace import load_workspace
from scriptneko.paths import within
from scriptneko.sdk import FormatError, GameAssetError
from .native_game_binding import validate_import_binding


ROSTERS = {'de': 'e36a499f7b2b27c2e7c6b5b05bbb96295d0905c6fd59b76da42e640f5612ffd7', 'en': '196074f3cab55ead989d84a7c1600bab291c2ad966e9ee76da716b7356ca064a', 'es': '7dc683a5b200a1e17aaf4835c399c13a4092ffafc1fec0779870a64df4a58155', 'fil': '196074f3cab55ead989d84a7c1600bab291c2ad966e9ee76da716b7356ca064a', 'fr': '36bdfa1cd287e435794a2bc707c21ce333c0d8a8ed6adce5f5b57a10987c0e5e', 'it': '5ce826db16ce72e6e41c75120d1a3c56707cd3f4c387b9658cfe33254871360b', 'ja': '212ac297ebe0eedf8e2c44c3a2889999b668dfc63f25d45e5c22b52b245b2590', 'zh-CN': '1a8318da1f275521cb6c7da0697585146eb4e9871e73b5182cd308d9a6c88edf'}
PREFIX = 'profile_until_then_localization:windows-steam-1574820-pck-'
INK = {'codec_id': 'vn_inkcpp:until-then-roster', 'version': '1.0.0',
       'config': {'variant': 'inkcpp-2021-v0-until-then-roster-v1'}}


LOCAL = {'codec_id': 'vn_inkcpp:until-then-fragments', 'version': '1.0.0', 'config': {'variant': 'inkcpp-2021-v0-until-then-fragments-v1'}}


TYPING = {'codec_id': 'vn_inkcpp:until-then-typed-lines', 'version': '1.0.0', 'config': {'variant': 'inkcpp-2021-v0-until-then-typed-lines-v1'}}


SELECTORS = {'codec_id': 'vn_inkcpp:until-then-selector-lines', 'version': '1.0.0', 'config': {'variant': 'inkcpp-2021-v0-until-then-selector-lines-v1'}}


CONTEXT = {'codec_id': 'vn_inkcpp:until-then-context-lines', 'version': '1.0.0', 'config': {'variant': 'inkcpp-2021-v0-until-then-context-lines-v1'}}


def body(workspace, asset, maximum):
    with within(workspace.root, asset['document_path']).open('rb') as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum or sha256(raw).hexdigest() != asset['native_sha256']:
        raise ValueError('Selected native text snapshot changed')
    return raw


class InkActorDisplay:
    def __init__(self, runtime):
        self.runtime = runtime
        self.labels = lru_cache(maxsize=4)(self._labels)

    def _labels(self, raw, local):
        codec = CONTEXT if local == 'context' else SELECTORS if local == 'selectors' else TYPING if local == 'typing' else LOCAL if local else INK
        document = self.runtime.templates.registry.parse(codec['codec_id'], raw, codec['config'])
        return {unit.key: (unit.speaker, unit.source) for unit in document.units if unit.speaker}

    def __call__(self, project, rows):
        identity = project.metadata.get('_game_assets_import')
        candidates = [row for row in rows if isinstance(row.get('speaker'), str)
                      and row['speaker'].startswith(('ink://characters/', 'ink://scene-roles/', 'ink://script-roles/')) and isinstance(row.get('source_text'), str)]
        if not candidates or not identity:
            return
        try:
            imports = self.runtime.game_asset_projects
            job = imports._load(identity)
            profile = job.get('profile', {})
            locale = job.get('intent', {}).get('source_locale')
            local = 'context' if profile.get('version') == '1.18.0' else 'selectors' if profile.get('version') == '1.17.0' else 'typing' if profile.get('version') == '1.16.0' else profile.get('version') == '1.15.0'
            if (job.get('state') != 'ready' or locale not in ROSTERS or profile.get('version') not in ('1.11.0', '1.15.0', '1.16.0', '1.17.0', '1.18.0')
                    or profile.get('profile_id') != PREFIX + locale.lower() + ('-v19' if local == 'context' else '-v18' if local == 'selectors' else '-v17' if local == 'typing' else '-v16' if local else '-v12')):
                return
            workspace = load_workspace(within(imports._directory(identity), 'workspace'))
            validate_import_binding(job, workspace, project)
            member = 'assets/databases/characters' + ('' if locale == 'en' else '_' + locale) + '.json'
            assets = {asset['document_path']: asset for asset in workspace.manifest['assets']
                      if asset['kind'] == 'dialogue'}
            roster, = [a for a in assets.values() if a['member_name'] == member
                       and a['native_sha256'] == ROSTERS[locale]
                       and a['codec']['codec_id'] == 'vn_until_then_articles:character-labels']
            names = json.loads(body(workspace, roster, 1024**2))
            by_file = {}
            for row in candidates:
                key = row.get('file_key')
                asset = assets.get(key)
                if asset is None or asset['codec'] != (CONTEXT if local == 'context' else SELECTORS if local == 'selectors' else TYPING if local == 'typing' else LOCAL if local else INK):
                    continue
                if key not in by_file:
                    if len(by_file) >= 8:
                        continue
                    by_file[key] = self.labels(body(workspace, asset, 4*1024**2), local)
                if by_file[key].get(row.get('unit_id')) != (row['speaker'], row['source_text']):
                    continue
                if local and row['speaker'].startswith(('ink://scene-roles/', 'ink://script-roles/')):
                    scene, alias = row['speaker'].split('/')[-2:]
                    row['speaker_display_label'] = alias + ' · ' + scene
                    continue
                actor = names.get(row['speaker'].removeprefix('ink://characters/'))
                if actor:
                    sep = '·' if locale in ('ja', 'zh-CN') else ' '
                    label = sep.join(part for part in (actor['first_name'], actor['last_name']) if part)
                    if label and label.isprintable() and len(label.encode('utf-8')) <= 512:
                        row['speaker_display_label'] = label
        except (OSError, ValueError, TypeError, KeyError, GameAssetError, FormatError):
            return

