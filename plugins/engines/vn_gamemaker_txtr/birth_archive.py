# SPDX-License-Identifier: GPL-3.0-only
"""Expose existing native textures and a bounded fixed-window dialogue view."""

from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import tempfile

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError

from .birth_code import qualified, strg
from .birth_format import BirthVngen, CONFIG as FORMAT_CONFIG, projection
from .prefix_archive import (
    CHUNK, MAX_TEXTURES, VARIANT, FixedPrefixArchive, _closed_output, _empty_output,
    _separate, _size, _write, configuration,
)
from .prefix_wire import mapping, require

ID = 'vn_gamemaker_txtr:form-birth-vngen'
CONFIG = {'variant': 'form-gamemaker17-birth-texture-and-vngen-fixed-v1'}
TEXT = 'vngen-dialogue'
MEMBER_NAME = 'dialogue/vngen.strg'
CHUNKS = ('STRG', 'CODE', 'FUNC')


@dataclass(frozen=True)
class SourceState:
    native: ArchiveIndex
    digest: str
    strg_position: int


class BirthArchive:
    api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True
    extra_scene = None
    native_variant = CONFIG["variant"]
    batch_read_api_version = 1

    def __init__(self, checkpoint=lambda: None):
        self.check = checkpoint
        self.text = BirthVngen()
        self.base = FixedPrefixArchive(checkpoint)

    def validate_config(self, config):
        configuration(config, self.native_variant)

    def qualify_text(self, strings, string_base, code, code_base, functions):
        return qualified(strings, string_base, code, code_base, functions, self.check, extra_scene=self.extra_scene)

    def inspect_private(self, private, size, digest):
        native = self.base._parse(private, size, digest)
        chunks = {name: [c[2:] for c in native.state.chunks if c[0] == name] for name in CHUNKS}
        require(all(len(c) == 1 for c in chunks.values()), 'layout', 'Birth ME Code native text chunks are ambiguous')
        s, c, f = (chunks[k][0] for k in CHUNKS)
        require(0 < s[1] - s[0] <= 2 * 1024**2 and 0 < c[1] - c[0] <= 6 * 1024**2
                and 0 < f[1] - f[0] <= 1024**2, 'limit', 'Birth ME Code text chunks exceed native bounds')
        strings = self.base._read(private, s[0], s[1] - s[0], size)
        code = self.base._read(private, c[0], c[1] - c[0], size)
        functions = self.base._read(private, f[0], f[1] - f[0], size)
        selected = self.qualify_text(strings, s[0], code, c[0], functions)
        projected = projection(s[0], selected, strings)
        state = SourceState(native, sha256(projected).hexdigest(), s[0])
        members = native.members + (ArchiveMember(TEXT, MEMBER_NAME, len(projected)),)
        return ArchiveIndex(self.codec_id, members, state), projected

    def inspect(self, source, config):
        self.validate_config(config)
        with self.base._snapshot(source) as snapshot:
            return self.inspect_private(*snapshot)[0]

    def baseline(self, index):
        require(type(index) is ArchiveIndex and index.codec_id == self.codec_id
                and type(index.state) is SourceState, 'index', 'Birth ME Code requires a native source snapshot')
        state = index.state
        native = self.base._facts(state.native)
        return state, native

    def read_member(self, source, index, key, output, config):
        @contextmanager
        def opened(_):
            yield output
        self.read_members(source, index, (key,), opened, config)

    def check_private(self, index, snapshot, state):
        fresh, projected = self.inspect_private(*snapshot)
        require(fresh == index and fresh.state == state, 'source_changed', 'Birth ME Code native text or texture snapshot changed')
        return projected

    def read_members(self, source, index, keys, open_output, config):
        self.validate_config(config)
        state, facts = self.baseline(index)
        textures = {row[0]: row[3] for row in facts[1]}
        require(type(keys) is tuple and len(keys) <= MAX_TEXTURES + 1
                and all(type(key) is str for key in keys) and len(set(keys)) == len(keys)
                and set(keys) <= textures.keys() | {TEXT}, 'key', 'Birth ME Code requires known unique asset keys')
        with self.base._snapshot(source, (facts[2], facts[3])) as snapshot:
            projected = self.check_private(index, snapshot, state)
            private, size, _ = snapshot
            for key in keys:
                if key == TEXT:
                    raw = projected
                else:
                    location, length, _, _, _, digest = textures[key]
                    raw = self.base._read(private, location, length, size)
                    require(sha256(raw).hexdigest() == digest, 'source_changed', 'Birth ME Code native texture changed')
                with open_output(key) as output:
                    _empty_output(source, output)
                    for offset in range(0, len(raw), CHUNK):
                        self.check()
                        _write(output, raw[offset:offset + CHUNK])
                    _closed_output(output, len(raw))
        self.validate_config(config)
        require(self.baseline(index) == (state, facts), 'index', 'Birth ME Code source snapshot changed')

    def native_text(self, original, replacement):
        try:
            baseline = self.text.parse(original, FORMAT_CONFIG)
            target = self.text.parse(replacement, FORMAT_CONFIG)
            start = baseline.state[0]
            require(original[:start] == replacement[:start] and baseline.state == target.state,
                    'layout', 'Birth ME Code replacement cannot change its native text metadata')
            changed = {old.key: new.source for old, new in zip(baseline.units, target.units, strict=True)
                       if old.source != new.source}
            require(self.text.render(baseline, changed, FORMAT_CONFIG) == replacement,
                    'layout', 'Birth ME Code replacement changed bytes outside qualified text slots')
            return replacement[start:]
        except FormatError as error:
            raise GameAssetError('layout', 'Birth ME Code replacement text is outside the qualified native windows') from error

    def rebuild(self, source, index, replacements, output, config):
        self.validate_config(config)
        _empty_output(source, output)
        state, facts = self.baseline(index)
        changes = dict(mapping(replacements, MAX_TEXTURES + 1))
        text = changes.pop(TEXT, None)
        base_config = {'variant': VARIANT}
        with self.base._snapshot(source, (facts[2], facts[3])) as snapshot:
            original = self.check_private(index, snapshot, state)
            if text is None:
                self.base.rebuild(snapshot[0], state.native, changes, output, base_config)
                self.validate_config(config)
                require(self.baseline(index) == (state, facts), 'index', 'Birth ME Code source snapshot changed')
                return
            _separate(source, text)
            _separate(output, text)
            require(_size(text) == len(original), 'layout', 'Birth ME Code replacement text changed its native extent')
            replacement = self.base._target(text, len(original))
            target = self.native_text(original, replacement)
            with tempfile.TemporaryFile(mode='w+b') as staged:
                self.base.rebuild(snapshot[0], state.native, changes, staged, base_config)
                staged.seek(state.strg_position)
                _write(staged, target)
                fresh = self.inspect_private(staged, facts[2], self.base._scan(staged, facts[2]))[1]
                require(fresh == replacement, 'verify', 'Birth ME Code fresh native dialogue differs')
                self.validate_config(config)
                require(self.baseline(index) == (state, facts), 'index', 'Birth ME Code source snapshot changed')
                self.base._scan(staged, facts[2], copy=output)
                _closed_output(output, facts[2])



class BirthSafekeepingArchive(BirthArchive):
    codec_id = 'vn_gamemaker_txtr:form-birth-vngen-safekeeping'
    native_variant = 'form-gamemaker17-birth-vngen-safekeeping-v1'
    extra_scene = 'gml_Object_obj_vn_safekeeping_Step_0'



class BirthDirectUiArchive(BirthSafekeepingArchive):
    """Exact CODE and FUNC pins attest the fixed built-in draw operand slots."""

    codec_id = 'vn_gamemaker_txtr:form-birth-vngen-direct-ui'
    native_variant = 'form-gamemaker17-birth-vngen-direct-ui-v1'
    _code_sha = 'a5d0ac2ef91daf063820ac1d1d130188702af518604fab76a702f0e264c7b7a0'
    _functions_sha = '7067a080e0e36b1f2c62e4336c06dde2f1a36095f02b9000b4fdafe08a4b1f42'
    _draw_strings = (640, 1233, 1234, 1235, 2838, 2839, 2840, 2841, 2842, 2843, 2844, 2924)

    def qualify_text(self, strings, string_base, code, code_base, functions):
        require(sha256(code).hexdigest() == self._code_sha and
                sha256(functions).hexdigest() == self._functions_sha,
                'variant', 'Birth ME Code UI requires the original compiled call sites')
        ordinary = super().qualify_text(strings, string_base, code, code_base, functions)
        by_id = {row[0]: row for row in ordinary}
        table = strg(strings, string_base)
        require(self._draw_strings[-1] < len(table) and not by_id.keys() & set(self._draw_strings),
                'layout', 'Birth ME Code UI string slots differ')
        direct = [(index, table[index][1] - table[index][0] - 5, None) for index in self._draw_strings]
        return tuple(sorted((*ordinary, *direct)))


class BirthExtraDisplayArchive(BirthDirectUiArchive):
    """Known typed settings labels and a measured/drawn flowchart message."""

    codec_id = 'vn_gamemaker_txtr:form-birth-vngen-extra-display'
    native_variant = 'form-gamemaker17-birth-vngen-extra-display-v1'
    _draw_strings = tuple(sorted(BirthDirectUiArchive._draw_strings + (1184, 1236, 1237, 1238, 1239, 1240, 1241, 1242)))
