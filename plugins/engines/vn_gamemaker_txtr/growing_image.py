# SPDX-License-Identifier: GPL-3.0-only
"""Separate native RGBA PNG edits without the legacy fixed-prefix size limit."""
from scriptneko.sdk import ImageDocument, decode_png_rgba, RasterImageCodec
from .prefix_image import _Bound, frame_facts, validate_facts, document_facts
from .prefix_wire import MAX_PNG, mapping, png_info, merge_idat, require

ID = 'vn_gamemaker_txtr:growing-rgba-png'
VARIANT = 'gamemaker-native-rgba8-png-growth-v1'


class GrowingPNG:
    api_version, version, can_write, parallel_decode = 1, '1.0.0', True, False
    codec_id = ID

    def __init__(self, check=lambda: None):
        self.check = check

    @staticmethod
    def validate_config(config):
        require(dict(mapping(config, 1)) == {'variant': VARIANT}, 'config', 'Select the native RGBA PNG growth variant')

    def decode(self, raw, config):
        self.validate_config(config)
        width, height, _, _ = png_info(raw, self.check)
        require(width <= 2048 and height <= 2048, 'limit', 'Reviewed growing atlases are bounded to2048 per axis')
        doc = RasterImageCodec(ID, version=self.version).decode(raw, {'format': 'png'})
        facts = validate_facts(tuple(frame_facts(frame) for frame in doc.frames))
        self.check()
        return ImageDocument(ID, raw, doc.frames, state=_Bound(raw, facts))

    def encode(self, document, replacements, config):
        initial = document_facts(document, ID)
        self.validate_config(config)
        targets = dict(mapping(replacements, 4))
        require(set(targets) <= {r[0] for r in initial[2]}, 'unknown_frame', 'Unknown native PNG view')
        require(all(type(v) is bytes and 33 <= len(v) <= MAX_PNG for v in targets.values()), 'image', 'Expected bounded immutable PNG targets')
        require(sum(map(len, targets.values())) <= 128 * 1024**2, 'limit', 'Native PNG targets exceed128MiB')
        self.check()
        require(document_facts(document, ID) == initial, 'snapshot', 'Native PNG snapshot changed')
        codec = RasterImageCodec(ID, version=self.version)
        fresh = codec.decode(initial[1], {'format': 'png'})
        require(tuple(frame_facts(f) for f in fresh.frames) == initial[2], 'snapshot', 'Native PNG views changed')
        rendered = codec.encode(fresh, targets, {'format': 'png'})
        result = initial[1] if rendered == initial[1] else merge_idat(initial[1], rendered, self.check)
        checked = codec.decode(result, {'format': 'png'})
        require(tuple(f.frame_id for f in checked.frames) == tuple(r[0] for r in initial[2]), 'image', 'Native view identities changed')
        for frame, row in zip(checked.frames, initial[2], strict=True):
            require(decode_png_rgba(frame.png) == decode_png_rgba(targets.get(row[0], row[1])), 'image', 'Native PNG pixels differ from the selected target')
        self.check()
        require(document_facts(document, ID) == initial, 'snapshot', 'Native PNG changed during caller callbacks')
        return result
