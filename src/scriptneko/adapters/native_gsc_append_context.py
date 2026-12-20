# SPDX-License-Identifier: GPL-3.0-only
"""Display the signed TXT that a Gahkthun TXA appends to. Never assign its actor."""
from functools import lru_cache
from hashlib import sha256

from scriptneko.formats.contracts import FormatError
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_assets.workspace import load_workspace
from scriptneko.paths import within
from scriptneko.adapters.native_game_binding import validate_import_binding


PREFIX = 'profile_gahkthun_localization:windows-steam-458380-'
ROUTES = {
    '1.6.0': PREFIX + 'stock-nameplate-speakers',
    '1.7.0': PREFIX + 'cumulative-english-static',
    '1.8.0': PREFIX + 'cumulative-english-static-psd',
    '1.9.0': PREFIX + 'cumulative-english-static-compact',
    '1.10.0': PREFIX + 'all-psd',
}
ARCHIVE = 'e18aa4b7778e3dfecd729d800a851cf6300c5f749773deba6d90f6a79d579ed1'
CODEC = {'codec_id': 'vn_liar_plain:gahkthun-stock-nameplate-speakers',
         'version': '1.0.0', 'config': {'variant': 'gsc-modern-36-gahkthun-font-v2'}}

# GSC instruction positions only. Each append offset is unique in this exact
# archive. Decisions are scoped to a member and never inferred from row order.
LINKS = {
    'txt-00002062': ('member-000017', 'txt-00002010'),
    'txt-000024a2': ('member-000017', 'txt-00002450'),
    'txt-000024f0': ('member-000017', 'txt-00002450'),
    'txt-000032aa': ('member-000017', 'txt-00003258'),
    'txt-000003b4': ('member-000022', 'txt-00000362'),
    'txt-0000044e': ('member-000022', 'txt-000003fc'),
    'txt-00004384': ('member-000023', 'txt-00004318'),
    'txt-00002b96': ('member-000024', 'txt-00002b44'),
    'txt-00002f8a': ('member-000024', 'txt-00002f38'),
    'txt-000031ec': ('member-000024', 'txt-0000319a'),
    'txt-0000041a': ('member-000026', 'txt-000003c8'),
    'txt-000005e4': ('member-000026', 'txt-00000592'),
    'txt-0000067e': ('member-000026', 'txt-0000062c'),
    'txt-00002300': ('member-000026', 'txt-000022ae'),
    'txt-0000350a': ('member-000026', 'txt-000034b8'),
    'txt-000050dc': ('member-000026', 'txt-0000508a'),
    'txt-0000536a': ('member-000026', 'txt-00005318'),
    'txt-00005e56': ('member-000026', 'txt-00005e04'),
    'txt-000065f6': ('member-000026', 'txt-000065a4'),
    'txt-00007752': ('member-000026', 'txt-00007700'),
    'txt-0000134e': ('member-000027', 'txt-000012fc'),
    'txt-00001518': ('member-000027', 'txt-000014c6'),
    'txt-00003036': ('member-000029', 'txt-00002fe4'),
    'txt-00000fe0': ('member-000032', 'txt-00000f8e'),
    'txt-0000129a': ('member-000032', 'txt-00001248'),
    'txt-000017d0': ('member-000032', 'txt-0000177e'),
    'txt-00001c44': ('member-000032', 'txt-00001bf2'),
    'txt-00001f9e': ('member-000032', 'txt-00001f4c'),
    'txt-000033ca': ('member-000033', 'txt-00003378'),
    'txt-0000493e': ('member-000034', 'txt-000048ec'),
    'txt-000018b4': ('member-000036', 'txt-00001862'),
    'txt-00001a32': ('member-000036', 'txt-000019e0'),
    'txt-000020ee': ('member-000036', 'txt-0000209c'),
    'txt-00000fec': ('member-000037', 'txt-00000f9a'),
    'txt-0000058a': ('member-000039', 'txt-00000538'),
    'txt-00000c7a': ('member-000040', 'txt-00000c28'),
    'txt-000025c0': ('member-000040', 'txt-0000256e'),
    'txt-00000884': ('member-000041', 'txt-00000832'),
    'txt-0000091e': ('member-000041', 'txt-000008cc'),
    'txt-0000146c': ('member-000043', 'txt-0000141a'),
    'txt-0000170e': ('member-000044', 'txt-000016bc'),
    'txt-00000230': ('member-000045', 'txt-000001de'),
    'txt-000002ea': ('member-000045', 'txt-00000278'),
    'txt-00001832': ('member-000045', 'txt-000017e0'),
    'txt-000018cc': ('member-000045', 'txt-0000187a'),
    'txt-00001966': ('member-000045', 'txt-00001914'),
    'txt-00001a00': ('member-000045', 'txt-000019ae'),
    'txt-00001dfc': ('member-000045', 'txt-00001daa'),
    'txt-00001f2e': ('member-000045', 'txt-00001edc'),
    'txt-00001c46': ('member-000046', 'txt-00001bf4'),
    'txt-000028a8': ('member-000053', 'txt-00002856'),
    'txt-00000fae': ('member-000055', 'txt-00000f5c'),
    'txt-00000b76': ('member-000057', 'txt-00000b24'),
    'txt-000005a4': ('member-000058', 'txt-00000552'),
    'txt-00000cac': ('member-000058', 'txt-00000c5a'),
    'txt-000009e6': ('member-000059', 'txt-00000994'),
    'txt-00000df0': ('member-000059', 'txt-00000d9e'),
    'txt-0000109e': ('member-000059', 'txt-0000104c'),
    'txt-00004764': ('member-000059', 'txt-00004712'),
    'txt-00000658': ('member-000070', 'txt-00000606'),
    'txt-00003124': ('member-000071', 'txt-000030d2'),
    'txt-00002934': ('member-000072', 'txt-000028e2'),
    'txt-000003c6': ('member-000074', 'txt-00000374'),
    'txt-00000c68': ('member-000074', 'txt-00000c16'),
    'txt-00000d02': ('member-000074', 'txt-00000cb0'),
    'txt-000008aa': ('member-000075', 'txt-00000858'),
    'txt-000009ea': ('member-000075', 'txt-00000998'),
    'txt-00000b8c': ('member-000084', 'txt-00000b3a'),
    'txt-00001526': ('member-000084', 'txt-000014d4'),
    'txt-00000a68': ('member-000087', 'txt-00000a16'),
    'txt-0000304c': ('member-000089', 'txt-00002ffa'),
    'txt-0000373c': ('member-000089', 'txt-000036ea'),
    'txt-000018a0': ('member-000093', 'txt-0000184e'),
    'txt-000009e4': ('member-000097', 'txt-00000992'),
    'txt-00001118': ('member-000097', 'txt-000010c6'),
    'txt-00001c92': ('member-000097', 'txt-00001c40'),
    'txt-000029d4': ('member-000097', 'txt-00002982'),
    'txt-00001cde': ('member-000099', 'txt-00001c8c'),
    'txt-00001222': ('member-000101', 'txt-000011d0'),
    'txt-000015b4': ('member-000101', 'txt-00001562'),
    'txt-00001cd6': ('member-000101', 'txt-00001c84'),
    'txt-00005152': ('member-000103', 'txt-00005100'),
    'txt-00000446': ('member-000107', 'txt-000003f4'),
    'txt-00000540': ('member-000107', 'txt-000004ee'),
    'txt-000004aa': ('member-000108', 'txt-00000458'),
    'txt-00000c22': ('member-000108', 'txt-00000bd0'),
    'txt-00000cbc': ('member-000108', 'txt-00000c6a'),
    'txt-00000208': ('member-000109', 'txt-000001b6'),
    'txt-00000b5e': ('member-000109', 'txt-00000b0c'),
    'txt-00000e56': ('member-000111', 'txt-00000e04'),
    'txt-000006f6': ('member-000114', 'txt-000006a4'),
    'txt-00000cca': ('member-000115', 'txt-00000c78'),
    'txt-00000852': ('member-000118', 'txt-00000800'),
    'txt-00000cc8': ('member-000120', 'txt-00000c76'),
    'txt-00000c5e': ('member-000123', 'txt-00000c0c'),
    'txt-000008e6': ('member-000125', 'txt-00000894'),
    'txt-00000cea': ('member-000125', 'txt-00000c98'),
}


class GscAppendContext:
    def __init__(self, runtime):
        self.runtime = runtime
        self.labels = lru_cache(maxsize=4)(self._labels)

    def _labels(self, raw):
        document = self.runtime.templates.registry.parse(CODEC['codec_id'], raw, CODEC['config'])
        return {unit.key: (unit.source, unit.speaker) for unit in document.units}

    def __call__(self, project, rows):
        identity = project.metadata.get('_game_assets_import')
        candidates = [row for row in rows if not row.get('speaker')
                      and row.get('unit_id') in LINKS and not row.get('speaker_contexts')]
        if not candidates or not identity:
            return
        try:
            imports = self.runtime.game_asset_projects
            job = imports._load(identity)
            profile = job['profile']
            if (job['state'] != 'ready' or job['intent']['source_locale'] != 'en'
                    or profile['version'] not in ROUTES or profile['profile_id'] != ROUTES[profile['version']]
                    or job['input_fingerprints']['scr.xfl']['sha256'] != ARCHIVE):
                return
            workspace = load_workspace(within(imports._directory(identity), 'workspace'))
            validate_import_binding(job, workspace, project)
            assets = {item['document_path']: item for item in workspace.manifest['assets']
                      if item['kind'] == 'dialogue' and item['source_name'] == 'scr.xfl' and item['codec'] == CODEC}
            docs = {}
            for row in candidates:
                key = row['file_key']
                item = assets.get(key)
                member, anchor = LINKS[row['unit_id']]
                if not item or item['member_key'] != member:
                    continue
                if key not in docs:
                    with within(workspace.root, key).open('rb') as stream:
                        raw = stream.read(1024**2 + 1)
                    if len(raw) > 1024**2 or sha256(raw).hexdigest() != item['native_sha256']:
                        continue
                    docs[key] = self.labels(raw)
                units = docs[key]
                text, role = units[row['unit_id']]
                name = units[anchor][1]
                if text == row['source_text'] and not role and name:
                    row['speaker_contexts'] = [
                        {'speaker': f'↳ {anchor} · {name}', 'event_sheet': member,
                         'action': anchor, 'consumer': row['unit_id']}
                    ]
        except (OSError, ValueError, TypeError, KeyError, GameAssetError, FormatError):
            return

