# SPDX-License-Identifier: GPL-3.0-only
"""Issue exact stock-dependent payloads for the two combined Rei recipes."""

from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

from plugins.vn_mgscript.compiled import MGScriptCompiled
from scriptneko.game_patches import delta, delta_shifted_xor
from scriptneko.game_patches.higurashi_later_stock import script_stock as wire
from scriptneko.game_patches.norco_full_stock_delta import balanced
from scriptneko.game_patches.reader import require


ROSTER_PIN = 'e443550a1693ea14b139f4f3bde43e490409fde9669e739084dee60fbb5d1284'
PROFILES = {f'profile_higurashi_rei_exact_remaining:steam-1941110-{locale}-full': locale
            for locale in ('en', 'ja')}
PACKAGES = {'HigurashiEp09_Data/sharedassets0.assets', 'HigurashiEp09_Data/sharedassets0.assets.resS',
            'HigurashiEp09_Data/resources.assets', 'HigurashiEp09_Data/resources.assets.resS'}
DLL = 'HigurashiEp09_Data/Managed/Assembly-CSharp.dll'


def locale_of(profile):
    return PROFILES.get(profile.get('profile_id')) if profile.get('version') == '1.0.0' else None


def roster():
    raw = Path(__file__).with_name('rei-combined-stock-roster.json').read_bytes()
    require(sha256(raw).hexdigest() == ROSTER_PIN, 'source_changed')
    return json.loads(raw)


def prepare(plan, outputs, extras, check):
    trusted = roster()
    sources = plan['files']
    require(not extras and len(sources) == len(trusted) == 1644 and set(outputs) == set(trusted), 'patch_scope')
    require({row['name']: [row['size'], row['sha256']] for row in sources} == trusted
            and all(row['name'] == row['path'] for row in sources), 'source_changed')
    changes = {}
    for row in sources:
        check()
        name, before, original = row['name'], row['size'], row['sha256']
        output = outputs[name]
        after, revised = output['size'], output['sha256']
        if (before, original) == (after, revised):
            continue
        if name in PACKAGES:
            require(delta.BLOCK <= before <= 256 * 2**20 and before <= after <= 256 * 2**20, 'invalid_outputs')
            algorithm, shape = delta.ALGORITHM, 'shifted-blocks'
        else:
            algorithm, shape = wire.select_dialect(before, after)
        changes[name] = wire.Decision(name, before, original, after, revised, algorithm, shape)
    require(bool(changes), 'invalid_outputs')
    return wire.runtime_for(tuple(change.algorithm for change in changes.values())), changes


def text_contract(codec, original, output, config, other=None):
    source, revised = (codec.parse(raw, config) for raw in (original, output))
    require(len(source.units) == len(revised.units), 'output_changed')
    edits = {}
    for old, new in zip(source.units, revised.units, strict=True):
        require(old == replace(new, source=old.source), 'output_changed')
        if old.source != new.source:
            edits[old.key] = new.source
    require(bool(edits) and codec.render(source, edits, config) == output, 'output_changed')
    if other is not None:
        require(codec.parse(original, other).units == codec.parse(output, other).units, 'output_changed')


def verify_text(name, old, target, locale):
    opposite = 'ja' if locale == 'en' else 'en'
    if name.endswith('.mg'):
        config = {'variant': 'mgsc1-native-bilingual-v1', 'contract': '1941110', 'language': locale}
        text_contract(MGScriptCompiled(), old, target, config, config | {'language': opposite})
    elif name.endswith(('/tips.txt', '/fragmentdata.txt')):
        from plugins.vn_mgscript.interface import MGScriptInterface

        table = 'tips' if name.endswith('/tips.txt') else 'fragments'
        config = {'table': table, 'language': locale}
        text_contract(MGScriptInterface(), old, target, config, config | {'language': opposite})
    elif name == DLL:
        from plugins.vn_rei_managed_ui.managed_ui import ManagedUI

        # Shared loading strings are intentionally visible in both locales. The
        # writer limits this rebuild to the selected Tips field and shared slots.
        text_contract(ManagedUI(), old, target, {'language': locale})


def unchanged_blocks(original, target, stock_size, next_size, check, *, stock_prefix=False):
    length = min(stock_size, next_size)
    for offset in range(0, length, delta.BLOCK):
        check()
        width = min(delta.BLOCK, length - offset)
        original_bytes, target_bytes = (delta_shifted_xor.exact(stream, offset, width) for stream in (original, target))
        if original_bytes == target_bytes:
            yield (offset, offset, width)
        else:
            require(not stock_prefix, 'output_changed')


def write(decision, item, original, target, output, locale, check):
    name = item['name']
    kind = item['payload']['algorithm']
    before, after = decision.stock_size, decision.target_size
    require(decision.name == item['path'] == name and kind == decision.algorithm
            and item['original'] == {'size': before, 'sha256': decision.stock_sha256}
            and item['output'] == {'size': after, 'sha256': decision.target_sha256}, 'invalid_outputs')
    text = name.endswith(('.mg', '/tips.txt', '/fragmentdata.txt')) or name == DLL
    if text or kind != delta.ALGORITHM:
        old = wire.authenticated_bytes(original, before, decision.stock_sha256, 'source_changed')
        revised = wire.authenticated_bytes(target, after, decision.target_sha256, 'output_changed')
        if text:
            verify_text(name, old, revised, locale)
        for dialect in wire.SHORT_DIALECTS:
            if dialect.ALGORITHM == kind:
                payload = dialect.encode(old, revised)
                require(output.write(payload) == len(payload), 'invalid_outputs')
                return {'literal_bytes': 0, 'original_sha256': decision.stock_sha256,
                        'output_sha256': decision.target_sha256}
    copies = tuple(unchanged_blocks(original, target, before, after, check, stock_prefix=name.endswith('.resS')))
    if decision.block_shape == 'shifted-blocks' and copies:
        return delta_shifted_xor.encode(original, target, output, before, after, copies, check)
    return balanced(original, target, output, before, after, check)
