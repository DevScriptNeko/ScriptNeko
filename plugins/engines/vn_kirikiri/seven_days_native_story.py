# SPDX-License-Identifier: GPL-3.0-only
"""Seven Days Steam. Reuse verified package witnesses on raw dialogue members.

Keep native choice identities, renderer code and ruby attributes immutable.
The stock directory is checked by the importer. Each record additionally
binds every command, line ending and non-editable byte on each reparse.
"""
from dataclasses import replace
from itertools import accumulate
import re

from scriptneko.sdk import FormatError, Unit

from . import seven_days_boundary_literals as boundary
from . import seven_days_japanese_matched_controls as matched
from . import seven_days_linked_japanese as links
from . import seven_days_static_literals as static
from .scenario import MAX_BYTES, MAX_UNITS
from .seven_days import Span, literal
from .seven_days_guarded_lines import EXPRESSION_PATTERN, available_guard_lines
from .seven_days_japanese_empty_ruby import CONFIG as EMPTY, SevenDaysJapaneseEmptyRuby
from .seven_days_japanese_paired_display import CONFIG as DISPLAY, SevenDaysJapanesePairedDisplay
from .seven_days_japanese_ruby_context import ANCHOR_CONFIG, SevenDaysJapaneseRubyContextExactAnchors
from .seven_days_matched_controls import outer_language_branches
from .seven_days_violet_guard import CONFIG as ENGLISH, SevenDaysVoicedGameplayLines

# Guard layout -> package witness ID, Japanese base, immutable EN/JA projections.
_LAYOUTS = {
    '051a0bd53da3629870df830ef0c2ac4a20449cdb00f71e02e5b0792872d37bf4': (
        '6d928e70f28b5923328fc4b62fa6ace66233662433ebe582cc781478581cad9f', 'ruby',
        '1e5ecdd89f7dcd7ab44680b18272b93a8460521c5eb256816ef649025f5293ab',
        'cc204a669540b712458af6fc8677cd3216659629cb7ec27afce590e8c495427b',
    ),
    '0df4f19754c77c37d901f00ad5a7d161880eea9332f6c6b16cbb54ae3b6b5d14': (
        'e20e45fbdc0de8a17c3abd1cb43f2f42d0fccf51ce85867e4b5d6e83e7a10bad', 'ruby',
        '71d572a1e067348f8053027d479dc0d1be71bbc72aa0ebdea98486da7f173fa7',
        '0ec3015bd56e713819ef52bded58e5e1d4a2bdc9b9313bb83ebd8d76cd6fb2d5',
    ),
    '1cec4ffd64f5b3d3d8392b5eea98be84272cb28a5c8088669e4cd242b7a7d751': (
        '8de35367a89bc36dea3127be911a73639c0d6dbbc4c7cb2659ccf633336a8e27', 'display',
        'f7200aad3c21cbe0720e391eaa3043a9d725e66ad656bf648fd37f296490209f',
        '668343300757db6f2c7f7c2a401f585432c79b56000a24628696990d264c765b',
    ),
    '1e31e0153e6dc0c41a57242267b928bd7569dffd233abd17e373bc0adac7042f': (
        '9ad09f1f863f19b30ffecb32cf654dffa53daf4a5c45c80999058f2b32e551d0', 'ruby',
        '4c8165dd2f0224d92a1faa644f60d0242d182b3e2f65a848dd35678ef717fb59',
        '33875cfdaa44ce8c240367816a044bd4cc11f07b65aabe3b1d8ccdeffc9521bd',
    ),
    '1e3e24e2435e770766ceb58ca9330b030fe92afb2608ac3b56648bdedeab1cbe': (
        '49e72e4d0c5b305ce4b52a24ca8b4613d36b453204a7c752cd20c39a5e6a86c0', 'ruby',
        'fd1c6b94e373afc49df469bd2e3b9d43c3e3df30570f3e2157fffb15b0cf5394',
        '5437944c0db2eee5e3284934ef7ea62009d066eee0001e714fd8ec44cdbb3453',
    ),
    '1f26d3bbf7347da5ea8a4bedb90ee7528ede9af4a8bfd0eca57fa390488ee713': (
        'a5b844edf2a66ce1c0523232147deb9eb8ec1e9d200fc73deb45be2c3443d73c', 'ruby',
        '8240d887c70c5521abe444c117677e25c6eec0148ef25ec7958a80e6fe88888e',
        '3646bc1b12d65d900c8d11d37e3403e512e16432811ccb6f45c2cd4ac3f49864',
    ),
    '2a07d3e4493eb5e2f2ed37302b18db119f3a70a9bf2133aa7f6b490d150cea7a': (
        '196a7391383746920f3b8e37e58043f8ab96536321d96df967e14af714e5e6c0', 'ruby',
        '178de3d10f5dea1c055987dc9bfc93a6923f207b4e001feae1c0e4957bc4cd4e',
        'cf799fc7e09df7ff1ab20766d08ab61c9f70f301c2a019e550c443fa68234176',
    ),
    '2de8658d08f855274841d22a21aa78d9358fe48693a69f467cb2a99e90dbb0a3': (
        '207d2fb9de99285d35749b602aeeec7c8a9b98f8551e170f60c4ee8f4fc0eaed', 'ruby',
        '5c181f46e1becc08e6a2e6b9679c6a57f31a412d1a0cd28e875ca9e29a71b767',
        '1e7755b251d9beee5598ea8112cc73b2483bbccd16380aedb9a97244a5a43d01',
    ),
    '2e7f668d89e92775bcc5fa9aaf711c0998319dea43bdb8707ca086c9188559e0': (
        '34981ef3aa13208880ba430cd721f6a7c942dd2e37b7835bb9f34a2a36dd8c56', 'ruby',
        'f8c786b716f6814c6beab6a367ec9d07f790992e9f8f316ea08545ad8f2cc1a4',
        '8f05ebbc2ffc220f9c416752cad85f4881237ce1451bb5eb109c163dc83c6b6b',
    ),
    '2fec537e8623adebc6d1ea102c55f60ed9ca5bc0a63627bef2c6e461cdb42efe': (
        '63f56490a54087ea298430939961cfed65e0c9c832dcb4d09552d00dfa7c79a4', 'ruby',
        'ea2e0d41407bcfc31140d93172e1c090541f9f1a547abee4c7f3f9f69a64417d',
        'b86aacd8a97c532fe920108d3e6d91dadb4a107947e3caaf11ac1ce5ec9ba19b',
    ),
    '2fefa1ac5d7bae1cf28d67a9eb4371574ebd4ab4417783a834d41405c44bded5': (
        '8565fab21a5ea32d9bdf39b93aaf2dae8c8c2cbab1ad7af6c00ce25451ed21d1', 'display',
        '5ef83fb748a329c4752a20104f1ecbaea0e1e0a891df502521cfc47227975b33',
        'ad13f9baab342a541baa006930c5b8d9e90b7a0e0ec0bcd880bc0a260c0b90d1',
    ),
    '404d383a47e1ff29518b2ff36307be074fdf1258b600c601381048ba0678e358': (
        'dda7f849121cb6da621c2c2d9d1f638cab356a4556370953bd4d9b4138aa4ea0', 'ruby',
        'ead7904655f78f81315c032ca591f08d6b3a1555239797c9084437068589c3c2',
        'eff39d5d84e7ccca2b51757a5a08d008cc0018b30f505893932d16d4eac02143',
    ),
    '47a85a050d245354ee6c63692723f6efe2dccc366af4a1c6f15463e14041ce37': (
        '8e88f586abe75aa940d8ed2e78366374923680b7dc947482d22d225f7d96868e', 'ruby',
        'bce38c85b85cbc1f9db0618f16e03b300f29f08acd80899a808692941a24124e',
        '5f2ffc6e5c64cf29752ea8b88abb1494aea82014be2eed6e8a42f0e4518ecfa3',
    ),
    '53bb274989bd84ebf1d26a6ae1153aaf126f2c7581acaba4dfaf2f42251f2739': (
        '1738f99ca17c451aa8a3b4628607c61a04e370a572ce45e790588c0cde64654e', 'display',
        'c37ad981d34bec710d599e4744fc5e2953e4c1c713eb08b0027caf4710dc0544',
        '8909e7adc3af76080029659f7ff288173ff671536fdce2909ef4b43373e4eab8',
    ),
    '5b888c9289e81c3a5a82395bb8691f90bc9e3bd64504bbf9696425f5e48ccf78': (
        '72c4a88d25f6ce689674b15e6e85c15d27bd7a47352e74887839323d84e0b999', 'ruby',
        'e286fb1a94c4c8dc543193633cdefe8329bb5998275e8adb529896e14fedeb5a',
        '7eb0c0f384eb2c069504f09a3127f7de4d8a1be13ba74f97ff7af853c118ce04',
    ),
    '622914d61451310d3822f9c00ce038932b5c39082d16e414721c79d33101b4fd': (
        '20fe6d415f63b3750fce922614b00ad2b0afdb5ee101fba3de36cd565333920d', 'ruby',
        '0b355ddb0b14d0f9732e06c6f629e68d0dd29de3b84460f9e594c62286149618',
        '79071d4974b2363c1ed5c43bf1ccb78de176a1a4fd51258b9f91336a9f6b04b6',
    ),
    '73df9841e0c16f5f726a5f10885532804a37ef445621f38b0a9a0a99875aa1a5': (
        'cf21681fba60b64de9cf3db34c228f3e5fe8be46c8181694a76ae1952841125f', 'display',
        '78f1ad19cfad9f658ad4e2a45694ef8fbcaf5bd2fb2921b35dffcdfa4e37a93f',
        'a3edfc78aefa27015883f87a5e63eea32d8ac32cc6cb81f4191e50ee949b1160',
    ),
    '74fa32382020100143d73024b422483885a7ac23314a24994e0af2664334cd59': (
        'd651882a88691a0559f81a2ca8d872ed52cf21ff803efb39d153c37283d4376d', 'ruby',
        '45ae635156991db8c53063ccc2ba5dcd30ec2976449f4cde5ea1e0f5d718b00c',
        '8882bdba232588b91e344974a6537508a8194b912125b76b27ffa21fc2875df8',
    ),
    '770d413d1c68a703f95db40d12c45e610cfd25288598ecfc12deb55689799642': (
        'a2e494d98eb2bf87ce984944e726d3c5a3fed022afe894e943f736463d062c14', 'ruby',
        '71da54d8c04dc9ec3a2551a6dc58ea73295bf6e89aad5e061a84eec75a5a3f91',
        'daa90b73f3bacd58c338b3536ed5e2b7e0d8e6257c44128eb3a85455d02eaa80',
    ),
    '784d29e7629031a320770e8e1c8732dedc39f94b59bd67a86e2479f3f4b66f95': (
        'cb94b917b93475d413662f0075505fab27799f8dd91fd572db814f7b5e402041', 'ruby',
        '47be9f0598991ed559a0795d600f8a138922412950f8018f01fb301ee744a2d8',
        '484c7a2fbfb0d1010d9db92fb06cdee00694b434f93ba0c5f1b7226fcba70ed3',
    ),
    '7a68e9363ecd8090b1350d6ea92c70a2c2d2c9bd1339923de43d86eb1eb6a674': (
        'd369724c3f73f7023b8b835a38ea897d6e9ba3d3b4cfc1c57d9bc773204656a7', 'display',
        '2a6db315f057aeccc2d1ce69b3008b88835e67aab2cfd0c13c9d55d06760cf72',
        '70c9a8d4a3ea6d1fab76441ff61e79c3b6c20759d64ef245fd2d305cc25fbde2',
    ),
    '7df27044d4666d42453425e954375d52106d50f08d15a586e779ccb94d5e7f70': (
        '185cf963a5e3cf9c71419787ae1e2acb1ab224545438a80d4e48e905ae9be2aa', 'display',
        'e88ee5e396cad49ced85e694160d3cddb0c5e651918073186f87f960e2e84612',
        '0a7368996daf11b2dd45d5cfd1c104b906dd3578cb592440f288dd1e8ae25c62',
    ),
    '89541f1c71c92dd9f41068ebb1ab927f11be8e938907b3625e16c4b3a2ce1026': (
        '6ed34bb3fcbb688f83514b58423a0cf8ab300f27dd0b61fab6d8ad92995192bf', 'display',
        'edd4452cd04ba5f4a2fa3dd068c265081d56d4d078abcecb14495f047d45b895',
        'f8422e0f2a05071a3af2493fa3d899f3e0a113cf4197fc547b9e71d4b0d3b8c2',
    ),
    '8a292d9353350e1c20378bec296d3f38e1408f143b2c566c720bd2cc77cc75e6': (
        '1bff77643c93fe506a17aa7946d4855134dd1585ad333a9b0036c40d96eb0787', 'ruby',
        'f76f9e76d8539309f35053809b70d75c363901497042b72c331d9d4e17fc979f',
        '013a101bb4aeb80df820accc6cc434a4f0b2c010bd255a2e5f2803ef4f85484d',
    ),
    '923d0d68186a0f520de75be502026dca011eaea0f075342a79cf22e845b7b40e': (
        'e919273364bb205f4f3ac165ac1510bfce636546a6f538cd74a7652cd9990082', 'ruby',
        '539faf2ffd2349765b4d7287bb5792dc65de7fd6a465b013d3bf43b77c33c24d',
        'c4e33bb6815436ed33e675cb81292e354c8c766c938e3474de0f4b5906389511',
    ),
    '99b4aca38cae1155a220b66b114ea618d96ddec8d80a658772802aabc573f42f': (
        '9fd54cdbc9671226a175923d1274faa3d2728587b0f32be5b2aa7a44709a7962', 'ruby',
        'd824c1dec0b6fbc68570e5e2df038c986de830e7e783cfde3fb30aa5d3ceabe1',
        '2350bf3ab8b1e8b026523aada928602abbbf3fa6974aee259a6357d923280c85',
    ),
    'a44cedee281fa67acb29cf2176d305992cd9c0e9b1e2ff6802eba6cb5d56a426': (
        '18e4907c8a6252bf0d7377f37b12a5d39fdf2d55792c3fc4d4ec1d5ed59718ea', 'empty',
        '55f4db3a9bc76c4cf5b8e40a3f88cbea51b6e40308ad3df24e4b545508822ff2',
        '7298cef4886ddb02840b9f19dda953cd58f63287d2a0404894bb298db5d2be14',
    ),
    'b3febf71f6468e6153aa1d982f857ca621691e775dc4dc5233d7aa9175fe4dd7': (
        'f22f2f83f21d69d4c749c3f80fa49e428dac63ef370ed89ac95051b0e3fe9c88', 'ruby',
        '8eab07b3521a92b4a252ea9be2ce9286a25b6ef1158e6454efb99a84982503c5',
        'd5a82ff4d877899d7a1b6f1f06e13f68d31ebab87f79b15069416ef203e6279c',
    ),
    'b7fdfa779f81de8e8b73a2c9599aa591aa37e0b720cbbef278aafb0791bc002f': (
        'c58c94ff234051508425228e5e221fad24586dad1f76f5e56c79cf95d7b4c086', 'ruby',
        '30ea420fd1ad40fc6b793b66ebd3e0e2e585c266be3f541c8a17bf2c27118f70',
        'f9e48c9180d1c836efa902864a34a1433cac4af2c1d30d969fea6751ef65157c',
    ),
    'cf6861d57292ee5176e6d9c355014647cfac5e9a7abbe42ffcfc4f29da3d3621': (
        'b32f72031503aabbc051ff6f7c6a4d77a5a8027e97860202505830e2a9f90c22', 'ruby',
        '1b6352154d38f06de68d4204ab05068b53973c60f5dc88139be13ffee60205dd',
        '6644379839f3f6583aeb5855d2a2d7a02c6dc38ee443aa8f2c785b1a23c02427',
    ),
    'd9b808ad8cbc663c3b47b20240afb4c6dc773b608c5942c8f76d7237edc0b2c4': (
        'a418debf4ab3b53dd3063e587b0a241af8f61dfdb03ce359b00a2a20052d07a8', 'ruby',
        'd3991f80a1b123a147daedcd5e0a5655162a0a6a8438d964eccd7b8bc165ec6f',
        '9bd910d14f6a37facbc5f0080c3567985ba3ab11231d7e6b02444d2ca7e12b4e',
    ),
    'da1cdc2d0cecce1436deb84e2868be4271cff238ff0e0e993f8f901afbbf2758': (
        '517307b0f20854d842eb1805f5b8ebcbb62f2bd46600fed22ea8e8286f02d22f', 'ruby',
        '4ffbb239bde122fce0434e4877f42cc7a1bf7a72e41cda578eb955947b03cfa4',
        'f4bb4323cf9fd057c50f926f7bfeee4caadbfd88a6522409856789dabc6a8e1c',
    ),
    'e531158fc54a00904539cb1d4b6e9eee36d513881ed2858acb9b5a4af437f53b': (
        'dfd3962769146405331387922f114cfd0208d3d793c634915bad12d3a6da20e0', 'display',
        '3f68906831fde29f84bb5c381ae1f88e66d66d9b93ea7bb70ba52963f6cbbc48',
        '86f9002921bd5795e8a75907b3a375f63c28a85855ea48e08118c7d5d5031a90',
    ),
    'ea99f42bbff1b4edf1f42dc76c4efd539b6b36999e410e18af095a2a3c990b0f': (
        '2d8fe9aa6e48ee283d6347678225b334254000feaaf8138fad3f7a9680613ea9', 'display',
        '2e4ed954a60601686c4e0ce84606024be44ea54d30e6b36a70c817c4c9f44c64',
        '9866d55f74935f371caf39708ed6d2c47ba945f491e2035ddb1e9ce83965b3a4',
    ),
    'ef2a5b44f26f3ca50218d707ddec27b0bc701633dcd2121344bfe9f090dff216': (
        '65fc5cf009400e17b52a8003155ad15a218ed92aba0a82e1890a9be544ae5752', 'display',
        'c1946cf9b47c5a297353d34b6a9c52d9f3c1ef7233a83a4e65b154b642ea0f5b',
        '4211c65fea2171298ec66270922db335f3121f9e74c9743b666cd58c519a0d47',
    ),
    'f40e7e36352279463cf56448e02c96cb98ffff207729c826005c93fe4f8f673e': (
        '17f364ece385aa6ee19d191b056fa709dde3b30d91ac1b23fc633fdd0bcd7fa1', 'ruby',
        '543b9d350081f09f7d121f9718c9b7b97bdab13cd6c4d8e544539e575947f742',
        'deadb1a3f11684f3372811d7cd1d0b55f48da530efdc34ec2cb5ab80201a7fb4',
    ),
    'f413a20a10e8b1809fc569b71f8026cc26ff5415d130a4a45c1a6ff0f2c08fbf': (
        'be9291a9cf1453b5b2fa5e6812df73b6e6199f82723854e19baf5cd840f08366', 'display',
        'b19541f5649470f6775e55360417b5b81113c18dd5ec8b92ff131bf7ffc81ef2',
        '265e4ca802e17db6b7311296af3631e36a05b8f2e3fdf1cffff79eee515c5351',
    ),
    'fff177ea2edc74e7dc08bd15ff20088519e833bd6f7da4621161dbfa06409133': (
        'e9429085951771edd07bf747faec21b98d8a8bf7e41f731dc28dc6dfe063c54e', 'ruby',
        'e627a86141d4a876e961db853f397f5ae2d98f2036db547e7e9b3f19b7dc8cf7',
        '9de8d1a6d4003568b7e1d6f3beaafa3049ca74e756a69307135187ca4f98f062',
    ),
}
_STATIC = {boundary.signature(path): layout['blocks'] for path, layout in static.MATERIAL.items()}
_BASES = {
    'display': (SevenDaysJapanesePairedDisplay, DISPLAY),
    'ruby': (SevenDaysJapaneseRubyContextExactAnchors, ANCHOR_CONFIG),
    'empty': (SevenDaysJapaneseEmptyRuby, EMPTY),
}


def _extra(lines, guards, story):
    for before, sep, last, expected in _STATIC.get(story, ()):
        if before not in guards:
            static.invalid()
        fields, digest = static.cells(lines, before, sep, last)
        if digest != expected:
            static.invalid()
        yield from fields
    for before, index, kind, expected in boundary.SHAPES.get(story, ()):
        if before not in guards:
            static.invalid()
        fields, digest = boundary.collect(lines, index, kind, before)
        if digest != expected:
            static.invalid()
        yield from fields


def _japanese(raw, lines, guards, story, mode):
    codec, config = _BASES[mode]
    base = matched.extend(raw, codec().parse(raw, config), codec.format_id)
    offsets = tuple(accumulate(map(len, lines), initial=0))
    rows = list(zip(base.state, base.units, strict=True))
    for index, first, last, unit in _extra(lines, guards, story):
        rows.append((Span(unit.key, offsets[index]+first, offsets[index]+last), unit))
    rows.sort(key=lambda row: row[0].first)
    if len(rows) > MAX_UNITS:
        static.invalid()
    return replace(base, state=tuple(s for s, _ in rows),
                   units=tuple(replace(u, order=i) for i, (_, u) in enumerate(rows)))


def _roles(lines, guards, story, language):
    roles = {}
    for opener, key, index, pin, ja_keys in links.QUALIFIED.get(story, (None, None, ()))[2]:
        pair = outer_language_branches(lines, opener)
        if opener not in guards or not pair:
            static.invalid()
        speaker, actual, digest = links.review(lines, opener, key)
        if (actual, digest) != (index, pin):
            static.invalid()
        branch = pair[1] if language == 'ja' else pair[0]
        for target in ja_keys if language == 'ja' else (key,):
            if target in roles or int(target.split('-', 2)[1])-1 not in branch:
                static.invalid()
            roles[target] = speaker
    return roles


def _bind(doc, text, roles):
    pieces, units = [], []
    cursor = 0
    for span, unit in zip(doc.state, doc.units, strict=True):
        if (span.first < cursor or span.key != unit.key or text[span.first:span.last] != unit.source
                or not unit.source):
            static.invalid()
        pieces.extend((text[cursor:span.first], unit.key))
        cursor = span.last
        if unit.key in roles:
            if unit.speaker:
                static.invalid()
            unit = replace(unit, speaker=roles.pop(unit.key))
        units.append(unit)
    if roles or len({u.key for u in units}) != len(units):
        static.invalid()
    pieces.append(text[cursor:])
    return replace(doc, units=tuple(units)), boundary.signature(pieces)


def _read(raw, text, lines, guards, story, mode, language):
    base = (_japanese(raw, lines, guards, story, mode) if language == 'ja'
            else SevenDaysVoicedGameplayLines().parse(raw, ENGLISH))
    return _bind(base, text, _roles(lines, guards, story, language))


def _layout(lines, guards):
    return boundary.signature((len(lines), sorted(guards)))


# Per-layout, zero-based physical rows. The marks belong to the displayed
# language branch, not to labels, names or choice identities. Only the
# mark text can vary. The immutable projection below pins its surroundings.
_MARKS = {
    ('en', '1bff77643c93fe506a17aa7946d4855134dd1585ad333a9b0036c40d96eb0787'): (1284, 1424),
    ('ja', '1738f99ca17c451aa8a3b4628607c61a04e370a572ce45e790588c0cde64654e'): (314, 335),
    ('ja', '65fc5cf009400e17b52a8003155ad15a218ed92aba0a82e1890a9be544ae5752'): (313, 334),
    ('ja', '2d8fe9aa6e48ee283d6347678225b334254000feaaf8138fad3f7a9680613ea9'): (486, 511),
}
_MARK_BODY = r'(?P<body>[^\\\[\]\r\n]{1,256})'
_MARK_SHAPES = {
    'en': (1, '...', re.compile(' ' + _MARK_BODY + r'\[c\]\[clearsg\]\r\n')),
    'ja': (3, '！', re.compile('\u3000' + EXPRESSION_PATTERN + _MARK_BODY + r'\[c\]\r\n')),
}


def _normalize(lines, guards, indices, language):
    # The historic parser must see the exact stock marks, even when a
    # translator has replaced just one of them with a longer phrase.
    offset, stock, shape = _MARK_SHAPES[language]
    starts = tuple(accumulate(map(len, lines), initial=0))
    edits = []
    for i in indices:
        if i >= len(lines) or i-offset not in guards:
            static.invalid()
        match = shape.fullmatch(lines[i])
        if not match or not literal(match['body']) or any(c in match['body'] for c in '&%$`{}'):
            static.invalid()
        first, last = match.span('body')
        key = f'line-{i+1}-{language}-mark'
        actual = Span(key, starts[i]+first, starts[i]+last)
        edits.append((actual, Unit(key, match['body']), len(match['body'])-len(stock)))
        lines[i] = lines[i][:first] + stock + lines[i][last:]
    return edits


def _restore(doc, raw, edits):
    # Original offsets refer to the unnormalized input. Adjust subsequent
    # offsets in order, and check every span against that input again.
    rows = []
    delta = n = 0
    for span, unit in zip(doc.state, doc.units, strict=True):
        while n < len(edits) and edits[n][0].first < span.first + delta:
            delta += edits[n][2]
            n += 1
        rows.append((Span(span.key, span.first+delta, span.last+delta), unit))
    rows.extend((s, u) for s, u, _ in edits)
    if len(rows) > MAX_UNITS:
        static.invalid()
    rows.sort(key=lambda row: row[0].first)
    result = replace(doc, raw=raw, state=tuple(s for s, _ in rows),
                     units=tuple(replace(u, order=i) for i, (_, u) in enumerate(rows)))
    return _bind(result, raw[2:].decode('utf-16-le'), {})[0]


def parse(raw, language, format_id, *, marks=False):
    if type(raw) is not bytes or len(raw) > MAX_BYTES or not raw.startswith(b'\xff\xfe'):
        raise FormatError('encoding', 'Expected a bounded Seven Days UTF-16LE story')
    try:
        text = raw[2:].decode('utf-16-le')
    except UnicodeError as exc:
        raise FormatError('encoding', 'Invalid Seven Days scenario') from exc
    # The longest verified script has 42,607 lines. Do not materialize
    # millions of lines from a small file made entirely of delimiters.
    if (text.count('\n') + text.count('\r') > 100_000
            or any(c in text for c in '\v\f\x1c\x1d\x1e\x85\u2028\u2029')):
        raise FormatError('limit', 'Unexpected Seven Days story separators')
    lines = text.splitlines(keepends=True)
    guards = set(available_guard_lines(lines))
    layout = _LAYOUTS.get(_layout(lines, guards))
    if not layout or language not in ('ja', 'en'):
        static.invalid()
    story, mode, en_mask, ja_mask = layout
    indices = _MARKS.get((language, story)) if marks else None
    if indices:
        edits = _normalize(lines, guards, indices, language)
        text = ''.join(lines)
        canonical = b'\xff\xfe' + text.encode('utf-16-le')
    else:
        canonical = raw
    result, digest = _read(canonical, text, lines, guards, story, mode, language)
    if digest != (en_mask if language == 'en' else ja_mask):
        static.invalid()
    if indices:
        result = _restore(result, raw, edits)
    return replace(result, format_id=format_id)
