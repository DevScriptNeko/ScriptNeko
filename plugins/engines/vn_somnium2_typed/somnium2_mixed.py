# SPDX-License-Identifier: GPL-3.0-only
"""Separate Somnium2 mixed native map contract; existing v1 routes unchanged."""
from collections.abc import Mapping
from scriptneko.sdk import FormatError, GameAssetError
from .somnium2_literal_map import Somnium2LiteralMap, FORMAT as MSGPACK, CONFIG as LITERAL_CONFIG
from .linked_text import LinkedText, BASE
from .somnium2 import Somnium2LinkedPackage, VARIANT as OLD
from .zero_map import ZeroStringMap, ID as ZERO, VARIANT as ZVARIANT

CONFIG={'variant':'somnium2-mixed-native-actor-text-v1'}
VARIANT='somnium2-psynca-v35-mixed-local-text-v2'

class NativeMap:
 def __init__(self):self.messagepack=Somnium2LiteralMap();self.zero=ZeroStringMap()
 def parse(self,raw,config):
  if dict(config)!=BASE:raise FormatError('config','Select the exact mixed native text configuration')
  if len(raw)>=4 and int.from_bytes(raw[:4],'little')==len(raw):return self.zero.parse(raw,{'variant':ZVARIANT})
  return self.messagepack.parse(raw,LITERAL_CONFIG)
 def render(self,document,replacements,config):
  if dict(config)!=BASE:raise FormatError('config','Select the exact mixed native text configuration')
  if document.format_id==ZERO:return self.zero.render(document,replacements,{'variant':ZVARIANT})
  if document.format_id==MSGPACK:return self.messagepack.render(document,replacements,LITERAL_CONFIG)
  raise FormatError('variant','Unknown native text map document')

class Somnium2MixedText(LinkedText):
 format_id='vn_somnium2_typed:typed-speaker-text'
 def __init__(self):self.base=NativeMap()
 @staticmethod
 def validate_config(config):
  if not isinstance(config,Mapping) or dict(config)!=CONFIG:raise FormatError('config','Select the exact mixed Somnium2 actor-linked text projection')

class Somnium2MixedPackage(Somnium2LinkedPackage):
 codec_id='vn_somnium2_typed:somnium2-mixed-native-actors'
 text_config=CONFIG
 def __init__(self,check=lambda:None):
  super().__init__(check);self.format=Somnium2MixedText()
 @staticmethod
 def validate_config(config):
  if not isinstance(config,Mapping) or set(config)!={'variant','language'} or config['variant']!=VARIANT:raise GameAssetError('config','Select the mixed Somnium2 native map package')
  Somnium2LinkedPackage.validate_config(dict(config,variant=OLD))
