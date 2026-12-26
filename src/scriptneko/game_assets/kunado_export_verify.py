# SPDX-License-Identifier: GPL-3.0-only
"""Reproduce the exact projected bytes using only source and staged edits."""
from hashlib import sha256
import json

from plugins.vn_kirikiri import kunado_revision as revision
from plugins.vn_kirikiri.archive import XP3ArchiveCodec
from plugins.vn_kirikiri.kunado_chinese_text import chinese_names
from plugins.vn_kirikiri.kunado_display_tables import LIMIT
from plugins.vn_kirikiri.kunado_linked_dictionary import envelope, split
from plugins.vn_kirikiri.kunado_named_display import canonical, display_values
from scriptneko.sdk import FormatError, GameAssetError, decode_png_rgba

from .contracts import MAX_MEMBER_BYTES


def _require(condition):
    if not condition:
        raise GameAssetError('export_verify', 'Invalid projected Kunado replacement or source metadata')


def _read(path, limit):
    with path.open('rb') as stream:
        raw = stream.read(limit + 1)
    _require(type(raw) is bytes and 0 < len(raw) <= limit)
    return raw


class Expectations:
    """Never use the exported file, its metadata or payload as the expected result."""

    def __init__(self, spec, index, changed, source):
        english = spec.archive.codec_id.endswith('-display-name-package')
        slot = 'en' if english else ('zhcn' if '-zh-cn-' in spec.archive.codec_id else 'zhtw')
        path = f'lang/lang_{slot}/_nameLang.ks'
        self.metadata = dict(index.state.metadata)
        self.names = None
        self.stock = None
        self.revisions = set()
        self.labels = {}
        for key in changed:
            if index.member(key).name == path:
                self.names = key
                self.name_bytes = _read(changed[key], LIMIT)
                try:
                    self.labels = (display_values if english else chinese_names)(self.name_bytes)
                except FormatError as error:
                    raise GameAssetError('export_verify', 'Invalid native character table') from error
        if 'revision' in spec.archive.config:
            active = index.state.base.state.native
            self.revisions = {key for key in changed if active.member(key).state.segments[0].offset >= revision.SIZE}
            if self.revisions:
                self.native = XP3ArchiveCodec()
                self.stock, self.base = revision._stock(self.native, source)
                self.editors = revision._editors()

    def projects(self, key):
        return self.names is not None and key in self.metadata

    def derived(self, key):
        return self.projects(key) or key in self.revisions or key == self.names

    def replacement(self, member, path):
        return self.digest(member, _read(path, MAX_MEMBER_BYTES))

    def digest(self, member, raw):
        key = member.key
        if key == self.names:
            _require(raw == self.name_bytes)
        try:
            if key in self.metadata:
                native, meta = split(raw)
                _require(meta == self.metadata[key])
                if self.projects(key):
                    links, names = json.loads(meta)
                    _require(set(links.values()) == names.keys() and names.keys() <= self.labels.keys())
                    meta = canonical([links, {alias: self.labels[alias] for alias in sorted(names)}])
                if key in self.revisions:
                    native = self._reverted(member, native)
                raw = envelope(native, meta)
            elif key in self.revisions:
                raw = self._reverted(member, raw)
        except FormatError as error:
            raise GameAssetError('export_verify', 'Unverifiable Kunado native projection') from error
        return sha256(raw).hexdigest(), len(raw)

    def _reverted(self, member, raw):
        """Recover original literal escapes and lossless image bytes on a true revert."""
        old = self.base.member(member.key)
        _require(old.name == member.name)
        original = b''.join(self.native._decoded_blocks(self.stock, old.state))
        if raw == original:
            return raw
        text, image = revision._allow(self.editors, old.name)
        if text:
            codec, config = text
            first, target = (codec.parse(data, config) for data in (original, raw))
            _require([u.key for u in first.units] == [u.key for u in target.units])
            values = {u.key: u.source for u in target.units}
            return codec.render(first, values, config)
        codec, config = image
        first, target = (codec.decode(data, config) for data in (original, raw))
        _require([(f.frame_id, f.width, f.height) for f in first.frames]
                 == [(f.frame_id, f.width, f.height) for f in target.frames])
        if all(decode_png_rgba(a.png) == decode_png_rgba(b.png)
               for a, b in zip(first.frames, target.frames, strict=True)):
            return original
        return raw
