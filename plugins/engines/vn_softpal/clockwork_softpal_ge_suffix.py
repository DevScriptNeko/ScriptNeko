# SPDX-License-Identifier: GPL-3.0-only
"""A bounded GE mode-3 pixel plane with an exact preserved native suffix."""
from collections.abc import Mapping
from hashlib import sha256
from struct import unpack_from
from scriptneko.sdk import GameAssetError, ImageDocument
from .graphics import GE, LIMIT, SoftpalGraphics, VARIANT as PLAIN

CODEC='vn_softpal:ge-mode3-preserved-suffix'
VARIANT='softpal-ge-mode3-exact-suffix-v1'
CONFIG_KEYS={'variant','suffix_size','suffix_sha256'}


class GePreservedSuffix:
    api_version=1
    codec_id=CODEC
    version='1.0.0'
    can_write=True

    @staticmethod
    def validate_config(cfg):
        if (not isinstance(cfg,Mapping) or set(cfg)!=CONFIG_KEYS or cfg['variant']!=VARIANT
                or type(cfg['suffix_size']) is not int or not 1<=cfg['suffix_size']<=65536
                or type(cfg['suffix_sha256']) is not str or len(cfg['suffix_sha256'])!=64
                or any(c not in '0123456789abcdef' for c in cfg['suffix_sha256'])):
            raise GameAssetError('config','GE trailer requires an exact native suffix length and digest')

    @staticmethod
    def split(raw, config):
        if (type(raw) is not bytes or not 41 <= len(raw) <= LIMIT or not raw.startswith(GE)
                or unpack_from('<H',raw,28)[0]!=3):
            raise GameAssetError('layout','Expected the explicitly qualified native GE mode-3 plane')
        end=40+unpack_from('<I',raw,36)[0]
        suffix=raw[end:]
        if len(suffix)!=config['suffix_size'] or sha256(suffix).hexdigest()!=config['suffix_sha256']:
            raise GameAssetError('layout','GE suffix differs from its exact native pin')
        return raw[:end],suffix

    def decode(self, raw, config):
        self.validate_config(config)
        body,_=self.split(raw,config)
        current=SoftpalGraphics().decode(body,{'variant':PLAIN})
        return ImageDocument(CODEC,raw,current.frames)

    def encode(self, doc, replacements, config):
        self.validate_config(config)
        if type(doc) is not ImageDocument or doc.codec_id!=CODEC or not isinstance(replacements,Mapping):
            raise GameAssetError('contract','Expected a native GE source and exact frame mapping')
        body,suffix=self.split(doc.raw,config)
        codec=SoftpalGraphics()
        original=codec.decode(body,{'variant':PLAIN})
        if original.frames!=doc.frames:
            raise GameAssetError('snapshot','Native GE preview differs from the original source')
        if not replacements:
            return doc.raw
        updated=codec.encode(original,replacements,{'variant':PLAIN})+suffix
        new_body,new_suffix=self.split(updated,config)
        if new_body[:32]!=body[:32] or new_suffix!=suffix:
            raise GameAssetError('layout','GE edit changed its descriptor or opaque bytes')
        return updated
