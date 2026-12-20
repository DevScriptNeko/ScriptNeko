# SPDX-License-Identifier: GPL-3.0-only
"""Project only exact source lines tied to independently checked publisher cast labels."""

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256

from .seabed_titles import SeaBedEnglishTitles, VARIANT as NATIVE_VARIANT, same
from scriptneko.sdk import FormatError


FORMAT = 'vn_kirikiri:seabed-en-exact-publisher-quote-anchors'
VARIANT = 'seabed-english-publisher-quote-anchors-v1'
NATIVE = {'variant': NATIVE_VARIANT}

STOCK_WITNESSES = {'0fb695e33bba01dd4e150a55d9a7fba27e81b043d587f1bca04770a19f29145e': {'roles': {'line-244-span-1': 'Ooita '
                                                                                                   'Fumi'},
                                                                      'structure': '7515706038b86fcc49537872cb0d2f49a0d10b9054760391374fecd0170dbdb1'},
 '2def04d40b48e3bb6ff54c1f9b3c16b8236e9bb51fe6a93e7504c46689de3137': {'roles': {'line-421-span-1': 'Fujisaka '
                                                                                                   'Nanae'},
                                                                      'structure': 'fff3d4adb8ff668a1bbd3b1619941f33bef3b04e515dc6feda4d97dd61a188a6'},
 '71a597ba410509a76736c824445bbfcd0c7d578e0abe17732a6384145de179c4': {'roles': {'line-1213-span-2': 'Koma '
                                                                                                    'Mayuko'},
                                                                      'structure': '942b441e964b848b6ececc69bd1a223be7dbc4576a94ab14eef789a53e988f42'},
 '72c6f321cf1e7929787f2b7c9c2c32f97fe6725578f7587f6b3af44d49d35493': {'roles': {'line-2202-span-1': 'Lily'},
                                                                      'structure': 'bad803313175704e55c58d757f5c762991fef9162cf04373132890d452702a65'},
 'acb57c05af9f341b92afa60d20b47d0b254a013694d171aceee76b94476556f6': {'roles': {'line-791-span-1': 'Inukai '
                                                                                                   'Takehiko'},
                                                                      'structure': '5e0853bca27992a29fb2637e318398850d8e92041b7944bb0f6cda1368e4ec64'},
 'aea4c2c9205d0dc1147fe7f6a2683ac217d1177211cd38624418cd89a0d1150c': {'roles': {'line-1934-span-1': 'Narasaki '
                                                                                                    'Hibiki',
                                                                                'line-2207-span-1': 'Mizuno '
                                                                                                    'Sachiko'},
                                                                      'structure': '6d4982436b29d9915273677424e97f5d10b160ec3e32d594c20e856c0fe4d455'},
 'ecc6f1a2924c846f5310824ed6cd962e5bb74f2750f785d9dbbe2563d94442b7': {'roles': {'line-381-span-4': 'Satou '
                                                                                                   'Kozue'},
                                                                      'structure': '47829a5832864d1e7f54e442d8931bf54d9b65048eb88d2ebc9077ec5dbdb20d'},
 'f8b8322338f421f90c5a8da6acaa31bea8d32f4a249c4f5725ae757aafd892a9': {'roles': {'line-850-span-1': 'Ichikawa '
                                                                                                   'Sanae'},
                                                                      'structure': '57b1925d79cceb0bce05804a79d5bc4bf407a41dd4993ac567bf621959c9b27a'}}


def canonical_fingerprint(base, document):
    """Keep syntax and noneditable bytes while normalizing native editable text."""
    placeholder = {unit.key: 'ScriptNeko witness' for unit in document.units}
    return sha256(base.render(document, placeholder, NATIVE)).hexdigest()


class PublisherCastProjection:
    api_version, version, format_id = 1, '1.0.0', FORMAT

    def __init__(self):
        self.base = SeaBedEnglishTitles()
        self.witnesses = STOCK_WITNESSES

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config)!={'variant','witness'}
                or config['variant']!=VARIANT or type(config['witness']) is not str
                or config['witness'] not in self.witnesses):
            raise FormatError('config', 'Select a reviewed English SeaBed quote carrier.')

    def parse(self, raw, config):
        self.validate_config(config)
        key = config['witness']
        witness = self.witnesses[key]
        native = self.base.parse(raw, NATIVE)
        if sha256(raw).hexdigest()!=key and canonical_fingerprint(self.base,native)!=witness['structure']:
            raise FormatError('identity', 'This SeaBed quote carrier differs outside its editable text.')
        actors = witness['roles']
        selected = {unit.key:unit for unit in native.units if unit.key in actors}
        if selected.keys()!=actors.keys() or any(unit.speaker for unit in selected.values()):
            raise FormatError('identity', 'The reviewed SeaBed quote identities differ.')
        units = tuple(replace(unit,speaker=actors[unit.key]) if unit.key in actors else unit for unit in native.units)
        return replace(native,format_id=self.format_id,units=units)

    def render(self, document, translations, config):
        original = self.parse(document.raw, config)
        if not same(document, original):
            raise FormatError('snapshot', 'The SeaBed quote source changed.')
        return self.base.render(self.base.parse(document.raw,NATIVE),translations,NATIVE)
