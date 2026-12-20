# SPDX-License-Identifier: GPL-3.0-only
"""Source-backed stock Ch.4 quotations, never executable source text."""

from dataclasses import replace
from scriptneko.sdk import FormatError
from .adapter import StockCommentSpeakers, canonical_script, native_config

WITNESSES = {('526490', 'hima_001.mg'): ('92a3dfc79591a0300c507a4aee03ac6d2be8e837b1f4272fe7766901b2595d80',
                             {'line-000582': '赤坂',
                              'line-000583': '赤坂',
                              'line-000584': '赤坂',
                              'line-000585': '本田屋',
                              'line-000586': '本田屋',
                              'line-000587': '本田屋',
                              'line-000588': '本田屋',
                              'line-000608': '赤坂',
                              'line-000609': '赤坂',
                              'line-000610': '赤坂',
                              'line-000623': '大石'}),
 ('526490', 'hima_002.mg'): ('a015fe28c04509dc1186999168db563bc9ae31d344bff95044088075f3e5b5e0',
                             {'line-000318': '梨花', 'line-000319': '梨花', 'line-000320': '梨花'}),
 ('526490', 'hima_002_03.mg'): ('c67260d7f97caacf6757f8fd5af88e283a16ebc2fc63c6d1552377b0b48d628c',
                                {'line-000016': '赤坂',
                                 'line-000017': '赤坂',
                                 'line-000018': '嘉納',
                                 'line-000019': '嘉納',
                                 'line-000020': '嘉納',
                                 'line-000021': '嘉納',
                                 'line-000022': '嘉納',
                                 'line-000793': '赤坂',
                                 'line-000794': '赤坂',
                                 'line-000821': '赤坂'}),
 ('526490', 'hima_003.mg'): ('7331fc720cb0f82f8f0e9c692da752ac3a70d11f454afd47fe05e1d62d2fee35',
                             {'line-000008': '大石', 'line-000009': '大石', 'line-000010': '大石'}),
 ('526490', 'hima_003_03.mg'): ('6d0e5d8f33140c58417b07965b8c3e14dc991a2d83d1f6c0750b74941c76c0a8',
                                {'line-000204': '大石', 'line-000205': '大石', 'line-000206': '大石'}),
 ('526490', 'hima_003_04.mg'): ('793b23525b4bd9892fd6c84a4d0f6e9ed2c03fef8848a5dc9784f59d515a495d',
                                {'line-000014': '入江', 'line-000015': '入江'}),
 ('526490', 'hima_tips_10.mg'): ('beeda13bcb0478c47f2884fd29b80a42807a6ed4f587b751d3c4a9fac70e6d2f',
                                 {'line-000077': '魅音',
                                  'line-000078': '魅音',
                                  'line-000079': '魅音',
                                  'line-000080': '魅音'})}

STORY_STOCK = {'hima_001.mg': (205321, 'a47ef9b9d8fe1a6c0c857db7a695d761b3360574f0d476df06b8419b60826cfc'),
 'hima_002.mg': (80625, '7688c07ba1f727dea953c9d15ab63c956706064dde8e0b147d40f26b1a4dafc9'),
 'hima_002_03.mg': (174483, 'ed2a3ba91bda741ed0c340a7b499d54b1aac34baf636abfca446f30df46c5b7e'),
 'hima_003.mg': (92464, 'ab4568f4b0de379ae015784daa1ac84e75b7939e794fcbbb762b480bb31f9b75'),
 'hima_003_03.mg': (123369, '752546e29ba8214e0665565982ba821a12efc9da3d012019ff9c71fe6ebbeb0d'),
 'hima_003_04.mg': (80538, '5e295f4982a3b3217a674dba0cc80e2bcb4f939e3632e7a6dcfe70cfb9d57f85'),
 'hima_tips_10.mg': (13872, 'd2b757d508354d31cf03144c61534e056e7f87e0fb665806a24845ab0d0fc33a')}


class DirectIntroductions(StockCommentSpeakers):
    format_id = 'vn_higurashi_stock_comments:direct-introductions'

    def __init__(self):
        super().__init__()
        self.witnesses = WITNESSES

    def validate_config(self, config):
        if (set(config) != {'app', 'script', 'language'} or config['language'] not in ('ja', 'en')
                or (config['app'], config['script']) not in self.witnesses):
            raise FormatError('config', 'Select a pinned stock Ch.4 introductory quote')

    def _parse(self, raw, config):
        self.validate_config(config)
        app, member = config['app'], config['script']
        expected, labels = self.witnesses[app, member]
        native = self.base.parse(raw, native_config(app, config['language']))
        if canonical_script(raw, app) != expected or any(unit.speaker for unit in native.units):
            raise FormatError('edition', 'The exact stock Ch.4 quote carrier differs')
        if not labels.keys() <= {unit.key for unit in native.units}:
            raise FormatError('edition', 'A qualified stock Ch.4 speaker label is absent')
        return native, replace(native, format_id=self.format_id, units=tuple(
            replace(unit, speaker=labels[unit.key]) if unit.key in labels else unit for unit in native.units))
