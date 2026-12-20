# SPDX-License-Identifier: GPL-3.0-only
"""Separate editable RGBA layers of the four additional stock PSD sources.

The flattened compatibility preview and layer metadata are preserved verbatim.
No assumption is made about selection of these layers by the game.
"""
from collections.abc import Mapping
from struct import error as StructError
from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png
from .psd_layer_planes import inspect, replace_channel
from .psd_first_layer_codec import CHANNELS, layer_rgba

CONFIG = {'variant': 'gahkthun-rgb-psd-v1-layers'}


def planes(snapshot, index):
    return {p.channel: p for p in snapshot.planes if p.layer == index}


class StockPsdLayers:
    api_version = 1
    codec_id = 'vn_liar_plain:gahkthun-psd-layers'
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise GameAssetError('config', 'Select the stock PSD layer format')

    def decode(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) > 128 * 1024**2:
            raise GameAssetError('variant', 'Expected a bounded PSD source')
        try:
            snapshot = inspect(raw)
            count = len(snapshot.planes) // 4
            if count > 25 or sum(p.width*p.height for p in snapshot.planes) > 80_000_000:
                raise ValueError('PSD exceeds the verified layer budget')
            frames = []
            for index in range(count):
                channels = planes(snapshot, index)
                w, h = channels[0].width, channels[0].height
                png = encode_rgba_png(w, h, layer_rgba(raw, channels))
                frames.append(ImageFrame(f'layer-{index}', png, w, h))
        except (StructError, ValueError) as error:
            raise GameAssetError('variant', 'Unsupported PSD channel layout') from error
        return ImageDocument(self.codec_id, raw, tuple(frames), snapshot)

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            raise GameAssetError('snapshot', 'Expected a PSD snapshot and layer mapping')
        base = self.decode(document.raw, config)
        if document != base or document.state != base.state:
            raise GameAssetError('snapshot', 'PSD snapshot changed')
        edits = dict(replacements)
        if edits.keys() - {f.frame_id for f in base.frames}:
            raise GameAssetError('key', 'Unknown PSD layer')
        result, snapshot = base.raw, base.state
        for index, frame in enumerate(base.frames):
            if frame.frame_id not in edits:
                continue
            w, h, rgba = decode_png_rgba(edits[frame.frame_id])
            if (w, h) != (frame.width, frame.height):
                raise GameAssetError('geometry', 'Preserve the original layer dimensions')
            for offset, channel in enumerate(CHANNELS):
                plane = planes(snapshot, index)[channel]
                result = replace_channel(result, snapshot, plane, rgba[offset::4])
                snapshot = inspect(result)
            if layer_rgba(result, planes(snapshot, index)) != rgba:
                raise GameAssetError('verify', 'Layer verification failed')
        if result[snapshot.layer_end:] != base.raw[base.state.layer_end:]:
            raise GameAssetError('verify', 'PSD trailer changed')
        return result
