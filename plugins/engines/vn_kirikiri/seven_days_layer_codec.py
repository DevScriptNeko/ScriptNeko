# SPDX-License-Identifier: GPL-3.0-only
"""Staged Seven Days image codec for editable local PSD/PSB layers."""
from collections.abc import Mapping
from struct import error as StructError

from scriptneko.sdk import GameAssetError, ImageDocument, ImageFrame, decode_png_rgba, encode_rgba_png

from .seven_days_layer_rgba import replace_layer, rgba, scan


ID = 'vn_kirikiri:seven-days-psd-layer-rgba'
CONFIG = {'variant':'seven-days-psd-psb-layer-local-rgba-v1'}


class SevenDaysLayers:
    api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True

    def validate_config(self, config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise GameAssetError('config','Select the Seven Days local PSD/PSB layer variant')

    def decode(self, raw, config):
        self.validate_config(config)
        try:
            if type(raw) is not bytes:
                raise ValueError('Expected immutable image bytes')
            layers,layout = scan(raw)
            if not 0 < sum(layer.width*layer.height for layer in layers) <= 16_000_000:
                raise ValueError('Unsupported aggregate layer geometry')
            frames = tuple(ImageFrame(f'layer-{layer.index}',encode_rgba_png(layer.width,layer.height,rgba(raw,layer,layout[0])),
                                      layer.width,layer.height) for layer in layers)
        except (AssertionError,StructError,ValueError) as error:
            raise GameAssetError('layout','Invalid or unsupported Seven Days layered image') from error
        return ImageDocument(self.codec_id,raw,frames)

    def encode(self, document, replacements, config):
        if type(document) is not ImageDocument or not isinstance(replacements,Mapping):
            raise GameAssetError('image','Expected an inspected layered image and replacement mapping')
        current = self.decode(document.raw,config)
        if current!=document or document.state is not None or any(frame.state is not None for frame in document.frames):
            raise GameAssetError('snapshot','Layer frames differ from the input projection')
        frames = {frame.frame_id:frame for frame in current.frames}
        edits = dict(replacements)
        if len(edits)!=len(replacements) or edits.keys()-frames.keys():
            raise GameAssetError('mapping','An unknown layer frame was selected')
        raw = current.raw
        try:
            for frame_id,png in edits.items():
                width,height,pixels = decode_png_rgba(png)
                frame = frames[frame_id]
                if (width,height)!=(frame.width,frame.height):
                    raise GameAssetError('image','Replacement layer dimensions must stay unchanged')
                raw = replace_layer(raw,int(frame_id.removeprefix('layer-')),pixels)
        except (AssertionError,StructError,ValueError) as error:
            raise GameAssetError('layout','Unsupported layered image replacement') from error
        return raw
