# SPDX-License-Identifier: GPL-3.0-only
"""Transport exact Kyoto SYSTEM_COMMON and SYSTEM_EN mask edits against local stock."""

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO

from plugins.vn_dwpack.archive import VARIANT, DwPackArchive, directory, member_data
from scriptneko.game_patches.errors import PatchError
from scriptneko.game_patches.shifted_stock_delta import encode
from scriptneko.sdk import GameAssetError

from .edo_system_mask_stock import mask_only


@dataclass(frozen=True)
class Scope:
    stem: str
    entries: int
    stock: dict
    slots: dict

    @property
    def pac(self):
        return f'data/{self.stem}00000.pac'

    @property
    def cpk(self):
        return f'data/{self.stem}.cpk'

    @property
    def profile(self):
        return f'profile_hakuoki_kyoto_ffu:windows-589530-en-{self.stem.lower()}', '1.0.0'


COMMON = Scope('SYSTEM_COMMON', 175, {
    'data/SYSTEM_COMMON00000.pac': {'size': 3_224_804, 'sha256': 'b9e0e22660be9f001a56b7229ef1602d0bbee29848d8b7b5dcd479e15d09adf7'},
    'data/SYSTEM_COMMON.cpk': {'size': 108_687, 'sha256': '6fa73d45a196ee99f80687fb00e7c953440c0028b0c53985a0c1bf4735f74e5d'},
}, {171: 'window/font/advfont.ffu'})
ENGLISH = Scope('SYSTEM_EN', 306, {
    'data/SYSTEM_EN00000.pac': {'size': 15_361_956, 'sha256': '8d7fc6264372a73b20ce2ed1f6f1dcfb8845b22b13508cc32389376dea66490c'},
    'data/SYSTEM_EN.cpk': {'size': 116_499, 'sha256': '15601619f9a2f19a0c3fc16bca56b32046c45affe091a7dd6ecd38afb27e4f7c'},
}, {299: 'window/font/advfont.ffu', 300: 'window/font/advfont2.ffu', 301: 'window/font/adv_sysfont.ffu',
    302: 'window/font/msgfont.ffu', 303: 'window/font/sysfont.ffu'})
SCOPES = {scope.profile: scope for scope in (COMMON, ENGLISH)}
ARCHIVE = {'variant': VARIANT}
LIMIT = 48 * 1024**2


def selected(profile, plan, outputs, extras):
    scope = SCOPES.get((profile.get('profile_id'), profile.get('version')))
    if scope is None:
        return None
    inputs = plan['files']
    by_name = {row['name']: row for row in outputs}
    if extras or len(inputs) != 2 or {row['name'] for row in inputs} != set(scope.stock) or set(by_name) != set(scope.stock):
        raise PatchError('invalid_outputs')
    for row in inputs:
        pin = scope.stock[row['name']]
        if row['name'] != row['path'] or any(row[key] != value for key, value in pin.items()):
            raise PatchError('source_changed')
    if any(by_name[scope.cpk][key] != value for key, value in scope.stock[scope.cpk].items()):
        raise PatchError('invalid_outputs')
    return scope


def spans(scope, original, target, expected, checkpoint):
    from plugins.vn_hakuoki_ffu.font_mask_atlas import layout

    baseline = scope.stock[scope.pac]['size']
    if not baseline < expected['size'] <= LIMIT or target.seek(0, 2) != expected['size']:
        raise PatchError('invalid_outputs')
    codec = DwPackArchive()
    before, _, _ = directory(original)
    after, _, _ = directory(target)
    if len(before) != scope.entries or len(after) != scope.entries:
        raise PatchError('invalid_outputs')
    replacements, copies = {}, []
    cursor = 0
    for index, (old, new) in enumerate(zip(before, after, strict=True)):
        checkpoint()
        if (old.name, old.expanded, old.compressed) != (new.name, new.expanded, new.compressed):
            raise PatchError('invalid_outputs')
        if old == new:
            continue
        if scope.slots.get(index) != old.name or new.offset < baseline:
            raise PatchError('invalid_outputs')
        first, second = member_data(original, old), member_data(target, new)
        if first == second or not mask_only(first, second, layout):
            raise PatchError('invalid_outputs')
        replacements[f'member-{index:05d}'] = BytesIO(second)
        copies.append((cursor, cursor, old.record - cursor))
        cursor = old.record + 16
    if not replacements:
        raise PatchError('invalid_outputs')
    copies.append((cursor, cursor, baseline - cursor))
    with BytesIO() as canonical:
        codec.rebuild(original, codec.inspect(original, ARCHIVE), replacements, canonical, ARCHIVE)
        target.seek(0)
        rebuilt = target.read(expected['size'] + 1)
        if len(rebuilt) != expected['size'] or sha256(rebuilt).hexdigest() != expected['sha256'] or canonical.getbuffer() != rebuilt:
            raise PatchError('output_changed')
    return copies


def write(scope, item, original, target, output, checkpoint):
    pin = scope.stock[scope.pac]
    if (item['name'], item['path'], item['original']) != (scope.pac, scope.pac, pin):
        raise PatchError('invalid_outputs')
    expected = item['output']
    try:
        copies = spans(scope, original, target, expected, checkpoint)
    except GameAssetError as error:
        raise PatchError('invalid_outputs') from error
    result = encode(original, target, output, pin['size'], expected['size'], copies, checkpoint)
    if result['literal_bytes'] or result['original_sha256'] != pin['sha256'] or result['output_sha256'] != expected['sha256']:
        raise PatchError('output_changed')
    return result
