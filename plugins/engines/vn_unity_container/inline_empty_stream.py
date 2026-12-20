# SPDX-License-Identifier: GPL-3.0-only
"""Inline raw textures with exact empty StreamingInfo."""
from scriptneko.sdk import ImageDocument,GameAssetError
from .texture import RawTextureCodec,describe,VARIANT
from .alpha_mask import AlphaMask
from .snapshot import same
from .freeze import mapping as capture_mapping,configuration as capture_configuration

ID='vn_unity_container:texture2d-inline-empty-stream'

class InlineEmptyStream:
    api_version=1
    codec_id=ID
    version='1.0.0'
    can_write=True
    parallel_decode=True

    def decode(self,raw,config):
        if type(raw) is not bytes or len(raw)<17 or raw[-16:]!=bytes(16):
            raise GameAssetError('variant','Expected exact empty inline StreamingInfo')
        try:config=capture_configuration(config)
        except ValueError as e:raise GameAssetError('config','Invalid configuration') from e
        if config.get('unity_version')!='2020.3.31f1':
            raise GameAssetError('variant','Expected qualified Unity build')
        layout=describe(raw[:min(len(raw),65536+8192)],config['unity_version'],len(raw))
        if layout.stream_path or layout.pixel_offset+layout.byte_count != len(raw)-16:
            raise GameAssetError('variant','Unsupported inline texture descriptor')
        codec=AlphaMask() if layout.native_format==1 else RawTextureCodec()
        inner=codec.decode(raw[:-16],config)
        return ImageDocument(ID,raw,inner.frames,inner)

    def encode(self,document,replacements,config):
        try:
            frozen=capture_mapping(replacements,512);config=capture_configuration(config)
        except ValueError as e:raise GameAssetError('mapping','Invalid replacements') from e
        if type(document) is not ImageDocument:raise GameAssetError('snapshot','Expected inline snapshot')
        baseline=self.decode(document.raw,config)
        if not same(document,baseline):raise GameAssetError('snapshot','Inline texture snapshot changed')
        codec=AlphaMask() if baseline.state.codec_id==AlphaMask.codec_id else RawTextureCodec()
        result=codec.encode(baseline.state,frozen,config)
        if not same(document,self.decode(document.raw,config)):
            raise GameAssetError('snapshot','Inline snapshot changed during replacement capture')
        return result+bytes(16)
