# SPDX-License-Identifier: GPL-3.0-only
"""Project the PSD layer read by Gahkthun's ordinary bitmap loader to an RGBA PNG."""

from collections.abc import Mapping
from struct import error as StructError

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from .psd_layer_planes import inspect, read_channel, replace_channel


ID = 'vn_liar_plain:gahkthun-psd-first-layer'
CONFIG = {'variant': 'gahkthun-rgb-psd-v1-first-layer'}
FRAME = 'layer-0'
CHANNELS = (0, 1, 2, -1)


def selected_layer(document):
    return {plane.channel: plane for plane in document.planes if plane.layer == 0}


def layer_rgba(raw, planes):
    red = planes[0]
    rgba = bytearray(red.width * red.height * 4)
    for offset, channel in enumerate(CHANNELS):
        rgba[offset::4] = read_channel(raw, planes[channel])
    return bytes(rgba)


class GahkthunPsdFirstLayer:
    api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True
    parallel_decode = True

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise GameAssetError('config', 'Select the exact Gahkthun RGB PSD v1 first-layer variant')

    def decode(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) > 48 * 1024**2:
            raise GameAssetError('variant', 'Expected a bounded native Gahkthun PSD document')
        try:
            snapshot = inspect(raw)
            planes = selected_layer(snapshot)
            pixels = layer_rgba(raw, planes)
        except (StructError, ValueError) as error:
            raise GameAssetError('variant', 'Unsupported Gahkthun PSD layer layout') from error
        red = planes[0]
        preview = encode_rgba_png(red.width, red.height, pixels)
        return ImageDocument(ID, raw, (ImageFrame(FRAME, preview, red.width, red.height),), snapshot)

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements, Mapping):
            raise GameAssetError('snapshot', 'PSD rebuild requires its native snapshot and replacement mapping')
        original = self.decode(document.raw, config)
        if document != original or document.state != original.state:
            raise GameAssetError('snapshot', 'PSD layer snapshot changed')
        changes = dict(replacements)
        if changes.keys() - {FRAME}:
            raise GameAssetError('key', 'Only the first layer is readable through the ordinary PSD bitmap route')
        if not changes:
            return original.raw
        width, height, rgba = decode_png_rgba(changes[FRAME])
        if (width, height) != (original.frames[0].width, original.frames[0].height):
            raise GameAssetError('geometry', 'Replacement must retain the first layer’s native dimensions')
        result = original.raw
        snapshot = original.state
        for offset, channel in enumerate(CHANNELS):
            plane = selected_layer(snapshot)[channel]
            updated = replace_channel(result, snapshot, plane, rgba[offset::4])
            if updated is not result:
                snapshot = inspect(updated)
                result = updated
        if layer_rgba(result, selected_layer(snapshot)) != rgba:
            raise GameAssetError('verify', 'Rebuilt PSD first layer differs from the approved PNG')
        return result
