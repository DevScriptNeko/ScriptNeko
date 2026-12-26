# SPDX-License-Identifier: GPL-3.0-only
"""Separate the visible nameplate from the original speaker in checked KS.

The stock macro forwards its literal n to message1. It is not a character
ID. Group only exact repeats in the same file. Preserve the source speaker
by parsing the original labels again on *every* read of translated data.
"""
from collections.abc import Mapping
from dataclasses import dataclass, replace
from hashlib import sha256
import re
import unicodedata

from scriptneko.sdk import Document, FormatError, Unit

from . import hashihime as story

# One pin per verified stock source, over the ordered original captions
# and every occurrence (line, ordinal on that line, original caption ID).
_PINS = frozenset({
    '012c6de2d0be987fb22850b576c4210fc55285beb9fb3c7f9020a94a22b20c29',
    '025e2badfe3abf4f02085c3513841c1ca348cb23c20aa9fca80f92fad147edb2',
    '029819497517da61d7706b0e6652e4ed5f40db5bff59edc31d30e5c482c9fb23',
    '037ab17b8c6ba5103c8fbb2d4e7acea238ca2ade7104ecbbf863f6cfdfb970d9',
    '04e5ca0a1abfbccf58c7f747473a2316f8cc4d0e46a8977c012e17bde34eabd6',
    '09c041c3ed823c83eff47ddeb070d3e2fba87b92df69a56d9881a00e448bacc8',
    '0c83c189d5566823eba190a270988039bf27c5b6f0c1ae2df2d4a273fc2fdda2',
    '0cf95c326e229301935160e179e2385cc03d6d912b38c42d7968138279845b98',
    '1203c9acbbf2df6edceec0336404b0768b86484a242a61d88b8c24e6ca0b52c6',
    '15269faaacc673f0400f47f6c22438d69cca22566ca1488672251cccbccd41ca',
    '16182ee1aac344145722716f49e6a48057f332fabbcdd209036155775f33f1c3',
    '170515374e6f2b976471415ba15827f95b1c895a5fb9868659fda34bc272ab4f',
    '17cb3ea10dedd80f6b455d621d94fedeb32918a36f6c4fe867b92a7237816435',
    '185080452d3b31684e9ae7dd9be1e50a3acee7c23f3917043f058a2f5e22499b',
    '194c4c1f660626fa0c29002845417f267100d9aa45602daae1394b409817f7bb',
    '1bebe3f9a8f4581757c681d8e95fa1f08a62bc35caa0d7d7c1206605ac50a584',
    '210a4efec072692f7709379536aae37f9666be776e0204af397ca171d2b4edfe',
    '248322d357d15a8e26756b4ac74d8012dab5a517c6af1b17e43e41670ad5bb8f',
    '267e419b66dd1005d346cd276bee5c7cac98b1acce88e6ed3cd7fbcd72c31756',
    '279f86d67b2caa2edf11dcd7322576db591f83cfa51afd22443e17e45d7a5bbd',
    '2bc8284ed8c0fa920c4d942a2f98ce2ce94e1d596e81e63fbeb0197393606b54',
    '2cfc0a7ca831a84fd31cf3362e000a55a27c9623d6dd0a5a36f2f1ddec212c49',
    '2e5199b22aadcd4d8be34607ea2fd24f03ee7c0f4c3b1d97f18fec1de63ba8fd',
    '305142808f550c4bf76c2367117756715ddc550c1a0bd93a521f62a981ca3f20',
    '34a68bb9fc8f62b128b57a4fcef7d86ea88720263bebf45695a2776d74b9b3c8',
    '353dc9aef9525862b75251fa5ea98e40c4c12356fd83b9b730610e66fc0c7beb',
    '35abe7a4821d0e35ecbae379a77c2d6c831869d1c2779b516e0aedc744d5e0eb',
    '377201225358caf80b51c91dae51a79ac5e01a7ecd861084297f7a1b3974c795',
    '3fd30bdd5a9ace4e3b17e7e71efa55e3c1548d3b89930078fe1bcc375a41eb9c',
    '40f629979b639dfdb6f3b595c60640138c161ea8222b0704356872662621cc2e',
    '416b992ec3bc8dbd13e970c5870e927353ddcc60ea86140d87555a8c9ff38084',
    '41ad671e38776b8059d7e754914b81cf5e8765c56f64b55311a1ff1363098d91',
    '459172231e3f413a319747b9a0dc8da865905ac106a4341872028ea8d4173e83',
    '477eccd450d282281d0edc466065e45b403fa8d57351215721f09aa4397d934d',
    '49e82a9117a383375748c4954eda6b5a6c133ce545e8e2e2591a0cc554caa421',
    '49f64da98b811a197beabbfb438fb784a8999b8cc75c9ccab56ab6b22edf294f',
    '49fe4aff4c4101c34c8d93d6849f0551f2aaefc9745e9ef6c118195edfa2ab39',
    '4a57012497ac77d1ff1de7d00a14c44553dad5987c75af5994e0e6318180f799',
    '50a0949de253c682dda778978fe97ad067e5da0e30c117566e8d593b3b68c4ad',
    '567610f2d306d1da2d2b9d43303a27a8e86d92f3237fa89d181cf16918d68c77',
    '59a0dd00b82f63f1c83b8198c454d980a0046aa41f9e03e089d231e670cd82fd',
    '5fb3b693f503dc74c41c8a65841f0fbe58ae1a7037b6657d5f6aeb10fccf6447',
    '5fd86e50a255f74e0b7aa384bf57ebdda77bff02ea6a15b44206dac145e275b5',
    '6011038d142d2c6b44e908cb5ef291672834298aa2c51ef6226eac37b33f7a88',
    '6147c6a55091c78896f781713412c57f2f733cac4969055ab81f98c98ee1a98f',
    '6554023fe4bc63b03ab04386943e301505fd606a6cc294795707f522628ca4a2',
    '6559bb411450247ac7ccfc29bc6f84bfb65068371c3e5cf88844b1018f9ebcd8',
    '69ff01bda856824b7eb6ee25c5e96c3c3b9f57b0f0cf05aa0980c3a29f6de3b1',
    '6c36339ed32f2a1c7013cb0becb69294ba60e295804fa8638e5047b64ba3f283',
    '74020c358a427d7a41306f810394659b3f0627c3b10993f30d56334c07ffface',
    '7884bc2225c1327b63e35b5b089ed0953a2127d94c10f44cfa6ea1947cd60213',
    '7a7852c5e30e6954bae9ff3ce7ee4e1d48ff7d10277edeeb90813431d946b6d3',
    '7f1c66f81f70581b49c75ef79e63964afe43d3fa268c184cdb9fc0acaeee8500',
    '7ff5e7cb5059b22b91e95ed86125faac17c47451919dfeec57b5421f84a5d1de',
    '828ec0e3575b44346bdaff390589e8c3892276cc57852a40444d1e08e62dc05d',
    '82e80c028a3e97b6f4748b3d4e41229e00dcb2612e8de1a2df5e9b1c96384d63',
    '84c29019f686ac5bfcc5e01a9d3217950a54d6069d8a396f4ad7d6666f1e19fa',
    '88e6cc6d1ee16fbde391d2d9b487a077b9feaa112f96ad381f2f1a101435d58a',
    '8b65fed152291ad1a381b45761ef3ff01b02d82d0c11d8283bccac3f51df9f77',
    '8e28e4982c5dce49823e6cfefa744f363cd78527ad44d57d91e0559b37ea9448',
    '94eacd28f2ed0cd4e7ca2414fae0af4a6298f771ccdaab337159c3ca3612bac7',
    '96b674b1bdad34072c1da8580f1c6481651c98b36eb1606a4878a058a34a83de',
    '995d7ded6df5b877f37ca27ed922562ddc81fd65edc511539eadcc5818b114f0',
    '99e9f675c04604a6d7556a5c46cf42a82ebfe5387173b7b01056e56e53cce6df',
    '9db01d3b3e97cfba2559ddaa71d89bd633eff70a7aa43d0c55b60e8c8c7d1a2e',
    'a5a98dba659145aad7494072db032e7fcd9142392869d30ad1dcca40eab21399',
    'a7d29e2ac76ca5400b301c8fc4f1aa2de6a920ef3d23c887181088bcb6b7bad5',
    'aa753c865842bee5bc7255e50018cd8ddfab8970db049800790a7f85fb91a3d2',
    'ad98b6f206feae886c2b5205381b11922b0fb617c1aa5b1125b796ce48cf3446',
    'b2a64b24450d82c3ce1adbd70288f34a66f5fe96cc7c9450d00d070c1dfff427',
    'b374fe8f1bab44abd3cc39a3183eb5a96cc692cf70696fa13103b85207ceb133',
    'b52c2a3fd962c149758ccd50356bb9efeca6e5d5087c28c03ce6d06076c5cd22',
    'b6b9cb9b23849c6f8d03907b63cef954266c0f5a68b9622cfe6bd7f71e992b82',
    'ba6c9fe40c26cec3b6b4e1807b801d3b0a48656c34d49ef767280e824cf0c557',
    'bba36c147f7c00fc7ef46336367a5bed456d323a78b4665862ca5991ce3db5ea',
    'c0692862d62693c8385f60fee115e31ee0a582702dd684f22c37d50730a2774a',
    'c42e866fe65f75eca599fc24c11a4a4da19569b26baedfe32f06917b782d1466',
    'c79098db98c4fda4b707c2f184296431869a921cd973052cb86a175fd2267c95',
    'c7966d682dbec2e73da4f0720557ddf464d3a7316306e25b73c1c2eba7a339da',
    'c8049889d6b0148f5a7334e5167715d65c8416f6707a1769aa16f67df7efe2d5',
    'c8b857c7dbf2287f522f08d23fa4eab91025c40b4a72952adf05b0ead1ccb7a8',
    'cb202ae76f542026284e8e4fcad6e452f320bbb686de205a9384c906ae9f64d9',
    'cd32cf7bcccb41d35eb5e4b0714a4a8288c76e799b69e14c0799807918f41297',
    'cd76252fbe1ab342c60bc57eb44b4b8852b2dd038eff7ecc7aea5e41dfda2d89',
    'd64455afc4555f7d0d81e3e3843b904dc4d80c3617c2d5c009b76b0560b324a4',
    'db127c680a81e336b0cf899298b13e08509c4b09c96bb9411a03933b7cabbce3',
    'dbd71851b7b61870918fb68172f790b047d10795ed46028a48ea084e89cd9292',
    'dd4c8ec1aef521b2edaa83a388dfe4499d6bc5cabe655853e825b4bdf39270f1',
    'debc14fd1c4f06257a064a811451f99066ebc7aff521ee46d441b75cad10adda',
    'df0245bd9a0f61680034449398c5155852d274f11802ccb717d33c6f803705cc',
    'e0411f866cea4214732158d4e8e12d97aea8820b23f5fc15b2ec7bd3a9248bca',
    'e0f6faf4438035b0ed6263c91e818b7ff0e565eb62f0f32bf52b63329449d627',
    'e38d447b9c36db4f76a4e865898a27c1d42dd3ed6f5728114b3c706f4938b45d',
    'e4b4da3059980f99b9a88bf387f9f3996be52e96177ebd8128531803853f098d',
    'e52a861fb68991fb4094de7b3832ce2e3c6e744b6d376ff8fdf67bcba6d3e804',
    'e825dc3d9a785de38a953e382a50b919cb4e7199dbb6469fa750abe39e763ec5',
    'e9d7e78e4fe4dd2fa0771750d97c229a5d4b4e20c56d4d6094e82c4dd034772b',
    'e9ffa05e7af16506d773cffdebc502a3da7b190c15b5b7150b32479b0d39ec61',
    'ee5102ff949e31f59690b62406b3119c999c399ec5dcb0c29b9437bf80d4b9df',
    'eede9ce4c9fdef40e4d51b763d9d8db3a6c7e0401b954cca6567a129d523492d',
    'f0bd2c14577576f7113d49f4c80bd292c084712711a0ab91d2d283df0f066898',
    'f5243c03613adf53594aca3a4af71651e2eac5d154313c3d89d0e72d7f361c9f',
    'f5861231a4f64d9d7be2ea7c98a05f28f365cca424a0f2134e8dbf33b89293a5',
    'f839f2f7522a409e66db210079a776f2fa9f1056e0192ec46226f4217c61903c',
    'f93729d835823b894c3857776f6a51108d9aac1ed78184092651e40a3c765bac',
    'fd428811e240bcb3e1c583ccd270078a548ff07b36debdd24416b8a1a05eaa2b',
    'fff27fc6f73075d81910926c57f44d448bb15bddbb5713c6596b31788e750b92',
})
_HEAD = re.compile(r'\[名前[ \t]+n[ \t]*=[ \t]*"([^"\\\[\]\r\n]{1,96})"\]')
_LIMIT = 1280


@dataclass(frozen=True)
class _State:
    digest: str
    speakers: tuple


def _check(ok):
    if not ok:
        raise FormatError('structure', 'Expected a pinned Hashihime display-name layout')


def _valid(value):
    return (type(value) is str and 0 < len(value) <= 96 and value.strip() == value
            and any(c.isalnum() for c in value) and value.isprintable()
            and all(c in " .?？’「」-·'!" or unicodedata.category(c)[0] in 'LMN' for c in value))


def _identities(labels):
    # Compare canonical equivalents as one name. Never normalize the stored
    # characters: e.g. a translator may have chosen decomposed accents.
    values = tuple(unicodedata.normalize('NFC', label) for label in labels)
    _check(len(set(values)) == len(values))
    return values


def _collect(raw):
    _check(type(raw) is bytes and 0 < len(raw) <= story._MAX_BYTES and raw.startswith(b'\xff\xfe'))
    try:
        text = raw[2:].decode('utf-16-le')
    except UnicodeError as exc:
        raise FormatError('encoding', 'Invalid Hashihime display-name input') from exc
    _check(not story._BAD.search(text) and text.count('\n') + text.count('\r') <= 200000)
    captions, spans = {}, []
    offset = 0
    for i, line in enumerate(text.splitlines(keepends=True), 1):
        _check(i <= 100000 and len(line) <= story._MAX_LINE)
        col = 0
        # The verified variants only ever put a caption at the start of
        # the physical line. One line repeats its exact tag consecutively.
        while hit := _HEAD.match(line, col):
            value = hit[1]
            if not _valid(value):
                break
            index = captions.setdefault(value, len(captions))
            _check(len(captions) <= 24 and len(spans) < _LIMIT)
            spans.append((i, index, offset+hit.start(1), offset+hit.end(1)))
            col = hit.end()
        offset += len(line)
    _check(spans)
    return text, tuple(captions), spans


def _pin(names, spans):
    items = (*names, '', *(f'{row}:{index}' for row, index, _, _ in spans))
    return sha256('\0'.join(items).encode()).hexdigest()


def source_config(raw):
    _, names, spans = _collect(raw)
    pin = _pin(names, spans)
    _check(pin in _PINS)
    return dict(story._CONFIG, speakers=(pin, *names))


def config(settings):
    values = settings.get('speakers')
    _check(type(values) in (tuple, list) and 2 <= len(values) <= 25)
    pin, *names = values
    _check(type(pin) is str and pin in _PINS and all(map(_valid, names)))
    _identities(names)
    return dict(story._CONFIG, speakers=(pin, *names))


def _patch(text, spans, names):
    parts = []
    pos = 0
    for _, index, start, end in spans:
        parts.extend((text[pos:start], names[index]))
        pos = end
    parts.append(text[pos:])
    result = b'\xff\xfe' + ''.join(parts).encode('utf-16-le')
    _check(len(result) <= story._MAX_BYTES)
    return result


def _read(raw, settings):
    pin, *original = settings['speakers']
    text, names, spans = _collect(raw)
    _check(len(original) == len(names) and _pin(original, spans) == pin)
    # A translated label may not impersonate a different original caption.
    owners = _identities(original)
    _check(all(a == b or b not in owners for a, b in zip(owners, _identities(names), strict=True)))
    scenario = story.parse(_patch(text, spans, original), story._CONFIG_LABELS)
    start = len(scenario.units)
    _check(start + len(names) <= story._MAX_UNITS)
    captions = tuple(Unit(key=f'nameplate-{i+1}', source=name, order=start+i)
                     for i, name in enumerate(names))
    state = _State(sha256(raw).hexdigest(), settings['speakers'])
    return replace(scenario, raw=raw, state=state, units=scenario.units + captions), scenario, captions


def parse(raw, settings):
    return _read(raw, settings)[0]


def render(document, translations, settings):
    _check(type(document) is Document and isinstance(translations, Mapping))
    before, base, captions = _read(document.raw, settings)
    _check(before == document and type(document.state) is _State)
    keys = {u.key for u in before.units}
    edits = {}
    total = 0
    for key in translations:
        _check(type(key) is str and key in keys and key not in edits)
        value = translations[key]
        _check(type(value) is str and len(value) <= story._MAX_LINE)
        total += len(value)
        _check(total <= story._MAX_BYTES // 2)
        edits[key] = value
    _check(before == document)
    names = tuple(edits.get(u.key, u.source) for u in captions)
    _check(all(map(_valid, names)))
    _identities(names)
    body = {u.key: edits[u.key] for u in base.units if u.key in edits}
    canonical = story.render(base, body, story._CONFIG_LABELS)
    text, originals, spans = _collect(canonical)
    _check(originals == settings['speakers'][1:])
    result = _patch(text, spans, names)
    fresh = parse(result, settings)
    wanted = [(u.key, edits.get(u.key, u.source), u.speaker) for u in before.units if edits.get(u.key, u.source)]
    _check(wanted == [(u.key, u.source, u.speaker) for u in fresh.units])
    return result
