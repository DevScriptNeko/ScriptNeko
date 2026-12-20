# SPDX-License-Identifier: GPL-3.0-only
"""Retain native localized aliases and qualify only source-anchored continuation rows."""

from collections.abc import Mapping
from dataclasses import replace
from hashlib import sha256
from struct import pack

from scriptneko.sdk import Document, FormatError

from .compiled import CompiledRpycLiterals, _frame
from .compiled_editable import EditableCompiledRpycLiterals, capture, fields, project, targets
from .caffeine_continuations import VARIANT, UNNAMED


# Each entry binds a member structure and pairs of editable target and anchor nodes.
SITES = {
    'tl/chinese/adeen_1.rpyc': ('583a01c5fc6e2db9a9e9a53bf9375cd39d755b1c3793583f64d5ab958e8206fa', (
        (341, 299),
    )),
    'tl/chinese/father_1.rpyc': ('b92341000521d449df4c0d14075e320496b66b5464bd0c64a3cfb1d7af8a5a16', (
        (341, 299),
    )),
    'tl/chinese/mohkan.rpyc': ('81d4454824acf5beaa7d624d14681bf690e9488566e4713a3b9ab0ec6791c78d', (
        (173, 131), (257, 215),
    )),
    'tl/chinese/prologue_1.rpyc': ('9295dd51f09f04796132e385c4257d6c6f77aaa9341b2b03b3cbff0dc6b7a8c8', (
        (637, 594), (1562, 1520),
    )),
    'tl/chinese/prologue_2.rpyc': ('4ed1485ecebc9ad07ae33f3ddcf1f6a1e8d22a7dac093d74632225b581f85249', (
        (1056, 1014), (1602, 1560), (1812, 1770), (2526, 2484), (4123, 4081), (5344, 5302),
        (5386, 5302), (5512, 5470), (5638, 5596), (5848, 5806), (6268, 6226), (6688, 6646),
        (7403, 7361), (8370, 8328), (9042, 9000), (9504, 9462), (9840, 9798), (9966, 9924),
        (11478, 11436), (13032, 12990), (13116, 13074), (13536, 13494), (13830, 13788), (15090, 15048),
        (15552, 15510), (15846, 15804), (15888, 15804), (16224, 16182), (17106, 17064), (17862, 17820),
        (17988, 17946), (18240, 18198), (18408, 18366), (18618, 18576), (18870, 18828), (18954, 18912),
        (19374, 19332), (19626, 19584), (19920, 19878), (20382, 20340), (20508, 20466), (20592, 20550),
        (20718, 20676), (21180, 21138), (21306, 21264), (21432, 21390), (22062, 22020), (22356, 22314),
        (22482, 22440), (22650, 22608), (22734, 22692),
    )),
    'tl/chinese/trading_house_2_1.rpyc': ('1f922ecd6adc15b97a9cb52b3a744f28cda146260d1aec3657e00d899f5d1b30', (
        (4759, 4717), (4927, 4885), (5095, 5053), (5480, 5438), (5900, 5858), (6320, 6278),
        (6656, 6614), (7839, 7797), (7965, 7923), (10576, 10534), (11094, 11052), (12775, 12733),
        (13874, 13832),
    )),
    'tl/chinesetrad/cupping_room.rpyc': ('dd0eeaa999947f6cd2a4051435cb23bf2f88e9aee03f9cb6d43aac1bdd0268f2', (
        (1854, 1812), (1938, 1896), (2106, 2064), (2316, 2274), (2526, 2484), (2610, 2568),
        (2904, 2862), (3198, 3156), (3450, 3408), (3618, 3576), (3996, 3954), (4164, 4122),
        (4332, 4290), (4416, 4374), (4500, 4458), (4920, 4878), (5089, 5047), (5257, 5215),
        (5384, 5341), (5426, 5341), (5510, 5468), (5678, 5636), (5720, 5636), (6266, 6224),
        (6644, 6602), (6854, 6812), (7106, 7064), (7274, 7232), (7484, 7442), (7694, 7652),
        (7820, 7778), (7904, 7862), (9500, 9458), (9752, 9710), (9878, 9836), (10130, 10088),
        (10635, 10593), (10803, 10761), (10929, 10887), (11433, 11391), (11559, 11517), (11937, 11895),
        (13365, 13323), (13449, 13407),
    )),
    'tl/chinesetrad/elevator.rpyc': ('fa96777f083666fd1ef7efc61f60b279f9c27441293fcb6d9811ee489ec059fb', (
        (1181, 1139), (2105, 2063), (2147, 2063), (2189, 2063), (3744, 3702),
    )),
    'tl/chinesetrad/eliza_caffeine_test.rpyc': ('869a41099e22bb7660ebcd61dc9a6a12d1d47a818f54800d635c6a4370914a75', (
        (11471, 11429), (15335, 15293), (19325, 19283), (19535, 19493), (24302, 20669),
    )),
    'tl/chinesetrad/father_1.rpyc': ('fb381e03556deabf7fd92acbdfa9d61a37635988021a55693bbcb6d17f0c6b51', (
        (342, 299),
    )),
    'tl/chinesetrad/library.rpyc': ('b267bb8aa344e18f90b6917beecaca788486d0d5976c665fd23397c359b6d590', (
        (1983, 1941), (2571, 2529), (2655, 2613), (2908, 2866), (3034, 2992),
    )),
    'tl/chinesetrad/moriya.rpyc': ('32448c2f48a33ee1d9a15f44295cefa17246a4d123997d576bf194c47c84f0fd', (
        (721, 679), (847, 805), (2990, 2948), (3074, 3032), (3200, 3158), (3284, 3242),
        (3368, 3326), (4502, 4460), (4880, 4838), (5006, 4964), (5174, 5132), (5511, 5469),
        (5553, 5469), (7275, 7233), (8031, 7989), (9669, 9627), (9753, 9711), (10467, 10425),
        (10677, 10635), (10887, 10845), (11309, 11267), (20216, 20174), (20468, 20426),
    )),
    'tl/chinesetrad/moriya_2.rpyc': ('97c4c7a985779763fc712e34cdcc40e74e9184ffcc3b7a999a9d581d8f94eb2e', (
        (1685, 1643),
    )),
    'tl/chinesetrad/park.rpyc': ('63de4a125d6e3d964688159fc1e8166586bf803d469ae3f9c4b6827c77fbf0f8', (
        (1937, 1895), (2021, 1979), (2526, 2484), (2694, 2652), (4248, 4206),
    )),
    'tl/chinesetrad/prologue_1.rpyc': ('32d2588fa71960cd24f096ac64ad2ba9b90e86a96d534bc957f0277249dae9d1', (
        (639, 596), (1566, 1524),
    )),
    'tl/chinesetrad/prologue_2.rpyc': ('c426548c480165bdab2b70ec63a7167c132cd8b8a1b2a1aa69d460760f1ce7ca', (
        (1058, 1016), (1606, 1564), (1816, 1774), (2531, 2489), (4129, 4087), (5349, 5307),
        (5391, 5307), (5517, 5475), (5643, 5601), (5853, 5811), (6274, 6232), (6696, 6654),
        (7410, 7368), (8385, 8343), (9057, 9015), (9519, 9477), (9863, 9821), (9989, 9947),
        (11503, 11460), (13064, 13022), (13148, 13106), (13569, 13526), (13863, 13821), (15124, 15082),
        (15586, 15544), (15880, 15838), (15922, 15838), (16258, 16216), (17141, 17099), (17897, 17855),
        (18023, 17981), (18275, 18233), (18443, 18401), (18654, 18612), (18906, 18864), (18990, 18948),
        (19410, 19368), (19663, 19620), (19957, 19915), (20419, 20377), (20545, 20503), (20629, 20587),
        (20755, 20713), (21217, 21175), (21343, 21301), (21469, 21427), (22099, 22057), (22393, 22351),
        (22519, 22477), (22687, 22645), (22771, 22729),
    )),
    'tl/chinesetrad/sparkwood_1.rpyc': ('dd23cf722ddd77a4b1dd3faca415bdd56b5892af2e945b5caf5adf341e4a1f14', (
        (1265, 1223), (1811, 1769), (2021, 1979), (2988, 2946), (3198, 3156), (3282, 3240),
        (3366, 3324), (3534, 3492), (3702, 3660), (4080, 4038), (4164, 4122), (5005, 4963),
        (5131, 5089), (5299, 5257), (5425, 5383), (5509, 5467), (5551, 5467), (5635, 5593),
        (5719, 5677), (6013, 5971), (6223, 6181), (6433, 6391), (7275, 7233), (7619, 7577),
        (7745, 7703), (8879, 8837), (9131, 9089), (9425, 9383), (9803, 9761), (9971, 9929),
        (10181, 10139), (10685, 10643), (11379, 9299),
    )),
    'tl/chinesetrad/sparkwood_2.rpyc': ('294a8bdad93247b3582f5c7eedd94d1a281b6cee48e1b9d8a2c190c82dda3bbb', (
        (342, 300),
    )),
    'tl/chinesetrad/sparkwood_3.rpyc': ('0acc806ccaa4dfed58c280c876c6cd9d70e94e5045648db273defc3033f87c2e', (
        (3491, 3449), (3575, 3533), (5465, 5423), (6725, 6683), (7061, 7019), (10127, 10085),
        (10211, 10169), (10379, 10337), (10883, 10841), (11009, 10967), (12017, 11975), (12059, 11975),
        (12101, 11975), (12269, 12227), (12479, 12437), (12605, 12563), (12857, 12815), (13025, 12983),
        (14285, 14243), (14747, 14705), (14873, 14831), (15041, 14999), (15125, 15083), (15293, 15251),
        (15461, 15419),
    )),
    'tl/chinesetrad/taka_1.rpyc': ('0cdd7c3b9f8a3960bdd4431d84839275ae4cee5396967cfeba611e3fca069efd', (
        (1143, 1101), (1269, 1227), (1605, 1563), (1857, 1815), (1941, 1899), (2487, 2445),
        (2571, 2529), (2949, 2907), (5393, 5351), (7577, 7535), (7703, 7661), (10601, 10559),
        (11105, 11063), (12198, 12156), (12492, 12450), (12955, 12913), (13543, 13501), (13585, 13501),
        (13711, 13669), (17492, 17450), (17534, 17450), (17744, 17702), (18794, 18752), (18920, 18878),
        (19004, 18962), (19215, 19172), (19551, 19509), (19593, 19509), (19719, 19677), (19803, 19761),
        (20685, 20643), (20853, 20811),
    )),
}


def require(test):
    if not test:
        raise FormatError('speaker', 'The localized Caffeine source actor evidence no longer matches')


def shape(parent):
    """Hash noneditable bytes and literal positions. Never hash editable prose."""
    frame = _frame(parent.raw, VARIANT)
    hasher = sha256()
    def add(blob):
        hasher.update(pack('<Q', len(blob)))
        hasher.update(blob)
    add(pack('<I', frame.slot))
    add(frame.inactive)
    add(frame.trailer)
    start = 0
    for span in sorted(parent.state.spans, key=lambda x: x.start):
        if not span.editable:
            continue
        require(start <= span.start < span.stop <= len(frame.payload))
        add(frame.payload[start:span.start])
        add(span.key.encode('ascii'))
        start = span.stop
    add(frame.payload[start:])
    return hasher.hexdigest()


class CaffeineLocalizedExtensions:
    api_version = 1
    format_id = 'vn_renpy_container:caffeine-localized-extension-actors'
    version = '1.0.0'

    def __init__(self, cancellation=None):
        self.parent = CompiledRpycLiterals(cancellation)
        self.writer = EditableCompiledRpycLiterals(self.parent.cancellation)

    @staticmethod
    def options(config):
        if not isinstance(config, Mapping) or len(config) != 2:
            raise FormatError('config', 'Select a reviewed Caffeine localized script')
        captured = {}
        for i, item in enumerate(config.items()):
            if (i > 1 or type(item) not in (tuple, list) or len(item) != 2 or
                    type(item[0]) is not str or item[0] not in ('variant', 'member') or
                    item[0] in captured or type(item[1]) is not str or len(item[1]) > 256):
                raise FormatError('config', 'Invalid Caffeine actor mapping option')
            captured[item[0]] = item[1]
        if captured.get('variant') != VARIANT or captured.get('member') not in SITES:
            raise FormatError('config', 'Unknown localized member or dialect')
        return captured['member'], {'variant': VARIANT}

    def validate_config(self, config):
        self.options(config)

    def qualify(self, raw, config):
        member, options = self.options(config)
        fingerprint, links = SITES[member]
        parent = self.parent.parse(raw, options)
        require(shape(parent) == fingerprint)
        original = project(parent, options)
        by_key = {unit.key:unit for unit in original.units}
        labels = {}
        for target, anchor in links:
            current = by_key.get(f'rpyc-slot-02-literal-{target:06d}')
            source = by_key.get(f'rpyc-slot-02-literal-{anchor:06d}')
            require(current is not None and current.speaker == 'extend')
            require(source is not None and source.speaker and source.speaker != 'extend')
            require(source.speaker not in UNNAMED and current.key not in labels)
            labels[current.key] = source.speaker
        linked = tuple(replace(u, speaker=labels[u.key]) if u.key in labels else u for u in original.units)
        return replace(original, format_id=self.format_id, units=linked), original

    def parse(self, raw, config):
        return self.qualify(raw, config)[0]

    def snapshot(self, document):
        if type(document) is not Document:
            raise FormatError('snapshot', 'An original Caffeine document is required')
        data = fields(document, {'format_id','raw','units','state','diagnostics','api_version'})
        if type(data['format_id']) is not str or data['format_id'] != self.format_id:
            raise FormatError('snapshot', 'Unexpected Caffeine document type')
        return capture(replace(document, format_id=self.writer.format_id))

    def render(self, document, replacements, config):
        seen = self.snapshot(document)
        before, original = self.qualify(seen[2], config)
        require(self.snapshot(before) == seen)
        admitted = targets(replacements, set(original.state.editable_keys))
        require(self.snapshot(document) == seen)
        raw = self.writer.render(original, admitted, {'variant': VARIANT})
        fresh = self.parse(raw, config)
        require(self.snapshot(document) == seen)
        require(tuple((u.key, u.speaker) for u in fresh.units) == tuple((u.key, u.speaker) for u in before.units))
        return raw

# For these slots a missing localized ID selects the default dialogue, whose
# declared role is present verbatim on an independent line in the same member.
# The same-member line is only an alias witness, not a textual predecessor.
FALLBACKS = {
    'tl/chinese/prologue_1.rpyc': ((216, 510, '5eb59fe89054e5383886e6b809c9f8f406e832ccd9074289a5cdbe8fdb8a3fde'), (342, 510, '5eb59fe89054e5383886e6b809c9f8f406e832ccd9074289a5cdbe8fdb8a3fde')),
    'tl/chinesetrad/prologue_1.rpyc': ((215, 510, '5eb59fe89054e5383886e6b809c9f8f406e832ccd9074289a5cdbe8fdb8a3fde'), (341, 510, '5eb59fe89054e5383886e6b809c9f8f406e832ccd9074289a5cdbe8fdb8a3fde')),
}


class CaffeineFallbackActors(CaffeineLocalizedExtensions):
    format_id = 'vn_renpy_container:caffeine-fallback-extension-actors'

    @staticmethod
    def options(config):
        member, mode = CaffeineLocalizedExtensions.options(config)
        require(member in FALLBACKS)
        return member, mode

    def qualify(self, raw, config):
        member, _ = self.options(config)
        linked, original = super().qualify(raw, config)
        by_key = {unit.key: unit for unit in linked.units}
        updates = {}
        for target, witness, fingerprint in FALLBACKS[member]:
            item = by_key.get(f'rpyc-slot-02-literal-{target:06d}')
            alias = by_key.get(f'rpyc-slot-02-literal-{witness:06d}')
            require(item is not None and item.speaker == 'extend')
            require(alias is not None and alias.speaker and alias.speaker not in UNNAMED)
            require(sha256(alias.speaker.encode()).hexdigest() == fingerprint)
            updates[item.key] = alias.speaker
        return replace(linked, units=tuple(
            replace(u, speaker=updates[u.key]) if u.key in updates else u for u in linked.units
        )), original
