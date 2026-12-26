# SPDX-License-Identifier: GPL-3.0-only
"""Exact stock directories with separately authored, ordinary language archives.

No extraction hook. The fixed notice stays in the archive and never becomes
an SDK path. The whole original payload, including every opaque member, must
remain byte-identical. Only independently decodable file types are projected.
"""
from dataclasses import dataclass, replace
from hashlib import sha256
import struct
from types import MappingProxyType

from scriptneko.sdk import FormatError, GameAssetError

from . import hashihime, hashihime_names, morgana


@dataclass(frozen=True)
class Slot:
    title: str
    locale: str
    path: str
    size: int
    count: int
    stories: int
    signature: str
    digest: str
    revision_of: str = ''
    base_track: str = ''

    @property
    def variant(self):
        return f'plain-{self.title}-{self.locale}-v1'


SLOTS = (
    Slot('nora', 'bgimage', 'bgimage.xp3', 546468557, 255, 0,
         '1db2814399321aefc01161208a381658783cdd8649dae9244f64578b66c246a9',
         '371c8ed41478ab2b935299c12c732d20cb94cee539ae77b68972cdba1c50249c'),
    Slot('nora', 'data', 'data.xp3', 1011577006, 1135, 124,
         '97ff0e1e9ea5f52541e6f5bfc1439b1885977b303c09d868ba24c954e30a84b3',
         '15a58e7da011206f584155f418831ec7b87af55c95b602e9b591034b19a6cd61'),
    Slot('nora', 'evimage', 'evimage.xp3', 978965188, 334, 0,
         'c5b881ec0144afda8c106d8f3282a3176a3d8d1d95a71a2e581aa880537058bf',
         'be04fa08affc88a81d597549f948acb12eb063fdc4f59ecf100d321e971128e2'),
    Slot('nora', 'fgimage', 'fgimage.xp3', 568093725, 2642, 0,
         '7580c65e68ccdc45b8895159feb147cfb0947e7a90a5142c2aa3dca06383840c',
         '5d660520957ccd54e16f2fe4e11438cf7e59efd6d52c48091130e4c6179b9480'),
    Slot('marco', 'data', 'data.xp3', 622697526, 2788, 0,
         '7227f291764e66634c435798873315412beb66412fb6ba6b32f648ea5c809f42',
         '069a254bb0820863760103c6c128b8ef5b5cb4694cd39774014bddc55c79b1d9'),
    Slot('marco', 'patch', 'patch.xp3', 22237048, 77, 33,
         'b1944488e356d96c01c3243aeb9f6214dfdafeab1ef7b3901126c345a62ddf6b',
         '4ca3ed4bd878bae4065f1563e1565200ee4d319280ad235a43c87a5f93d2920d'),
    Slot('marco', 'bgimage', 'bgimage.xp3', 1037626583, 434, 0,
         '688ffa32a167ef08799ea5f3f36dc759a9fe92bf719f4ea2f852fc9195fe23f3',
         '79c94b1add6f56d35d981404854a817d123a6b4a9b8d941fb6dc15bdc584665f'),
    Slot('marco', 'evimage', 'evimage.xp3', 1492555167, 773, 0,
         '872d670f0e0f2dea5ea7fcd26cbf2447f6e871d7a59452dc5a166d8841615439',
         'bd6c8b44f1b4a49ec82910aab07e3d191b8e96759d4308935a638571c07e9f0f'),
    Slot('marco', 'evimage2', 'evimage2.xp3', 1544510693, 817, 0,
         '030055fc055213b44207c5e4e9a9b0b818decef4e2abe8a2d4825a474a35f30f',
         '5e2f8a6300e1f4a57d1600c54751f2a1f7f5e58f907871284a5b9eba6ff829ed'),
    Slot('marco', 'fgimage', 'fgimage.xp3', 811306514, 1810, 0,
         '1f816a907e7336593983431487124a4883266764a032fa795940f7009f4c1c35',
         '9f92a9b200067948edcbd3a73daaba49d0f5871d950db92a51705e23bb82d3d9'),
    Slot('marco', 'others', 'others.xp3', 1171465323, 143, 0,
         '26036afdb6d5e17617a5384640f19470cb8aa26eb9641eb0d2cec060b08a93f3',
         '4b4372ddbdc96c5dbde10e26e564dd60d0bcf9be6dd5f8b65cb484d395f48707'),
    Slot('hashihime', 'base', 'data.xp3', 2052607314, 15265, 0,
         'f25ec3515b43faa21a2de76eb63a2757f4da510c06c0fdd4919546de44e7e064',
         'b9542fdc92284e37a44d24a2db4b9a761bb49b4df83f0e0cd56f5ad6c3c94373'),
    Slot('hashihime', 'en', 'data_en.xp3', 62250229, 223, 36,
         'f6dd7893ed3f2dcda2e31b3b26e48263535f1a76722bdedf4375c487886612b7',
         '7f1223bcefab3d6f2f35133c28a9cbac0399fa854bfb70fea08298c260e79217'),
    Slot('hashihime', 'zh-CN', 'data_zh_hans.xp3', 60669588, 223, 36,
         '722ef88317a35ba32ab9d587e16914b569cc24cc164ae1d0389dfe19cde816e5',
         '22f010ab63cf8d21a8f70ea4a76f7ceb5e8e3df30688ec5a110158e6841393c5'),
    Slot('hashihime', 'zh-TW', 'data_zh_hant.xp3', 60835658, 223, 36,
         'cd2bc39ccc8575cf38090f5c86c4a326ed289d1c2f168dbc3f1a05d1bf77dd50',
         'c1a471736bc39c5f6bae4e58abbc85c6ff4513d6850a1c64c6f68c0499e66b9a'),
    Slot('morgana', 'base', 'data.xp3', 393373849, 1935, 0,
         '697dada00e47e4c9ccaf1305353f2b00006a2bc7f57cd18fe947491f3369ebb3',
         '41dac4252296046d31b1d7085d74a4dcf92c27e84662458ba7c274c98ee3769f'),
    Slot('morgana', 'en', 'data_en.xp3', 49046881, 491, 22,
         '461e735702a4cdc53d75824883d2c3314ff34548c1efb2a449de3a0742a4a785',
         'b6948f50afa351e2d48c721f234fafef021bfa0f5ea5ba670a8ebe4cb2639691'),
    Slot('morgana', 'fr', 'data_fr.xp3', 46560837, 502, 22,
         '1958f4abe600e0e5d09646a780ed54e7dffaa0ba319fb9fb99923f6222b5bc66',
         '61fcf864bab560ab349e747d26d87ece751b9ffe5408a742ae8d980b6401a976'),
    Slot('morgana', 'it', 'data_it.xp3', 59398627, 502, 22,
         '31fb4e7befc1c4484b5fdb852439e2f9de57b26453904ef5393b031fcf9754dd',
         '615b33c2da2f177058a77f119f38e81bb14180e7187c2cba84438822c98e1fba'),
    Slot('morgana', 'ja', 'data_jp.xp3', 33394089, 559, 22,
         'b6eb63199a95965e1e94454ee8aea598cba0399c507888889cbb7efc5498243d',
         '6d3148d82c6f5df45825a0fa3d4992effc27a63f2e4a0a0f1a4773a0b7b08a79'),
    Slot('morgana', 'ko', 'data_ko.xp3', 73712534, 721, 22,
         '10ec4a99fd8b48ae3ca8dc15c2f8a08afda1ca7f7642a427b9b2a74eb0a05e7a',
         'ddb50db70185996f0074aa8e9e108b006eaacf74b5bf17773a986efb13197f14'),
    Slot('morgana', 'pt-BR', 'data_pt-br.xp3', 48353453, 495, 22,
         '4181b8fbb1492d5b23bf3247c80534db4be7094fec39b3abb21048e65f0cacdf',
         '3f303a6f6cff3be4d9a04e69d208e549b6678b82d63150909985e9fb1a6442af'),
    Slot('morgana', 'ru', 'data_ru.xp3', 49197758, 494, 23,
         'ef7a2b7bba50fc3c4441068b2859e6e16226c6868977e3ff0cde657f54467ad6',
         '1846e8b49d69531430ea437d7cdd472ab7aa95835e2ef95768678aa3145d4e16'),
    Slot('morgana', 'zh-CN', 'data_zh.xp3', 49225690, 585, 21,
         'd4eaf5547982585195e8f658834cb515d7d138501c6233b46bf68ed88b330c5e',
         'f7270c467dc7814a946c0dc0e000d7826f4ff747ab85a541d2c2d9dd9720cb17'),
    Slot('requiem', 'base', 'data.xp3', 426394826, 1785, 0,
         '6e5c067eb8599c56d214b3ee77d82c69023617e2688720d0fba85fedbc7fa8e8',
         '45e0b87e70862434538131b85c9c54871c268598193aab533a0365278515cffd'),
    Slot('requiem', 'en', 'data_en.xp3', 33066731, 289, 13,
         '2e626ffff4feb30f8929d1d5b365ee210a8f6e85b27018c20e19a6698224e10e',
         'feed2031c749b3ec7bc51e00c5e4eec47c0f7223c37c4f5a504c98b1db7ea341'),
    Slot('requiem', 'fr', 'data_fr.xp3', 26415522, 304, 13,
         'f0f3d71127156aba6d9c835459ec219efa24999d3aed72c9961a8399739c103d',
         'c96d49052aaf468d6c0c4c59c6aacc3d4d64ae99b36da9b132b70670a05898a1'),
    Slot('requiem', 'ja', 'data_jp.xp3', 28413665, 408, 12,
         'f3b39285b5e0cfaa41f5e8f0716f71085cac25dbf3615c61824bcdb76574ec4f',
         '6c8d3116c096fdf3fb5945622562ddbbc9fb20841c9a294db37bd2b41216a28d'),
    Slot('requiem', 'ko', 'data_ko.xp3', 30932335, 288, 13,
         '25faa9efb74ca00537c951b24452ea6dd2683c3609a1c7446d78b36857bb5491',
         '2b4a2b8ea805030e6a75f1d7676a622acb3c56672921444867b60185c0ac0825'),
    Slot('requiem', 'zh-CN', 'data_zh.xp3', 42515915, 519, 13,
         '85eef840d88272c2a2e132e82ff8837f0bc4affd22146989fb2160c4f2916e64',
         '297cdd16c7318343878036277a54d49e27299ee26c7bcf180a30aa441d6e6e41'),
)
# Two ordinary KAG streams with standard raw/zlib segments and valid Adler-32
# on every entry. Stock bytes and the original index pointer are pinned.
# Separate from the multi-archive language selector.
_KAG = (
    Slot('natsusemi', 'ja', 'data.xp3', 6417962, 105, 3,
         '143a0d97163cd831d9344ccecdd96e165ae72c4d900b108be4ec6f1b852dbdf9',
         '48f3300a9ed1605c76b80ba7cc39305e4403fa67b6ca634aaa9b88f59aafc47c'),
    Slot('soremata', 'en', 'patch.xp3', 798563, 23, 1,
         '823051276f440307d27b8d02006de000d32a664c8dc1a42f658a7ea3a9e76eca',
         '3ad93b57e7a9c989a74a1f0acf2f53a50d7558cecdb09e3cbf80527d45e03cb1'),
)
_TEXT_PATHS = {
    '0c3e7fe2a270698de26a4fb5847e8d0b8dc5a367e13762195b888777ca5d0057': 'plain',
    '331b0f85443c9dda8778e4a926ae376ea64998449b7b25aae4d4bf081f4a6384': 'roles',
    '0e22ba74effd29e0e8a19a1d25a7d624864f311a664bf3ee71b9ba1103044335': 'roles',
    '40496e0d75dd76bb0119652d8292eda568815f8475849742dbd4149e3f3c48e1': 'wrap',
}
_POINTER = {'natsusemi': 6413984, 'soremata': 797750}
_MARCO_UI = replace(next(s for s in SLOTS if s.title == 'marco' and s.locale == 'data'), locale='data-ui')
# G-senjou no Maou. These exact stock files have a small subset of ordinary
# graphics. No story slot, automatic language or other member is implied.
_ART = (
    Slot('maou', 'evimage', 'arc/evimage.xp3', 295261336, 248, 0,
         '97029c31c2cb80e829e7b63ffbc1c75a66a13449afb8fc6d145558b67ede945e',
         'a15051369f02704f463d969b5adf18ade85bf72c3ce15ed1b00a5da13e2e6f89'),
    Slot('maou', 'face', 'arc/face.xp3', 123137448, 1508, 0,
         'c3002bb72f3243150a127f5575acb7dee6fe057f33fcc869045671e3cdab7e3a',
         '34b52dda88f7003a5388ab0605ae2a792e87552127101038bcf11bac19003e02'),
    Slot('maou', 'fgimage', 'arc/fgimage.xp3', 159662253, 5871, 0,
         '8ee1725956382fec2788e9b4254ee54505d711466b385795c36ae54ce40170b8',
         'f0e5cf210c3dc4075b47d7862d8ce3668442876c2971261cce48548c7319ce4d'),
    Slot('maou', 'data', 'data.xp3', 50915362, 587, 0,
         '3c2034511505a299cd5708af370c59976735983e8d412adbb4a3ae90f8ed396a',
         '9c9f9fa7a6f40e7085664852041821515ccfdf26e06571943eacb39288db720e'),
)
_ART_NAMES = MappingProxyType({
    'evimage': frozenset({
        'ff5c2dd9e66e96af3f11d57fe7b70856a539ce1b704761d94ae742695911274e',
    }),
    'face': frozenset({
        'a5d940a2db3858693389ebb893a60789ce37e18384cf06a88aff5b4036a42f76',
        '1596c524e108b9ba2a6420dfced0ec45990c804fd9666b1eae8a728af1642cba',
        '68e225d14dca7c0f833be24e11106119797a9c91339c2c2b95ad67381ab51cf5',
        '832cf16b51dcadce058ab32754044474cda663c209c50a0ee977cf1c2d946d61',
    }),
    'fgimage': frozenset({
        'eda055c68430fef2c991c77424101d494bd74ed0e8756d6a46d42d6d79a014f8',
        '295ad7ef55ea6cc633becde314c5c8df20f084257b9230e808ed6191a32e4146',
        'f02076815b63fb14dc02f38b68e3dc357a46628698a5d5dcba450469c72e8186',
        'e92a94cd081826152b52433e2911c62cfa5496871c87d50facae7626ba17cdda',
        'be4e99b56f1b725526c91521787706e1aa8151e4ac2a68fc47b333515d7cff18',
        'c9254c853fba5ddcc1796fdb9c838c64f62c03c3a0f26bc5064d43160f138fb6',
        '4c49ec1adfc21af5e13d298b441a8023b9c9fa5b45dbb2d1bf949bd9f4b395dd',
        '40788fdb4496486ddc8bb5197e133469729b28d7a7b6105e362d70982cc6a55f',
        '111d68f41c7ef54bd18067cce413511ae29e4d5b454fe7443d944ddbd63e4a8e',
        '18f757b1c13dd39fcd68ebac04a6faf518b640f60907d6e02cffee2380c7640f',
        '12a2fdc742d43c85dbec982d832936f3cbad132b7aff18c6f45b4105f6b37bde',
        'cee30a282754fedb3e243cb97d5db4112c5ef15a497647d2f004648fe23a08d4',
        'feaefeefd691e451c875815a103e326ba9baf0267d87da21487e72b666f7a3d5',
        'ee519d07af281db3bb75dbf60eff9cf9c40eb4f1e0319d673375916d93c902c5',
        '7c41afe102711dbb49dad1d8eb3ec096f983908b7c416224de23088c6e596126',
        '96c01de3c9a2479fe4a0e04e786de0888c131a6a3b37c1723b8735598af0183f',
        '45811f7e9452810a8338ab54753915b3d6a1ed2d7cb6d7c46f403c77eea1abbd',
        '4be2a6079d569ebfdb2b8178efaa99b10c5883b8d2b298e5d0464a3197a39d59',
    }),
    'data': frozenset({
        '3cf05b72333a59924c1caf87e06ae07f1c2366d77471e102e76c5c2cf3d5a9ff',
        'a5fd874947b72f621806be0d2d979d981336ee1b5d7a600d7b39be4c51ccf2f1',
        '55f64044ee93df5640a193f65324d706479c57e1c020773b30dc89b920d79c52',
    }),
})
# Separate manual action. Neither the stock scanner nor ordinary PIMG editing
# may automatically change other layers which share a physical slot.
_MARCO_GROUPS = tuple(replace(s, locale=s.locale + '-shared', stories=0)
                      for s in SLOTS if s.title == 'marco' and s.locale in ('data', 'patch', 'others'))
_MARCO_FRAMES = replace(_MARCO_UI, locale='data-frames')
_MARCO_DATA_LOCAL = replace(_MARCO_UI, locale='data-ui-local')
MARCO_ART = (_MARCO_DATA_LOCAL, *(replace(s, locale=s.locale + '-local')
                                 for s in SLOTS if s.title == 'marco' and s.locale not in ('patch', 'data')))
_NORA_DATA = next(s for s in SLOTS if s.title == 'nora' and s.locale == 'data')
_NORA_UI = replace(_NORA_DATA, locale='data-ui')
_NORA_LOCAL = tuple(replace(_NORA_UI, locale='data-ui-local-' + lang, stories=125 if lang == 'ja' else 124)
                    for lang in ('ja', 'en', 'zh-CN', 'zh-TW'))
_NORA_ART = tuple(replace(s, locale=s.locale + '-local') for s in SLOTS if s.title == 'nora' and not s.stories)
NORA_REVISIONS = (*_NORA_LOCAL, *_NORA_ART)


def large_revision_limit(slot):
    return min(slot.size + 1024**3, 2 * 1024**3 - 96 * 1024**2)


nora_limit = large_revision_limit


def large_revision(slot):
    return slot in NORA_REVISIONS or slot in MARCO_ART


_NORA_GROUPS = replace(_NORA_DATA, locale='data-shared', stories=0)
_NORA_SPEAKERS = replace(_NORA_DATA, locale='data-speakers')
_HASHIHIME_UI = tuple(replace(s, locale=s.locale + '-ui', stories=41) for s in SLOTS
                      if s.title == 'hashihime' and s.locale != 'base')
_HASHIHIME_LABELS = tuple(replace(s, locale=s.locale.removesuffix('-ui') + '-labels', stories=43)
                          for s in _HASHIHIME_UI)
_HASHIHIME_NAMES = tuple(replace(s, locale=s.locale.removesuffix('-labels') + '-names')
                         for s in _HASHIHIME_LABELS)
_MORGANA_UI = tuple(replace(s, locale=s.locale + '-ui', stories=s.stories + 1) for s in SLOTS
                    if s.title in ('morgana', 'requiem') and s.locale != 'base')
_MORGANA_WINDOW = tuple(replace(s, locale=s.locale.removesuffix('-ui') + '-window', stories=s.stories + 1)
                        for s in _MORGANA_UI)
_PATCH = next(s for s in SLOTS if s.title == 'marco' and s.locale == 'patch')
_MARCO_LOCAL = tuple(replace(_PATCH, locale='patch-local-' + lang)
                     for lang in ('ja', 'en', 'zh-CN', 'zh-TW', 'fr'))
# These variants are reserved for exports. Always compare against the
# original projection, including the original actor IDs for translated names.
REVISIONS = MappingProxyType({'local-' + s.variant: s for s in (*_HASHIHIME_NAMES, *_MORGANA_WINDOW)})
# Duplicate artwork without proven precedence stays outside this writer
# even when only the language archive is present. Ordinals are tied to the
# full stock digest and the unmodified ordered directory.
_SHARED = {
    'plain-morgana-zh-CN-window-v1': frozenset(range(69, 75)),
    'plain-requiem-zh-CN-window-v1': frozenset((
        104, 108, 170, 304, 305, 306, 308, 309, 310, 311, 334, 369, 372, 373, 374, 387, 388, 389, 390, 391)),
}

# Each base can be used with several language archives. An image shadowed
# in one language may be editable in another. Exclusions are record ordinals
# in the original directory, pinned by SHA-256 and verified before replay.
_BASE_TRACKS = {
    'local-plain-hashihime-base-en-v1': ('hashihime', ()),
    'local-plain-hashihime-base-zh-CN-v1': ('hashihime', ()),
    'local-plain-hashihime-base-zh-TW-v1': ('hashihime', ()),
    'local-plain-morgana-base-en-v1': ('morgana', ()),
    'local-plain-morgana-base-fr-v1': ('morgana', (1, 2, 52, 96, 119, 207, 222, 318, 319, 525)),
    'local-plain-morgana-base-it-v1': ('morgana', (1, 2, 52, 96, 119, 207, 222, 318, 319, 525)),
    'local-plain-morgana-base-ja-v1': ('morgana', ()),
    'local-plain-morgana-base-ko-v1': ('morgana', ()),
    'local-plain-morgana-base-pt-BR-v1': ('morgana', (316, 318, 319)),
    'local-plain-morgana-base-ru-v1': ('morgana', (522, 525)),
    'local-plain-morgana-base-zh-CN-v1': ('morgana', (122, 291, 292, 293, 294, 295, 313, 316)),
    'local-plain-requiem-base-en-v1': ('requiem', ()),
    'local-plain-requiem-base-fr-v1': ('requiem', (266, 267, 1328, 1338, 1339, 1340, 1341, 1342, 1343, 1344,
        1353, 1354, 1355, 1391)),
    'local-plain-requiem-base-ja-v1': ('requiem', ()),
    'local-plain-requiem-base-ko-v1': ('requiem', ()),
    'local-plain-requiem-base-zh-CN-v1': ('requiem', (144, 158, 183, 184, 185, 186, 242, 262, 263, 310, 1323,
        1324, 1325, 1326, 1327, 1328, 1329, 1330, 1331, 1332, 1333, 1334, 1335, 1336, 1337, 1338, 1339, 1340,
        1341, 1342, 1343, 1344, 1345, 1346, 1347, 1348, 1349, 1350, 1351, 1352, 1353, 1354, 1355, 1356, 1357,
        1358, 1359, 1360, 1361, 1362, 1363, 1364, 1365, 1366, 1367, 1368, 1369, 1370, 1371, 1372, 1373, 1374,
        1375, 1376, 1377, 1378, 1379, 1380, 1381, 1382, 1383, 1384, 1385, 1386, 1387, 1388, 1389, 1390, 1391,
        1392, 1393, 1394, 1395, 1396, 1397, 1398, 1399)),
}
_BASE_SLOTS = {s.title: s for s in SLOTS if s.locale == 'base'}
BASE_REVISIONS = MappingProxyType({key: _BASE_SLOTS[title] for key, (title, _) in _BASE_TRACKS.items()})


def revision_limit(slot, variant):
    if variant in BASE_REVISIONS:
        return min(2 * 1024**3, slot.size + 128 * 1024**2)
    return 256 * 1024**2


def excluded_ordinals(variant):
    if variant in BASE_REVISIONS:
        return _BASE_TRACKS[variant][1]
    return _SHARED.get(variant.removeprefix('local-'), ())


VARIANTS = MappingProxyType({**BASE_REVISIONS, **REVISIONS, **{s.variant: s for s in (
    *_MARCO_LOCAL, *NORA_REVISIONS, *MARCO_ART,
    *_MORGANA_WINDOW, *_MORGANA_UI, _MARCO_FRAMES, *_HASHIHIME_LABELS, *_HASHIHIME_NAMES,
    *SLOTS, *_KAG, _MARCO_UI, *_ART, *_MARCO_GROUPS, *_HASHIHIME_UI, _NORA_UI, _NORA_GROUPS, _NORA_SPEAKERS)}})
NOTICE = '5c9bf56e713f3e8df2fb865f085591d2ab44c9cf711baca4e5986b12af10f808'
LONG_NOTICE = '6aada26b4484a6707cf1ff641e86bcaa0d614d07715d5004556c999244340ec8'
MARKER = '34241c2bc1adac2197c2dcd9f12b302adf65b19c46f0ffe5f146df70f9ea3f57'
AUTHOR_NOTICES = frozenset((
    LONG_NOTICE,
    '0f912c561366f046dca2e6c10808ba055f27179e207c963633f15d4baea37c22',
    'bc6f2365d64a76e69c934013afe97f85a5005f1979b49f7c096be481ab5b1053',
    '3b31c09fb7cee117a5b999df338cf04b9f22c4c27ebbc8ec1806d204a1b27640',
))


def notice_digest(slot):
    if slot.title == 'natsusemi':
        return 'd44b5d74992574727df623c91850b388773b272b3c40a5669f52785efbca5061'
    return LONG_NOTICE if slot.title in ('marco', 'nora') else NOTICE


def opaque_movie(variant, name, raw):
    """Keep these exact large records outside every editable projection."""
    return (variant in ('plain-marco-others-v1', 'plain-marco-others-shared-v1', 'plain-marco-others-local-v1')
            and name.endswith('.wmv')
            and sha256(raw).hexdigest() in {
                '63d7d27942e87f4bbcf41d990407aad4bec1d4ad086d479b159fd6fbab5562e7',
                '5fa25868c11eb1b428a1bb6bb96b2f295b85f766ff68cbbf0d490aa506406d70',
            })


def index_field(tag, size):
    """Recognize extension framing only. Contents are opaque."""
    if tag in (b'Hxv4', b'sen:'):
        return size == (14 if tag == b'Hxv4' else 40)
    if tag in (b'hnfn', b'eliF', b'yuzu'):
        return not size % 2 and {b'hnfn': 20, b'eliF': 22, b'yuzu': 18}[tag] <= size <= 720
    return False


def require(ok):
    if not ok:
        raise GameAssetError('variant', 'Expected a verified ordinary locale archive or its checked native export')


def _morgana_text(name, slot):
    if name == morgana.morgana_window.PATH:
        return slot in _MORGANA_WINDOW
    return name == morgana.morgana_hint.PATH and (slot in _MORGANA_UI or slot in _MORGANA_WINDOW)


def _hashihime_text(name, slot):
    if slot in _HASHIHIME_LABELS or slot in _HASHIHIME_NAMES:
        return name in hashihime.hashihime_ui.TJS or name in hashihime.hashihime_labels.TJS
    return slot in _HASHIHIME_UI and name in hashihime.hashihime_ui.TJS


def projected(name, slot):
    if slot in (_MARCO_FRAMES, _MARCO_DATA_LOCAL):
        return name.lower().endswith('.amv') or projected(name, _MARCO_UI)
    if slot == _NORA_SPEAKERS:
        # Never infer a locale for the single-track Nora resource.
        return (name.endswith('.scn') and sha256(name.encode()).hexdigest() !=
                '8d6f519793ed254fc7819cfdffa1ee3813bf7db7cc79901933ef73ca038ca383')
    if _hashihime_text(name, slot) or _morgana_text(name, slot):
        return True
    if slot == _NORA_GROUPS or slot in _MARCO_GROUPS:
        return name.casefold().endswith('.pimg')
    if slot.title == 'maou':
        return (name.casefold().endswith(('.tlg', '.png')) and
                sha256(name.encode()).hexdigest() in _ART_NAMES[slot.locale])
    if slot in (_MARCO_UI, _NORA_UI, *_NORA_LOCAL) and name.endswith('.cur'):
        return True
    if slot.title in _POINTER:
        return (name.casefold().endswith(('.jpg', '.png', '.tlg')) or
                name.casefold().endswith('.ks') and sha256(name.encode()).hexdigest() in _TEXT_PATHS)
    if slot.title in ('marco', 'nora'):
        # Marco uses the updated scripts only. Nora stores its branches in data.
        return (slot.stories > 0 and name.endswith('.scn')
                or name.lower().endswith(('.png', '.jpg', '.tlg', '.pimg')))
    return name.lower().endswith(('.png', '.jpg', '.tlg')) or (
        slot.locale != 'base' and name.startswith('scenario/') and name.endswith('.ks'))


def validate_directory(records, slot, unknown):
    if slot.title in _POINTER:
        require(not unknown and len(records) == slot.count)
        skip = int(slot.title == 'natsusemi')
        if skip:
            require(not records[0].flags and sha256(records[0].raw).hexdigest() == notice_digest(slot))
        require(all(r.flags == 0x80000000 and r.original <= 4 * 1024**2
                    and tuple(c[0] for c in r.chunks) == (b'info', b'segm', b'adlr')
                    for r in records[skip:]))
        return
    require(not unknown and len(records) == slot.count and not records[0].flags
            and sha256(records[0].raw).hexdigest() == notice_digest(slot)
            and all(r.flags == 0x80000000 for r in records[1:]))
    require(all(r.original <= (8 if r.name.endswith('.ks') else 32) * 1024**2
                for r in records[1:] if projected(r.name, slot)))
    if slot.title == 'maou':
        selected = [r for r in records if projected(r.name, slot)]
        require(len(selected) == len(_ART_NAMES[slot.locale]) == len({r.name for r in selected}))
        require(all(r.flags and not r.unknown for r in selected))
    if slot.title in ('marco', 'nora'):
        for r in records[1:]:
            tags = tuple(c[0] for c in r.chunks)
            untimed = slot.path == 'data.xp3' and r is records[-1] and r.name.endswith('.ini')
            require(tags == (() if untimed else (b'time',)) + (b'adlr', b'segm', b'info'))
            require(len(r.segments) == 1 and r.segments[0].offset >= 950)


class _Stock:
    """Bounded view of the stock prefix with its original directory pointer."""
    def __init__(self, source, size, pointer=23):
        self.source, self.size, self.pos = source, size, 0
        self.pointer = pointer

    def seek(self, pos, whence=0):
        self.pos = (0, self.pos, self.size)[whence] + pos
        require(0 <= self.pos <= self.size)
        return self.pos

    def tell(self):
        return self.pos

    def read(self, n):
        pos = self.pos
        self.source.seek(pos)
        raw = self.source.read(min(n, self.size - pos))
        require(type(raw) is bytes and len(raw) <= n)
        self.pos += len(raw)
        lo, hi = max(pos, 11), min(self.pos, 19)
        if hi > lo:
            raw = raw[:lo-pos] + struct.pack('<Q', self.pointer)[lo-11:hi-11] + raw[hi-pos:]
        return raw


def reeditable(slot, variant):
    return (slot in (*_KAG, *_MARCO_LOCAL) or (slot is not None and (
        REVISIONS.get(variant) == slot or BASE_REVISIONS.get(variant) == slot))
        or (large_revision(slot) and slot.variant == variant))


def shared_keys(variant):
    return frozenset(f'member-{n:06d}' for n in excluded_ordinals(variant))


def verify_stock(codec, source, index, slot):
    """Check all base bytes. Reject a relocated, substituted or unverified record."""
    state = index.state
    require(state.size >= slot.size)
    revision = state.variant in REVISIONS or state.variant in BASE_REVISIONS
    if revision:
        # Undoing every replacement produces the exact original file again.
        # Its full digest and original directory must still match below.
        require(state.size <= revision_limit(slot, state.variant))
    if slot in _MARCO_LOCAL:
        require(state.size <= 256 * 1024**2)
    if large_revision(slot):
        require(state.size <= large_revision_limit(slot))
    original = _Stock(source, slot.size, _POINTER.get(slot.title, 23))
    digest = sha256()
    for block in codec._blocks(original, 0, slot.size):
        digest.update(block)
    require(digest.hexdigest() == slot.digest)
    if state.size == slot.size:
        require(state.signature.hex() == slot.signature)
        return
    base = codec._parse(original, variant=slot.variant)
    require(base.signature.hex() == slot.signature and len(base.blocks) == len(state.blocks))
    require(all(a.flag == b.flag and len(a.chunks) == len(b.chunks)
                for a, b in zip(base.blocks, state.blocks)))
    cursor = slot.size
    for ordinal, (old, new) in enumerate(zip(base.records, state.records, strict=True)):
        if new.raw == old.raw:
            continue
        if revision:
            require(ordinal not in excluded_ordinals(state.variant))
            require(tuple(c[0] for c in new.chunks) == tuple(c[0] for c in old.chunks))
            require(all(a[1][20:] == b[1][20:] for a, b in zip(new.chunks, old.chunks) if a[0] == b'info'))
        if slot.title in _POINTER:
            require(new.chunks[0][1][20:] == old.chunks[0][1][20:])
        if slot in _MARCO_LOCAL:
            require(ordinal != 2 and old.chunks[-1][1][20:] == new.chunks[-1][1][20:])
        if large_revision(slot):
            require(ordinal > 0 and old.chunks[-1][1][20:] == new.chunks[-1][1][20:])
        require(new.name == old.name and new.flags == old.flags and projected(old.name, slot)
                and tuple(c for c in new.chunks if c[0] == b'time') ==
                tuple(c for c in old.chunks if c[0] == b'time')
                and len(new.segments) == 1 and new.segments[0].method == 0
                and new.segments[0].offset == cursor
                and cursor + new.stored <= state.index_offset)
        cursor += new.stored
        raw = b''.join(codec._decoded_blocks(source, new))
        verify_edit(codec, original, base, old, raw, slot)
    require(cursor > slot.size and cursor == state.index_offset)
    for block in state.blocks:
        require(block.offset == cursor)
        cursor = block.end
    require(cursor == state.size)


# Each reviewed scenario/macro.ks has exactly one c declaration, which
# forwards mp.text to emb. Older slots and any other declaration keep the
# original text-only projection. Keys are (title, localized window slot).
_CENTERED_MACROS = {
    ('morgana', 'en-window'): '6100213a165a79145af5cf4bb6e807c64ecf066c325dfdb3fc878b8f0daf4b01',
    ('morgana', 'fr-window'): 'c7c23ac18a0d0ed9c0a3359a0b5e3b15fd8828cc69963b6f6a8b3f95164a31b1',
    ('morgana', 'it-window'): '4a2057c7c279b716895379e452e484f8c1c0255c8ef4a3905c90eee1cd833b99',
    ('morgana', 'ja-window'): 'bb8cfb6a9f502f10e03ef7feb1ebcc4dbf088907c80d82c843098abd0eca96cd',
    ('morgana', 'ko-window'): '7ecf409c0a5ec264bbfd2adae8309eb7410589006d1790310183909c945db22c',
    ('morgana', 'pt-BR-window'): 'bff350346ab852b75e3c773ca5a7508dc2ac226051614591dbaeffe9f2b57cff',
    ('morgana', 'ru-window'): '7b320c7d4f8d8c92df240bab79a8ab3809beb8b4ddd5d8199cab0953697dcf1d',
    ('morgana', 'zh-CN-window'): '4382900a69876e9fe1bfc81e7349c8672a05dc5757280942e47ab50923b00251',
    ('requiem', 'en-window'): 'c383c6afc1c270a8af6ca592f178f22859ce64109472ed7c391b85e805387662',
    ('requiem', 'fr-window'): '31c9406be1dad4685a484fa0e07e943ddf2723e70eb107bc179107506145edff',
    ('requiem', 'ja-window'): '87cf9fac6ba8c341d975462b121149a8c204aea5f8aa79c01a57ed73048af1c3',
    ('requiem', 'ko-window'): '1075accb9fe2122fdc933551eaa18f1feea013c755c77a21c6feb4295df279fa',
    ('requiem', 'zh-CN-window'): '39e434c9755ead5b4b57cbc32ed7fa28e187f05039e2ea2b582759b990fe1d89',
}
# Pins the complete Chinese editions, including the reviewed window title
# handler and history macro. Other locales retain their original projection.
_ZH_DISPLAY = {
    'morgana': 'f7270c467dc7814a946c0dc0e000d7826f4ff747ab85a541d2c2d9dd9720cb17',
    'requiem': '297cdd16c7318343878036277a54d49e27299ee26c7bcf180a30aa441d6e6e41',
}

# These locale archives also use indented titles and formatted history rows.
_DISPLAY = {
    ('morgana', 'en-window'): 'b6948f50afa351e2d48c721f234fafef021bfa0f5ea5ba670a8ebe4cb2639691',
    ('morgana', 'fr-window'): '61fcf864bab560ab349e747d26d87ece751b9ffe5408a742ae8d980b6401a976',
    ('morgana', 'it-window'): '615b33c2da2f177058a77f119f38e81bb14180e7187c2cba84438822c98e1fba',
    ('morgana', 'ja-window'): '6d3148d82c6f5df45825a0fa3d4992effc27a63f2e4a0a0f1a4773a0b7b08a79',
    ('morgana', 'ko-window'): 'ddb50db70185996f0074aa8e9e108b006eaacf74b5bf17773a986efb13197f14',
    ('morgana', 'pt-BR-window'): '3f303a6f6cff3be4d9a04e69d208e549b6678b82d63150909985e9fb1a6442af',
    ('morgana', 'ru-window'): '1846e8b49d69531430ea437d7cdd472ab7aa95835e2ef95768678aa3145d4e16',
    ('requiem', 'en-window'): 'feed2031c749b3ec7bc51e00c5e4eec47c0f7223c37c4f5a504c98b1db7ea341',
    ('requiem', 'fr-window'): 'c96d49052aaf468d6c0c4c59c6aacc3d4d64ae99b36da9b132b70670a05898a1',
    ('requiem', 'ja-window'): '6c8d3116c096fdf3fb5945622562ddbbc9fb20841c9a294db37bd2b41216a28d',
    ('requiem', 'ko-window'): '2b4a2b8ea805030e6a75f1d7676a622acb3c56672921444867b60185c0ac0825',
}


# In these stock window editions the non-editable conductor forwards the
# label and page separately. MainWindow stores the page in bookMarkNames,
# which saveload.ks draws in the slot. Keep earlier dialects on other data.
_BOOKMARK_CONDUCTORS = frozenset((
    '567732e4fec66a728631bcf85cdde226b42ccec01ba47548a682ec78295dd5ab',
    '824f1f2a868e63afe41625e69cad4a552de5ab9cda5b86d49b916fa79412ada1',
    'd909d046d55e9347d0031184227f5baeffaf042b594ff277178cda019103af0e',
))


def _bookmark_source(codec, source, state):
    matches = [r for r in state.records if r.name == 'system/Conductor.tjs']
    if len(matches) != 1 or not 0 < matches[0].original <= 32768:
        return False
    data = b''.join(codec._decoded_blocks(source, matches[0]))
    return sha256(data).hexdigest() in _BOOKMARK_CONDUCTORS


def _source_nameplates(codec, source, state, slot):
    # Rebuilt XP3s retain the verified stock prefix. Never use a translated
    # name as the actor ID when reading a previously exported archive.
    if state.size != slot.size:
        source = _Stock(source, slot.size)
        state = codec._parse(source, variant=slot.variant)
    require(state.signature.hex() == slot.signature)
    records = [r for r in state.records if projected(r.name, slot)
               and r.name.endswith('.ks') and r.name not in (
                   'scenario/load.ks', 'scenario/macro.ks', hashihime.hashihime_ui.SAVE)]
    require(len(records) == 36 and all(0 < r.original <= hashihime._MAX_BYTES for r in records)
            and sum(r.original for r in records) <= 32 * 1024**2)
    try:
        return {r.name: hashihime_names.source_config(b''.join(codec._decoded_blocks(source, r)))
                for r in records}
    except FormatError as error:
        raise GameAssetError('document_integrity', 'Invalid Hashihime display names') from error


def language_config(codec, source, state, slot, locale=None):
    if slot.title in ('marco', 'nora'):
        from . import marco, nora
        require(slot.stories > 0)
        if slot in _MARCO_LOCAL:
            require(locale == slot.locale.removeprefix('patch-local-'))
        if slot in _NORA_LOCAL:
            require(locale == slot.locale.removeprefix('data-ui-local-'))
        return (marco if slot.title == 'marco' else nora).config(locale)
    if slot.title == 'hashihime':
        config = {'variant': hashihime.VARIANT, 'encoding': 'utf-16-le'}
        if slot in _HASHIHIME_LABELS or slot in _HASHIHIME_NAMES:
            config['dialect'] = hashihime.LABELS
        if slot in _HASHIHIME_NAMES:
            config['nameplates'] = _source_nameplates(codec, source, state, slot)
        return config
    if slot in _MORGANA_WINDOW and state.size != slot.size:
        # A translated label is not evidence of an actor or a new dialect.
        source = _Stock(source, slot.size)
        state = codec._parse(source, variant=slot.variant)
        require(state.signature.hex() == slot.signature)
    macro = [r for r in state.records if r.name == 'scenario/macro.ks']
    require(len(macro) == 1 and macro[0].original <= 8 * 1024**2)
    raw = b''.join(codec._decoded_blocks(source, macro[0]))
    settings = {'variant': morgana.VARIANT, 'encoding': 'utf-16-le', 'speakers': morgana.speaker_ids(raw)}
    if slot in _MORGANA_WINDOW and _CENTERED_MACROS.get((slot.title, slot.locale)) == sha256(raw).hexdigest():
        settings['dialect'] = morgana.CAPTIONS
        if slot.locale == 'zh-CN-window' and _ZH_DISPLAY.get(slot.title) == slot.digest:
            settings['dialect'] = morgana.ZH_DISPLAY
        elif _DISPLAY.get((slot.title, slot.locale)) == slot.digest:
            settings['dialect'] = morgana.DISPLAY
        if settings['dialect'] in (morgana.ZH_DISPLAY, morgana.DISPLAY) and _bookmark_source(codec, source, state):
            settings['dialect'] = morgana.ZH_BOOKMARKS if slot.locale == 'zh-CN-window' else morgana.BOOKMARKS
    return settings


def verify_edit(codec, source, state, record, raw, slot):
    """Accept only native edits that preserve image geometry or script structure."""
    from .seven_days_jpeg import layout
    from scriptneko.sdk import decode_png_rgba, parse_png_chunks
    from . import tlg5
    require(projected(record.name, slot) and 0 < len(raw) <= 32 * 1024**2)
    old = b''.join(codec._decoded_blocks(source, record))
    name = record.name.lower()
    if slot in MARCO_ART:
        require(old != raw)
        # Two different PNGs have the same relative name in patch and
        # evimage. Neither can be selected by a normal restored plan.
        if slot.path == 'evimage.xp3':
            require(record.name != state.records[394].name)
        if slot == _MARCO_DATA_LOCAL:
            if name.endswith('.amv'):
                from . import marco_ajpm
                require(marco_ajpm.verify_edit(old, raw))
                return
            slot = _MARCO_UI
    if slot in NORA_REVISIONS:
        require(old != raw)
        if slot in _NORA_LOCAL:
            if name.endswith('.scn'):
                from . import nora_revision
                try:
                    nora_revision.verify(record.name, old, raw, slot.locale.removeprefix('data-ui-local-'))
                except FormatError as error:
                    raise GameAssetError('document_integrity', 'Invalid revised Nora dialogue') from error
                return
            slot = _NORA_UI
    if slot in _MARCO_LOCAL:
        require(record.name != state.records[2].name)
        if name.endswith('.scn'):
            try:
                codec._verify_marco_revision(old, raw, slot.locale.removeprefix('patch-local-'))
            except FormatError as error:
                raise GameAssetError('document_integrity', 'Invalid revised SCN') from error
            return
    if slot == _MARCO_FRAMES:
        if name.endswith('.amv'):
            from . import marco_ajpm
            marco_ajpm.verify_edit(old, raw)
            return
        slot = _MARCO_UI
    if slot.title in _POINTER:
        if name.endswith('.ks'):
            from . import kag_unicode
            dialect = _TEXT_PATHS[sha256(record.name.encode()).hexdigest()]
            cfg = {'variant': kag_unicode.VARIANT, 'dialect': dialect}
            try:
                before, after = (kag_unicode.parse(data, cfg) for data in (old, raw))
                require(len(before.units) == len(after.units))
                edits = {a.key: b.source for a, b in zip(before.units, after.units) if a.source != b.source}
                expected = kag_unicode.render(before, edits, cfg)
                if expected != raw and slot.title == 'natsusemi' and dialect == 'roles':
                    # Authorize a separate, explicit ruby/title edit only by
                    # replaying its typed values on the verified dialogue.
                    from . import kag_attributes
                    settings = kag_attributes.config()
                    attrs = kag_attributes.parse(expected, settings)
                    modified = kag_attributes.parse(raw, settings)
                    require(attrs.state.fields == modified.state.fields)
                    values = {u.key: u.source for u in modified.units}
                    expected = kag_attributes.render(attrs, values, settings)
                require(expected == raw)
            except FormatError as error:
                raise GameAssetError('document_integrity', 'Invalid KAG edit') from error
        elif name.endswith('.tlg'):
            from . import natsu_tlg
            natsu_tlg.verify_edit(old, raw)
        elif name.endswith('.jpg'):
            require(layout(old, kag=True) == layout(raw, kag=True))
        elif name.endswith('.png'):
            require(parse_png_chunks(old)[:2] == parse_png_chunks(raw)[:2] and not parse_png_chunks(raw)[4])
            decode_png_rgba(raw)
        else:
            require(False)
        return
    if name.endswith('.scn') and slot.title in ('marco', 'nora'):
        from . import marco, nora, nora_single
        impl = marco if slot.title == 'marco' else nora
        try:
            if slot == _NORA_SPEAKERS:
                from . import nora_speakers
                nora_speakers.verify_edit(old, raw)
                return
            if slot.title == 'nora' and nora_single.is_stock(old):
                nora_single.verify_edit(old, raw)
                return
            if slot.title == 'marco' and slot.locale == 'patch':
                from . import marco_fr
                if marco_fr.replay(old, raw):
                    return
            for language in impl.languages(old):
                settings = impl.config(language)
                before, after = impl.parse(old, settings), impl.parse(raw, settings)
                if [(u.key, u.speaker) for u in before.units] != [(u.key, u.speaker) for u in after.units]:
                    continue
                changes = {a.key: b.source for a, b in zip(before.units, after.units) if a.source != b.source}
                if changes and impl.render(before, changes, settings) == raw:
                    return
                if slot.title == 'marco' and slot.locale == 'patch' and language == 'ja':
                    from . import marco_ruby
                    if marco_ruby.replay(old, raw):
                        return
            if slot.title == 'marco' and slot.locale == 'patch' and old != raw:
                # The final PNG pair review starts from stock. Earlier edits
                # to shared strings can allocate slots in a different order
                # than a single render. Replay the entire pool and all
                # reference paths against one original track at a time.
                for language in impl.languages(old):
                    try:
                        codec._verify_marco_revision(old, raw, language)
                    except FormatError:
                        continue
                    return
        except FormatError as error:
            raise GameAssetError('document_integrity', 'Invalid SCN edit') from error
        require(False)
    elif name.endswith('.ks') or _hashihime_text(record.name, slot) or _morgana_text(record.name, slot):
        impl = hashihime if slot.title == 'hashihime' else morgana
        plate = impl is morgana and record.name == morgana.morgana_names.PATH
        require(len(raw) <= 8 * 1024**2 and (plate or impl.candidate(record.name, old)))
        try:
            if slot in _HASHIHIME_NAMES:
                config = (hashihime_names.source_config(old)
                          if name.endswith('.ks') and record.name != hashihime.hashihime_ui.SAVE
                          else hashihime._CONFIG_LABELS)
            else:
                config = language_config(codec, source, state, slot)
            if plate:
                require(slot in _MORGANA_WINDOW and config.get('dialect') in morgana._BOOKMARK_DIALECTS)
                config = dict(config, dialect=morgana.morgana_names.DIALECT)
            before, after = impl.parse(old, config), impl.parse(raw, config)
            # Empty translations can remove a visible span. Only a byte-exact
            # replay of the original renderer can establish that this was safe.
            actual = {u.key: u.source for u in after.units}
            targets = {u.key: actual.get(u.key, '') for u in before.units}
            require(impl.render(before, targets, config) == raw)
        except FormatError as error:
            raise GameAssetError('document_integrity', 'Invalid locale script edit') from error
    elif name.endswith('.cur') and slot == _MARCO_UI:
        from . import marco_ui
        marco_ui.verify_cursor(old, raw)
    elif name.endswith('.cur') and slot == _NORA_UI:
        from . import nora_ui
        nora_ui.verify_cursor(old, raw)
    elif name.endswith('.pimg') and (slot == _NORA_GROUPS or slot in _MARCO_GROUPS):
        from . import marco_shared
        marco_shared.verify_edit(old, raw)
    elif name.endswith('.pimg') and slot.title in ('marco', 'nora'):
        from . import pimg_layers
        pimg_layers.verify_edit(old, raw)
    elif name.endswith('.jpg'):
        if slot == _MARCO_UI:
            from . import marco_ui, nora_atlas
            if marco_ui.stock_thumb(old):
                marco_ui.verify_thumb(old, raw)
                return
            if nora_atlas.is_stock(old):
                nora_atlas.verify_edit(old, raw)
                return
        if slot.title == 'nora' and slot.locale in ('data', 'data-ui'):
            from . import nora_atlas
            nora_atlas.verify_edit(old, raw)
            return
        if slot.title in ('marco', 'nora'):
            require(layout(old, marco=True) == layout(raw, marco=True))
            return
        a, b = (layout(data)[0] for data in (old, raw))
        require((a.width, a.height) == (b.width, b.height))
    elif name.endswith('.png'):
        before, after = parse_png_chunks(old), parse_png_chunks(raw)
        # Some localized PNGs include opaque producer data after IEND.
        # Only the pinned stock suffix can survive an image replacement.
        require(before[:2] == after[:2] and before[4] == after[4])
        decode_png_rgba(raw)
    elif name.endswith('.tlg'):
        if slot in _MORGANA_WINDOW and slot.title == 'morgana':
            from . import morgana_additive
            if morgana_additive.approved(slot, record.name, old):
                morgana_additive.verify_edit(old, raw)
                return
        if slot.title == 'marco' and slot.path == 'fgimage.xp3':
            from . import marco_tlg
            if marco_tlg.candidate(old):
                marco_tlg.verify_edit(old, raw)
                return
        if slot.title == 'nora':
            from . import nora_tlg
            if old.startswith(nora_tlg.HEADER, 15 if old.startswith(tlg5.WRAPPED) else 0):
                nora_tlg.verify_edit(old, raw)
                return
        if slot.title == 'maou' and slot.locale == 'evimage':
            a, b = (tlg5.decode(data, opaque=True) for data in (old, raw))
            require((a.width, a.height) == (b.width, b.height))
            return
        additive = old.startswith(tlg5.WRAPPED) and old.endswith(tlg5.ADDALPHA)
        a, b = (tlg5.decode(data, additive=additive) for data in (old, raw))
        require((a.width, a.height, a.channels, a.wrapped) == (b.width, b.height, b.channels, b.wrapped))
    else:
        require(False)
