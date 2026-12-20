# SPDX-License-Identifier: GPL-3.0-only
"""Named speaker metadata for the exact OneShot English portrait projection."""

from dataclasses import replace
from hashlib import sha256
import re

from . import complete_text as text

ID = 'vn_oneshot_po:english-named-speakers'

# Stems are backed by source dialogue, a physical face resource and native
# event evidence. Unknown portraits retain their original IDs. The engine
# treats en* and niko* separately, even when the portraits resemble each other.
NAMES = {
    'alula': 'Alula', 'calamus': 'Calamus', 'cedric': 'Cedric',
    'george': 'George', 'kip': 'Kip', 'niko': 'Niko', 'plight': 'Lamplighter',
    'proto': 'Prototype', 'rowbot': 'Rowbot #310', 'rue': 'Rue',
}

CONTINUATIONS = {
    '4572b872:0': ('8354aace85dfc8a98a7dcaf33e23d6854606ab990f047f8eb0ec9dc5d5f05912', 'niko'),
    '60f0cf2f:0': ('1bb7a6597ac5e753f2278e3df996c9d460589918e66b17ac5c13b6bd016b976c', 'niko6'),
    '7e531d4b:0': ('e3a70c4a5fd784233890dc7a5e9bd686b665063835354aa788dc6befd501f04c', 'niko_what'),
    '7f1865e8:0': ('7d728e017b65127b3e87717a7fb645094ea862c9a541687e60d9aedf701166f4', 'niko'),
    '948cda1d:0': ('047261ffdc0bce2f103c3425c1050f9097f10f3b667e4af7e64a228c6aff9a23', 'niko_what'),
    'c626340a:0': ('b04d21c40869d1f1bf88f67e4a75ebed74daeb76972736ce2d36e78d3cd6d694', 'niko_eyeclosed'),
    'e28b2802:0': ('909579929107ec2a260cace2b34fc99dd2dae65116bf0cfa554e25aa8e39a63e', 'niko'),
    'e36f6333:0': ('f1f23df5e1974f4d67de503f2f54360b6857ad814cbb6f61dde7d92cd6e65eec', 'niko_eyeclosed'),
    'ebad0edd:0': ('ee098868725673cf1cc2e4c22edc54653422ed15183d8f3797c9dce8133f49a7', 'niko_what2'),
}


def physical_portrait(unit):
    if unit.speaker:
        return unit.speaker
    fact = CONTINUATIONS.get(unit.key)
    if fact and sha256(unit.source.encode('utf8')).hexdigest() == fact[0]:
        return fact[1]
    return None


def verified_name(portrait):
    if not portrait:
        return None
    stem = portrait.casefold().partition('_')[0]
    stem = re.sub(r'[0-9]+[a-z]?$', '', stem)
    return NAMES.get(stem)


class EnglishNamedSpeakers:
    api_version = 1
    format_id = ID
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.base = text.CompleteEnglishProjection(cancellation)

    def validate_config(self, config):
        self.base.validate_config(config)

    def _with_names(self, document):
        units = []
        for unit in document.units:
            self.base.cancellation.check()
            portrait = physical_portrait(unit)
            units.append(replace(unit, speaker=verified_name(portrait) or portrait))
        return replace(document, format_id=ID, units=tuple(units))

    def parse(self, raw, config):
        return self._with_names(self.base.parse(raw, config))

    def render(self, document, translations, config):
        if type(document) is not text.Document:
            text.fail('snapshot', 'Named speaker projection requires its original document')
        original = self.base.parse(document.raw, config)
        if not text.same(document, self._with_names(original)):
            text.fail('snapshot', 'Native named speaker projection changed')
        return self.base.render(original, translations, config)
