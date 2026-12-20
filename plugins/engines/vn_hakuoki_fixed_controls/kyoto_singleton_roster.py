# SPDX-License-Identifier: GPL-3.0-only
"""Project reviewed Kyoto role labels with exactly one authored roster row."""

from dataclasses import replace
from hashlib import sha256

from .edo_display_labels import EdoDisplayLabels
from .edo_numbered_labels import exact_unassigned_operands, offset
from .kyoto_source_labels import CONFIG
from .native_stcm import fail
from .protagonist_labels import KyotoProtagonistLabels


class KyotoSingletonRosterLabels(KyotoProtagonistLabels):
    format_id = 'vn_hakuoki_fixed_controls:kyoto-explicit-singleton-roster-speaker-labels'

    def canonical_source(self, raw, document):
        return EdoDisplayLabels.canonical_source(self, raw, document)

    def render(self, document, translations, config):
        return EdoDisplayLabels.render(self, document, translations, config)

    def parse(self, raw, config):
        document = super().parse(raw, config)
        digest = sha256(raw).hexdigest()
        original = raw if digest in self.source_pins else self.canonical_source(raw, self.base.parse(raw, CONFIG))
        expected = QUALIFIED.get(sha256(original).hexdigest())
        if not expected:
            return document
        links = exact_unassigned_operands(original, set(expected))
        if {location: entry[3] for location, entry in links.items()} != expected:
            fail('projection', 'Kyoto script differs from the reviewed unique roster links')
        units = tuple(
            replace(unit, speaker=links[offset(unit)][1]) if unit.speaker is None and offset(unit) in links else unit
            for unit in document.units
        )
        return replace(document, units=units)


QUALIFIED = {'0ae4a768be60fd87788d8d40b604b9957a1d798620443fcc0ba5baf906940113': {294400: 'e9ec260985cfafe2057e76ac7492cb8837b787bc27508f3f9ac6af041bd5e66e',
                                                                      294640: '255971a6092a2772a4eeec8a88e77306736beaf6b059ce777fc00895a1f2e9d8',
                                                                      294948: 'e9ec260985cfafe2057e76ac7492cb8837b787bc27508f3f9ac6af041bd5e66e'},
 '0f09b07deddb2f3fbf96b6381d09cc60a5042559ec1fe14fd2fa470b479d4158': {338548: '6272c1229de5ec874955d079429b92cd55c8c47a9d678e5fbbe0b81ce511fb7a'},
 '1f86c536b358470996378660665a0ac84f2e4bf7d2721ca6f5b9a2dd83a542b5': {335668: '7531c3969ca2e17aeae15a3e16463fef9ecb07f483d38f5863b1c5587e2d135c',
                                                                      336944: 'e5dd805c39cd353879f2db1fef95d0fc1e74fd52b06ff6c3ef89cd03a2746f26'},
 '2d254212efbf6577494ae99afbf8a59a1c10a85ebfe6748fb72ba09be4eebeaa': {298356: '16838ee657924d2344c4d2854c33766618424c3b40126f1a822925a07fcc33e8'},
 '4ba5e288868df2fdf52bdf61085b313547829798611d6d61e515a52708fa0ff3': {329936: '39f7de2195560571fba66da7e6797f95ab5e4bb7c640f3d03e70810c9400d4cd',
                                                                      331376: '39f7de2195560571fba66da7e6797f95ab5e4bb7c640f3d03e70810c9400d4cd',
                                                                      334456: '39f7de2195560571fba66da7e6797f95ab5e4bb7c640f3d03e70810c9400d4cd',
                                                                      335380: '39f7de2195560571fba66da7e6797f95ab5e4bb7c640f3d03e70810c9400d4cd',
                                                                      338140: '39f7de2195560571fba66da7e6797f95ab5e4bb7c640f3d03e70810c9400d4cd',
                                                                      341228: '39f7de2195560571fba66da7e6797f95ab5e4bb7c640f3d03e70810c9400d4cd',
                                                                      341464: '1e2738bad4900cdcb2abc5a80b1594c890d08e6472bc65f94444525f2467a293',
                                                                      344028: '39f7de2195560571fba66da7e6797f95ab5e4bb7c640f3d03e70810c9400d4cd'},
 '60d756450fb2c3cfd706cbaaf4a3236ba5e7c073266981ac58685e232fbbb3a9': {313176: '3343e50b9758319856f2d55a0640a24522ef918bef53f4bc246cf13ce1da3831',
                                                                      315192: '3343e50b9758319856f2d55a0640a24522ef918bef53f4bc246cf13ce1da3831',
                                                                      316744: '3343e50b9758319856f2d55a0640a24522ef918bef53f4bc246cf13ce1da3831',
                                                                      320472: '3343e50b9758319856f2d55a0640a24522ef918bef53f4bc246cf13ce1da3831',
                                                                      327476: '3343e50b9758319856f2d55a0640a24522ef918bef53f4bc246cf13ce1da3831',
                                                                      327692: '9e772b1fd63c9153e0dce72329fe3f36cc9f282e73e8172a167820c40629d793',
                                                                      327908: '9e772b1fd63c9153e0dce72329fe3f36cc9f282e73e8172a167820c40629d793',
                                                                      328940: '3343e50b9758319856f2d55a0640a24522ef918bef53f4bc246cf13ce1da3831',
                                                                      330736: '3343e50b9758319856f2d55a0640a24522ef918bef53f4bc246cf13ce1da3831',
                                                                      333876: '3343e50b9758319856f2d55a0640a24522ef918bef53f4bc246cf13ce1da3831',
                                                                      334096: '3343e50b9758319856f2d55a0640a24522ef918bef53f4bc246cf13ce1da3831',
                                                                      334480: '9e772b1fd63c9153e0dce72329fe3f36cc9f282e73e8172a167820c40629d793',
                                                                      337352: '3343e50b9758319856f2d55a0640a24522ef918bef53f4bc246cf13ce1da3831',
                                                                      340468: '3343e50b9758319856f2d55a0640a24522ef918bef53f4bc246cf13ce1da3831',
                                                                      340784: '9e772b1fd63c9153e0dce72329fe3f36cc9f282e73e8172a167820c40629d793',
                                                                      343200: '3343e50b9758319856f2d55a0640a24522ef918bef53f4bc246cf13ce1da3831',
                                                                      343432: '3343e50b9758319856f2d55a0640a24522ef918bef53f4bc246cf13ce1da3831',
                                                                      352352: '3343e50b9758319856f2d55a0640a24522ef918bef53f4bc246cf13ce1da3831',
                                                                      352872: '3343e50b9758319856f2d55a0640a24522ef918bef53f4bc246cf13ce1da3831',
                                                                      356540: '3343e50b9758319856f2d55a0640a24522ef918bef53f4bc246cf13ce1da3831'},
 '85bdc364507811bdb86abe10e6fd6c8fa6f127455cda6a515c6dc5fa282e7173': {358256: '50f7057704d85e764e876f9caae9d8a4d9192e3f1509d7b1d26c75f555bd91ee',
                                                                      358468: 'a74c0a2caea73e7c7fe671c43382803fc30c332dd1fd41534dc755ce6fe60d62',
                                                                      358692: '50f7057704d85e764e876f9caae9d8a4d9192e3f1509d7b1d26c75f555bd91ee',
                                                                      359000: 'a74c0a2caea73e7c7fe671c43382803fc30c332dd1fd41534dc755ce6fe60d62',
                                                                      359244: '50f7057704d85e764e876f9caae9d8a4d9192e3f1509d7b1d26c75f555bd91ee'},
 '8703969769433c3c076d9c1e7b3c33dabdcd32b160ba57b4cd237387e3309983': {291184: 'd7a3ff91a4e92f4cacbc882bcb85ed22a52237fdcd1ec4ebc2961a340eed82ad',
                                                                      291484: 'e5487f36e789793900947d679718bda74beb8ab9afc663f02480c823775c6737'},
 '993bced4d79597df521f485aec8015ef152b2744b2ba0098c0b24acb1310f28e': {326208: '4f94b43ec28e1be67a8670bc684a3fb5c5d3d3026b521a7e9134dc2fa127c6bf',
                                                                      326532: '4acc0b8137d87a2eadf5fc0fb74d878f045759607c1afa4026413bf4ba9bffa9',
                                                                      337296: '4f94b43ec28e1be67a8670bc684a3fb5c5d3d3026b521a7e9134dc2fa127c6bf'},
 'a10cf1e0d692435fa5ca502de80d21ff5037b4f7ecaae8c41f0534ebaa2980c7': {363188: '885909aa311695d4b85c2edf65a4b40ed06750dd77d95179283e695d70f52aa0',
                                                                      364408: '885909aa311695d4b85c2edf65a4b40ed06750dd77d95179283e695d70f52aa0'},
 'bc20363146554e2f5da0007c276c89095a88957fda27abb3a28ee268d88640cd': {502008: '16838ee657924d2344c4d2854c33766618424c3b40126f1a822925a07fcc33e8'},
 'd716c35a37fdcb51c8f7360a228acbb4157f39e1141992ab7d0aadc5fb208f40': {291324: 'fa942418cc419d90d29a2284a7746d9eb182891bf01ceb46f4b638833a87b562',
                                                                      291784: 'fa942418cc419d90d29a2284a7746d9eb182891bf01ceb46f4b638833a87b562',
                                                                      293756: '6647262acb4c46da744df1d65b0475c47169011b515fc3e730cff136e8bca136',
                                                                      295572: 'fa942418cc419d90d29a2284a7746d9eb182891bf01ceb46f4b638833a87b562',
                                                                      296544: '6647262acb4c46da744df1d65b0475c47169011b515fc3e730cff136e8bca136',
                                                                      296880: 'fa942418cc419d90d29a2284a7746d9eb182891bf01ceb46f4b638833a87b562',
                                                                      300076: 'fa942418cc419d90d29a2284a7746d9eb182891bf01ceb46f4b638833a87b562',
                                                                      305800: 'fa942418cc419d90d29a2284a7746d9eb182891bf01ceb46f4b638833a87b562',
                                                                      309016: '6647262acb4c46da744df1d65b0475c47169011b515fc3e730cff136e8bca136',
                                                                      309756: '73ef4331a0cc94e77d2ea4f073a00df10fddc5e2904508df6e208682ef7f7cbf',
                                                                      314660: 'fa942418cc419d90d29a2284a7746d9eb182891bf01ceb46f4b638833a87b562',
                                                                      315740: '73ef4331a0cc94e77d2ea4f073a00df10fddc5e2904508df6e208682ef7f7cbf',
                                                                      317016: '73ef4331a0cc94e77d2ea4f073a00df10fddc5e2904508df6e208682ef7f7cbf',
                                                                      318940: '73ef4331a0cc94e77d2ea4f073a00df10fddc5e2904508df6e208682ef7f7cbf',
                                                                      319256: '6647262acb4c46da744df1d65b0475c47169011b515fc3e730cff136e8bca136',
                                                                      335664: '73ef4331a0cc94e77d2ea4f073a00df10fddc5e2904508df6e208682ef7f7cbf',
                                                                      372476: '6647262acb4c46da744df1d65b0475c47169011b515fc3e730cff136e8bca136',
                                                                      372704: '73ef4331a0cc94e77d2ea4f073a00df10fddc5e2904508df6e208682ef7f7cbf',
                                                                      374932: '6647262acb4c46da744df1d65b0475c47169011b515fc3e730cff136e8bca136'},
 'e0b1fdea2aeb104359fe3aa2f5087ffb86436c424352a369b08fdee228b99c22': {271488: '16838ee657924d2344c4d2854c33766618424c3b40126f1a822925a07fcc33e8',
                                                                      276432: '16838ee657924d2344c4d2854c33766618424c3b40126f1a822925a07fcc33e8'}}
