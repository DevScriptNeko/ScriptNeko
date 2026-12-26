# SPDX-License-Identifier: GPL-3.0-only
"""Recognize edited copies of individual, ordinary KAG XP3s.

Names are only a routing hint. Check every fixed member, the original
speakers, command layout, image geometry and selected native metadata. Validate the new source's own SHA-256 separately. No tag here
confers the status of an original edition or infers arbitrary archive precedence.
"""
from hashlib import sha256
import json

from scriptneko.game_assets.contracts import GameAssetError, configuration
from scriptneko.game_assets.raster import _bmp_header, _png_chunks, decode_png_rgba

from . import kiri_kag

VARIANT = 'kag-unicode-local-v1'
PAIR = 'kag-unicode-local-pair-v1'
_MAX = 256 * 1024**2
# Ordered directory -> (parent digest, canonical records, source rule layout)
# Retain the old exact local plan without allowing it on unrelated sources.
_LEGACY_TRUE_RULES = 'eda546accdfc92677f09b9b135344c87d5a9dc40beca9098fb2cb6a7f2c2cda6'
_HAZE_LEGACY = {
    '6b95317bd66a6ff9ec5d964bb5496962f5bee40085b87bcc984129f799897bf7': ('patch.xp3', 'en'),
    '702ac1112feab293152ca45bed18b3ab0142a1b57e5f2eaafe5b42afd709a7f7': ('data.xp3', 'ja'),
}
_HAZE_KEY = '35f06f894b4ecf69fa44e65beab4897deafabdcea8837b78b2e11b0e16bd25ac'
_HAZE_PAIR_LEGACY = '37903fe8737301c2b36e877af0779d7dcfeca8520bb5dadcb952cb84f6f2a152'
_LAYOUTS = {
    '43bfe8326fb4da215b832eb8799a0be6d2bbc5604bef92d4f6e5d6ab4a5b6dc4': (
        '7311ba21c77f39b01b706ccedd58422af3f7da64c30b0440eb1b2c41a98ff271',
        '12f3534cc43659b7317235034a248de2ffa9a6dc0ce248a972a93225a1d7f296',
        '2156ead781fa014f5d2122d937c1ea7840da4a4553e218ebcbcd2edc7c2f5ce2',
        {
            'member-000000': 'io-ja-afterinit',
            'member-000039': 'io-ja-about',
            'member-000041': 'io-ja-eve',
            'member-000042': 'io-ja-first',
            'member-000043': 'io-ja-gvolume2',
            'member-000044': 'plain',
            'member-000045': 'plain',
            'member-000046': 'plain',
            'member-000072': 'io-ja-historylayer',
            'member-000078': 'io-ja-mainwindow',
            'member-000079': 'io-ja-menus',
            'member-000089': 'io-ja-yesnodialog',
        },
        (
            '0c3e7fe2a270698de26a4fb5', '579298db841c2e9603323165', '8b364e1690e38f47685ebd68',
            '942ba5a507d3d17095457e10', '046637666f6293de76510b60', '046cb79a2d3fccd744949f89',
        ),
    ),
    '951f77351e69cef036c2cf6cbbf00f217d73ad0c69a8de73494f21e92d6fb75a': (
        '42fdb6558db5342e2fc18ba3b4c14561bd13dbe497f4180a3523b4d2907d362f',
        '36d2bbef451211522c32fd689c9230415d2713f6b992fb74bd06c3a9501e04ab',
        '41ac2ea810da952ddeb0c3c8e4a962b144955aee700f7eec2b78f8a858215009',
        {
            'member-000003': 'io-en-about',
            'member-000005': 'wrap',
            'member-000006': 'io-en-first',
            'member-000008': 'io-en-mainwindow',
            'member-000009': 'plain',
            'member-000010': 'io-en-menus',
            'member-000012': 'io-en-postscript',
            'member-000013': 'plain',
            'member-000014': 'io-en-yesnodialog',
        },
        (
            '02a52d79df216bf8340bec9f', '08fa2d57d00a8e0357eb6d47', '23ffffdf1ba66d637060cb10',
            '40496e0d75dd76bb0119652d', '2a04f4fa0ea60f796f2bba7f', '2be1d96fe6a168b4185ba9ea',
        ),
    ),
    '91bcd3f67a7a073c2c687e60a53b122100f7e672c905c2bbac21b270e59536a2': (
        '07732c55d152e18c88f00ddcba3d7c2d5d741eaf6e23b84a2fa3bdb973e5acc0',
        '8707a92931d83e0c62abf71ccf1b25c378acd48cc1dd2a327ebe7d46621f2f1f',
        '2e6315eb2620c72ea0155e8d1a53deacf7758d3c1db47e0c19a44de74cb2aef6',
        {
            'member-000002': 'plain',
            'member-000004': 'ui-collage-en-first',
            'member-000005': 'ui-collage-en-historylayer',
            'member-000008': 'ui-collage-en-mainwindow',
            'member-000010': 'wrap',
            'member-000011': 'wrap',
            'member-000012': 'wrap',
            'member-000013': 'wrap',
            'member-000014': 'collage-ui',
            'member-000016': 'wrap',
            'member-000017': 'wrap',
            'member-000018': 'ui-collage-en-yesnodialog',
            'member-000019': 'wrap',
            'member-000020': 'wrap',
            'member-000021': 'wrap',
        },
        (
            '02a52d79df216bf8340bec9f', '15dab745981d0e2fd3dceea8', '3d877e783838a8685f6d9744',
            '40496e0d75dd76bb0119652d', '0711d1d2a976b2f603efb6b1', '2be1d96fe6a168b4185ba9ea',
        ),
    ),
    '35f06f894b4ecf69fa44e65beab4897deafabdcea8837b78b2e11b0e16bd25ac': (
        'fd7fe43ffa800bc345efa06a8a21b7411cea3226c41e215263d202ae87b6520f',
        'f8cc8c90ddc09089d4d0bed9107009f74b5561eb8b56a43728492e5f2b9e4855',
        '3a5f4f3509d89f471fe0a47fec95633bed1d33ea179f76b6636e876e051bc073',
        {
            'member-000003': 'haze-en-quoted',
            'member-000006': 'ui-haze-en-prompts',
            'member-000007': 'ui-haze-en-menus',
            'member-000009': 'ui-haze-en-yesnodialog',
        },
        (
            '40496e0d75dd76bb0119652d', '05d4a838e24bda240003bce9', '09d24eb09672997a1d8f24f4',
            '22e6ec2fa69d0bf66c80626a', '2a04f4fa0ea60f796f2bba7f', '2be1d96fe6a168b4185ba9ea',
        ),
    ),
    '711ad0c3eb049173513b31cac7c43143a51a66df0dcd7e7596b47a658d2a63fa': (
        '92bf1bfb8e76cfbab9ee806e278f363179fede980ea6bb51ca3eb98a807548e0',
        'd0028a8ec7d49de1e280ecfca2782bac6efc3ab1d8c0a9c63878ee197486b38a',
        'c77aea775b59e4978e9a3526864c654b8d14a070922a1ca6bbfe12c57a97ffaf',
        {
            'member-000000': 'ui-cicadas-en-afterinit',
            'member-000002': 'ui-cicadas-en-end-roll-g',
            'member-000003': 'plain',
            'member-000006': 'ui-cicadas-en-mainwindow',
            'member-000008': 'ui-cicadas-en-override',
            'member-000009': 'cicadas-en',
            'member-000010': 'wrap',
            'member-000015': 'ui-cicadas-en-yesnodialog',
        },
        (
            '40496e0d75dd76bb0119652d', '881977b220b299bf6f6fa643', 'b51aaa516bbb5dc3ce94033b',
            'e541c721149844d7a0899456', '051cb98f50314882494a0083', '2be1d96fe6a168b4185ba9ea',
        ),
    ),
    'a0a1df2e523c0842d06de7ba5c5f42f52d7957f9e556a85d08d1e8140f321fa7': (
        'fd713248830930ca027ce4bfe218c5f51c61c48708f45eee0342d937337d7bf3',
        '401324904d642c7b703eb9d49578b993006c539e6db89379f04a239621264cd8',
        '5d925b6126bae0c6c376b9ca336f8300cca70614e407aeea13da1fc54143e121',
        {
            'member-000010': 'ui-haze-ja-historylayer',
            'member-000016': 'ui-haze-ja-prompts',
            'member-000017': 'ui-haze-ja-menus',
            'member-000027': 'ui-haze-ja-yesnodialog',
            'member-000032': 'haze-ja-quoted',
        },
        (
            '0c3e7fe2a270698de26a4fb5', '006052c26f86d69fa50ecbea', '00f57be0d238e59c201228d9',
            '03d94de795df89593a0eec38', '046637666f6293de76510b60', '04a045524d210be03a6b72ae',
        ),
    ),
    'ee4e86d27d80fa4a9a9aba83823aafa50ba5b077b3e7f98922d5c26061f083cb': (
        'ee046d949b633f52e164ffc01cd1bd287763e42a7ae872ee963753ab3d5ebd78',
        'e64e954248cf314749e7c21f30a28446213b1161438cea8082ec23d3377ffa1b',
        'ca07d978096c0cda74efaf52cfcb3c0ca375db7ed497be8b6d3e46a7081b58d9',
        {
            'member-000119': 'roles',
            'member-000137': 'ui-soremata-ja-historylayer',
            'member-000143': 'ui-soremata-ja-mainwindow',
            'member-000144': 'ui-soremata-ja-menus',
            'member-000154': 'ui-soremata-ja-yesnodialog',
        },
        (
            '0c3e7fe2a270698de26a4fb5', '0e306032671b387017af837d', '03b5980204d0b29d63867f0e',
            '046637666f6293de76510b60', '053cc0bbf0b6961f4754e0c4', '05696668347a3218a700d026',
        ),
    ),
    '20c63c3113ca87d283c7a434b20a8a3120ea687b4355560906649d4a6e966671': (
        '3b3a73ebeddc0aae8d3a90fb3f303af9a00aeede48aa79d2c0e0d21a42ec621e',
        'f861ef99e8d17d102dfc08a37736ca3c71dfb9d38b94485a5920c6982609d1fe',
        '978cd6206898b5c87ca9dc0f6e91af152041d49f581c08d341bbf468572df9a9',
        {
            'member-000151': 'plain',
            'member-000152': 'roles',
            'member-000153': 'roles',
            'member-000154': 'roles',
            'member-000155': 'roles',
            'member-000156': 'roles',
            'member-000157': 'roles',
            'member-000158': 'roles',
            'member-000159': 'plain',
            'member-000160': 'roles',
            'member-000161': 'collage-ui',
            'member-000195': 'ui-collage-ja-historylayer',
            'member-000198': 'ui-collage-ja-mainwindow',
            'member-000207': 'ui-collage-ja-yesnodialog',
        },
        (
            '06db7df685b7e1ef203fabc9', '0c3e7fe2a270698de26a4fb5', '89cdd579a686500a8ccbb5e5',
            '8a38a48e89e16cb260d361bc', '04201d6b70d929c25ee7cdb9', '046637666f6293de76510b60',
        ),
    ),
    '64107e784e96966acb2b57024ad3c325dfe8424be8903ed9c9489b43ce7293ea': (
        '3bde8963f3cc39862ceccb6e9da0470a7636aa1e940523ec512bd616ea7b5707',
        '9af512926494d21dfb842408271087e05c2ffe56f9adb777d00ad72735e63311',
        '059d69a7ba53d796d4d9bf51e6bc1525f3c97d66205ca6fdf2a58b370c37fbe2',
        {
            'member-000628': 'ui-remembrance-en-controls',
            'member-000631': 'ui-remembrance-en-controls',
            'member-000632': 'ui-remembrance-en-controls',
            'member-000633': 'ui-remembrance-en-controls',
            'member-000635': 'ui-remembrance-en-controls',
            'member-000645': 'ui-remembrance-en-controls',
            'member-000648': 'ui-remembrance-en-controls',
            'member-000676': 'ui-remembrance-en-controls',
            'member-000629': 'remembrance-quoted',
            'member-000634': 'remembrance-quoted',
            'member-000636': 'remembrance-quoted',
            'member-000637': 'remembrance-quoted',
            'member-000640': 'remembrance-quoted',
            'member-000641': 'remembrance-quoted',
            'member-000642': 'remembrance-quoted',
            'member-000643': 'remembrance-quoted',
            'member-000646': 'remembrance-quoted',
            'member-000647': 'remembrance-quoted',
            'member-000652': 'remembrance-quoted',
            'member-000675': 'ui-remembrance-en-historylayer',
            'member-000681': 'ui-remembrance-en-mainwindow',
            'member-000682': 'ui-remembrance-en-menus',
            'member-000693': 'ui-remembrance-en-yesnodialog',
        },
        (
            '0c3e7fe2a270698de26a4fb5', '123feff4556f8ae7dbf63756', '1f3ac3e4620ee37b856ffddc',
            '244bb00c8a01575da5254550', '001b7ca6e747ca44177be008', '003bc16329ed59e1108d176f',
        ),
    ),
}


# Original digest and script fields when paired. The native codec first
# verifies every stock byte and replays all permitted edits.
_PROJECTED = {
    '8a52613d36bf7fb647b18e2daf1769234566579a3a30828c4a94102057d8dfc9': (
        '3ad93b57e7a9c989a74a1f0acf2f53a50d7558cecdb09e3cbf80527d45e03cb1',
        {'member-000014': 'wrap'},
    ),
    'efe9b59eccc4a5aa59d640eb52a6794d0412f876ddfa35a3aa257236441e89a7': (
        '48f3300a9ed1605c76b80ba7cc39305e4403fa67b6ca634aaa9b88f59aafc47c',
        {},
    ),
}

_PROJECTED_PATCH = {
    '8a52613d36bf7fb647b18e2daf1769234566579a3a30828c4a94102057d8dfc9':
        '7c1bf5476223fbb606613544a4df8c02c9f9d6159c4b0ec5338b61f7005f6de6',
}

# Single files have their own proof, rule layout and script fields.
# In particular, the Japanese base exposes dialogue only on its own.
_PROJECTED_SINGLE = {
    '8a52613d36bf7fb647b18e2daf1769234566579a3a30828c4a94102057d8dfc9': (
        '7c1bf5476223fbb606613544a4df8c02c9f9d6159c4b0ec5338b61f7005f6de6',
        '204e2f124c93b38b355864ccdaa604bc0cdf9c33fc54a021f188f929ea5c1269',
        {'member-000014': 'wrap'},
    ),
    'efe9b59eccc4a5aa59d640eb52a6794d0412f876ddfa35a3aa257236441e89a7': (
        'f50d98885cc09b92c875f99e913dd483cd8d524d23670b191af50a38001d5826',
        '54aa7c7ac951c12e64c706024cef92a79c6a5783e23cbcb87224a1e25053dab6',
        {'member-000058': 'plain', 'member-000063': 'cicadas', 'member-000064': 'cicadas'},
    ),
}

# Matched directory keys (patch, base) -> fixed base fingerprint and
# both projected rule layouts. The ordinary patch keeps its standalone fingerprint.
_PAIRS = {
    (  # Soremata
        '8a52613d36bf7fb647b18e2daf1769234566579a3a30828c4a94102057d8dfc9',
        'ee4e86d27d80fa4a9a9aba83823aafa50ba5b077b3e7f98922d5c26061f083cb',
    ): (
        '663e70b4970a0bdb5db6f330ca192fc6f9de37a7045625973f847a174e91216d',
        '9fd33519c44cb38bee4bba70c9ed43ce1f8b9dc13ab4725b321b0492eb3756a9',
        '18396f2118ff848d7cea1f77d11ae1412ab7e7754a36c8be026227a67dab7e43',
    ),
    (  # Summer Cicadas Girl
        '711ad0c3eb049173513b31cac7c43143a51a66df0dcd7e7596b47a658d2a63fa',
        'efe9b59eccc4a5aa59d640eb52a6794d0412f876ddfa35a3aa257236441e89a7',
    ): (
        '9796525e8a3ab72ed261be15c737e5adcf4414ad2ea4b53b6137fc9597a70b70',
        '5ecdd0b6380561008c25a21e4d8032c4cfd689562b2064cabef19951afebe857',
        '24868e23cb2cabb8efc39e15b7843fc5d99d8d4e0a082495b16c85097553eff6',
    ),
    (  # collage
        '91bcd3f67a7a073c2c687e60a53b122100f7e672c905c2bbac21b270e59536a2',
        '20c63c3113ca87d283c7a434b20a8a3120ea687b4355560906649d4a6e966671',
    ): (
        '6b1208c471dbab89cb20be69c81cad950686685d9f004e0d4be475d556a882e7',
        '65c3cf91cc1ae87aaf5ef648add4c91c37361460823b475fcc143b930be65efd',
        '8fffc1ea026cbd04991724a8f81ce4274098dee01f52a6175ee600a41c411652',
    ),
    (  # haze
        '35f06f894b4ecf69fa44e65beab4897deafabdcea8837b78b2e11b0e16bd25ac',
        'a0a1df2e523c0842d06de7ba5c5f42f52d7957f9e556a85d08d1e8140f321fa7',
    ): (
        '064c279bda1d1f065807c94c9b8e4a8dab9f7c1bc8c010323b77962af4fdf914',
        'e6497eccbcda6d03a6d9e5409c12dde1c4349853ef54e9471064e9385047088b',
        '613e50f3045120dd9f3c5f3f1e3de9ddc943d20e938757f6b44b58ef8e340ceb',
    ),
    (  # io
        '951f77351e69cef036c2cf6cbbf00f217d73ad0c69a8de73494f21e92d6fb75a',
        '43bfe8326fb4da215b832eb8799a0be6d2bbc5604bef92d4f6e5d6ab4a5b6dc4',
    ): (
        'f81e4d57ba73b13eefb296a0c98e442ccd0bf99661c583685c1c7ae687cb7eb4',
        '281c3bf29bb425e4c57fcf1a945ae6ac4ffe71e3feade68406b11dc341e66d43',
        '1b72919599d3cb75817c5db50ab5663b4c4bad7dc3d2e00af620f682ff3b7bf5',
    ),
}


def _require(ok):
    if not ok:
        raise GameAssetError('lineage', 'Incomplete or inconsistent edited KAG archive')


def _json(value):
    return json.dumps(value, separators=(',', ':'), sort_keys=True, ensure_ascii=False).encode()


def _names(index):
    return {sha256(m.name.casefold().encode()).hexdigest()[:24] for m in index.members}


def anchors(index):
    # Only for *rejecting* a near-match, never for recognizing a title.
    scripts = {sha256(m.name.casefold().encode()).hexdigest()[:24] for m in index.members
               if m.name.casefold().endswith('.ks')}
    return (sorted(scripts)[:4] + sorted(_names(index) - scripts))[:6]


def directory(index):
    if not 1 <= len(index.members) <= 2048:
        return None
    key = sha256(_json([m.name for m in index.members])).hexdigest()
    if key not in _LAYOUTS and key not in _PROJECTED:
        names = _names(index)
        if any(len(names.intersection(row[4])) >= max(2, len(row[4]) - 1) for row in _LAYOUTS.values()):
            return 'incomplete'
    return key


def parent(key):
    if key not in _LAYOUTS:
        return None
    digest = _LAYOUTS[key][0]
    matches = [a for a in kiri_kag._ARCHIVES if a.digest == digest and not a.variant]
    _require(len(matches) == 1)
    return matches[0]


def _paired_parent(key):
    if key not in _PROJECTED:
        return parent(key)
    matches = [a for a in kiri_kag._ARCHIVES if a.digest == _PROJECTED[key][0] and a.variant]
    _require(len(matches) == 1)
    return matches[0]


def rules_digest(key):
    if key in _PROJECTED_SINGLE:
        return _PROJECTED_SINGLE[key][1]
    return _LAYOUTS[key][2]


def choose(archives, paths, layouts):
    _require('incomplete' not in layouts.values())
    if any(k in _PROJECTED for k in layouts.values()):
        _require(len(layouts) == len(paths) == len(archives) == 1)
        path, identity, spec, _ = archives[0]
        key = layouts.get(path)
        _require(key in _PROJECTED_SINGLE and path in paths.values())
        ed = _paired_parent(key)
        _require(ed and ed.path == path and ed.size < identity['size'] <= _MAX
                 and spec.codec_id == 'vn_kirikiri:xp3' and spec.config == {'variant': ed.variant})
        return ed
    matches = [a for k in layouts.values() if (a := parent(k))]
    if not matches:
        return None
    _require(len(matches) == len(archives) == 1)
    path, identity, spec, _ = archives[0]
    _require(matches[0].path == path and identity['size'] <= _MAX
             and spec.codec_id == 'vn_kirikiri:xp3' and spec.config.get('variant') in kiri_kag._STANDARD
             and not any(p != path and p.casefold().endswith(('.xp3', '.ks', '.tjs')) for p in paths.values()))
    return matches[0]


def _text(dialect, raw, formats):
    # Canonicalize through the native writer, not a regular expression. A
    # second render in one encoding avoids treating a BOM promotion as a new
    # command. The source must first round-trip byte for byte.
    cfg = {'variant': VARIANT, 'dialect': dialect}
    codec = 'vn_kirikiri:kag'
    doc = formats.parse(codec, raw, cfg)
    if not doc.units:
        return None
    _require(formats.render(doc, {u.key: u.source for u in doc.units}, cfg) == raw)
    wide = raw if raw.startswith(b'\xff\xfe') else b'\xff\xfe' + raw.decode('cp932').encode('utf-16-le')
    alt = formats.parse(codec, wide, cfg)
    _require(doc.units == alt.units)
    # Only menu accelerators are structural. A title script can also contain
    # ordinary KAG dialogue where an ampersand is literal translated text.
    shortcuts = dialect in ('ui-haze-en-menus', 'ui-cicadas-en-override')
    neutral = {u.key: ('&K' if shortcuts and '&' in u.source else 'K') for u in alt.units}
    canon = formats.render(alt, neutral, cfg)
    return [dialect, sha256(canon).hexdigest(), [(u.key, u.speaker) for u in doc.units]]


def _image_metadata(raw, binding):
    """Keep the original trailer, ancillary data and non-pixel BMP bytes."""
    digest = sha256()
    if binding.config.get('format') == 'png':
        _, _, color, chunks, trailer = _png_chunks(raw)
        after = False
        for kind, _, encoded in chunks:
            if kind == b'IDAT':
                after = True
            if kind in (b'IHDR', b'PLTE', b'tRNS', b'IDAT', b'IEND', b'hIST', b'sBIT', b'bKGD'):
                continue
            if color in (0, 4) and kind == b'iCCP':
                continue
            digest.update(bytes((after,)) + encoded)
        digest.update(sha256(trailer).digest())
    elif binding.config.get('format') == 'bmp':
        info = _bmp_header(raw)
        digest.update(raw[:info.offset])
        for y in range(info.height):
            pos = info.offset + y * info.stride
            digest.update(raw[pos + info.width * info.bits // 8:pos + info.stride])
        digest.update(raw[info.offset + info.stride * info.height:])
    elif binding.config.get('format') == 'jpeg':
        # Already validated by the native image decoder. Pin the APP and
        # comment segments retained by the metadata writer, including JFIF.
        pos = 2
        while pos + 4 <= len(raw):
            _require(raw[pos] == 255)
            while pos + 1 < len(raw) and raw[pos + 1] == 255:
                pos += 1
            _require(pos + 4 <= len(raw))
            code = raw[pos + 1]
            if code == 218:
                break
            size = int.from_bytes(raw[pos + 2:pos + 4], 'big')
            end = pos + 2 + size
            _require(2 <= size and end <= len(raw))
            if 224 <= code <= 239 or code == 254:
                digest.update(raw[pos:end])
            pos = end
        _require(raw.endswith(b'\xff\xd9'))
    return digest.hexdigest()


def fingerprint(edition, index, visit, assets, formats, check, *, paired=False):
    _require(not index.state.unknown and sum(m.size for m in index.members) <= _MAX)
    key = directory(index)
    if edition.variant:
        _require((paired or key in _PROJECTED_SINGLE) and key in _PROJECTED and index.state.variant == edition.variant
                 and _PROJECTED[key][0] == edition.digest)
        fields = _PROJECTED[key][1] if paired else _PROJECTED_SINGLE[key][2]
    else:
        pinned = _LAYOUTS.get(key)
        _require(pinned and pinned[0] == edition.digest and len(index.state.records) == len(index.members))
        fields = pinned[3]
    digest = sha256()
    bindings = {}
    seen = set()
    native = {m.key: m for m in index.members}

    def collect(m, raw):
        check()
        _require(m.key in native and native[m.key].name == m.name)
        m = native[m.key]
        _require(m.key not in seen and not m.state.unknown
                 and m.state.flags == (0x80000000 if edition.variant else 0))
        seen.add(m.key)
        item = None
        # A base supplied with the English patch offers only the selected
        # images. Its entire scenario and shadowed artwork must be unchanged.
        dialect = fields.get(m.key) if edition.scripts else None
        if dialect:
            item = _text(dialect, raw, formats)
            _require(item)
            bindings[m.name] = kiri_kag.Binding('dialogue', 'vn_kirikiri:kag',
                                                {'variant': PAIR if paired else VARIANT, 'dialect': dialect})
        elif (binding := kiri_kag.binding(edition, m.name, raw)) and binding.kind == 'image':
            doc = assets.decode(binding.codec_id, raw, binding.config)
            _require(assets.encode(doc, {}, binding.config) == raw)
            item = [binding.codec_id, binding.config, _image_metadata(raw, binding),
                    [(f.frame_id, *decode_png_rgba(f.png)[:2]) for f in doc.frames]]
            bindings[m.name] = binding
        if not item:
            item = ['fixed', sha256(raw).hexdigest()]
        metadata = [(tag.hex(), sha256(v).hexdigest()) for tag, v, _ in m.state.chunks
                    if tag not in (b'info', b'segm', b'adlr')]
        digest.update(sha256(_json([m.key, m.name, metadata, item])).digest())

    visit([m.key for m in index.members], collect)
    _require(len(seen) == len(index.members))
    _require(sum(b.kind == 'image' for b in bindings.values()) == edition.images)
    _require(sum(b.kind == 'dialogue' for b in bindings.values())
             == edition.scripts + len(kiri_kag.menu_fields(edition)))
    return digest.hexdigest(), bindings


def verify(key, edition, index, visit, assets, formats, check):
    _require(directory(index) == key and _paired_parent(key) == edition)
    digest, bindings = fingerprint(edition, index, visit, assets, formats, check)
    expected = _PROJECTED_SINGLE[key][0] if edition.variant else _LAYOUTS[key][1]
    _require(digest == expected)
    return bindings


def layout(path, rules):
    fields = [(r.pattern, r.kind, r.codec.codec_id, r.codec.version, configuration(r.codec.config),
               list(r.excludes)) for r in rules]
    return sha256(_json([path, fields])).hexdigest()


# Existing plans omit the separate English ruby and ending fields.
# These full layout digests are for restoring saved plans only. Newly
# discovered archives must pass the complete native fingerprint above.
_CICADAS_KEY = '711ad0c3eb049173513b31cac7c43143a51a66df0dcd7e7596b47a658d2a63fa'
_CICADAS_LEGACY = '3d2194d9fffedb4fd3762175a197741273f4be1fdca3bb509f4346352f628542'
_CICADAS_PAIR_LEGACY = 'e7087eb0cd1952a53eb85b3f31cfbbee2bc00048e96b40dba352b045c35dff79'


# The old io plans exposed the same plain scripts without the inline
# fields. Retain their exact rules for existing projects only.
_IO_EN_KEY = '951f77351e69cef036c2cf6cbbf00f217d73ad0c69a8de73494f21e92d6fb75a'
_IO_LEGACY = {
    _IO_EN_KEY: '4bb8626e9bef5ed8b12c3665356b4ec67f3f44879d5e773ac398a71cb5af3757',
    '43bfe8326fb4da215b832eb8799a0be6d2bbc5604bef92d4f6e5d6ab4a5b6dc4':
        '0f4b4220df642e6b44779f40749bd62a5d1c47b871e048b31703e87b99b727a3',
}
_IO_PAIR_LEGACY = '15d30e6eaaf273434450e99c5f926b7d0297625c2f200bf37dc1ea20a514460d'


def language(sources):
    if any(r.codec.config.get('variant') == PAIR for s in sources for r in s.rules):
        return _pair_language(sources)
    if not any(r.codec.config.get('variant') == VARIANT for s in sources for r in s.rules):
        return None
    _require(len(sources) == 1)
    source, = sources
    _require(source.archive.codec_id == 'vn_kirikiri:xp3'
             and source.archive.version == '1.0.0' and set(source.archive.config) == {'variant'}
             and source.sha256 and source.sha256 not in {a.digest for a in kiri_kag._ARCHIVES})
    sig = layout(source.name, source.rules)
    variant = source.archive.config['variant']
    if variant in kiri_kag._STOCK_POINTERS:
        matches = [_paired_parent(k) for k, row in _PROJECTED_SINGLE.items() if row[1] == sig]
        _require(len(matches) == 1 and matches[0] and matches[0].variant == variant
                 and source.name == matches[0].path)
        return matches[0].locale
    _require(variant in kiri_kag._STANDARD)
    locales = {parent(k).locale for k, row in _LAYOUTS.items() if row[2] == sig or _IO_LEGACY.get(k) == sig
               or (k == _CICADAS_KEY and sig == _CICADAS_LEGACY)}
    if sig in _HAZE_LEGACY and source.name == _HAZE_LEGACY[sig][0]:
        return _HAZE_LEGACY[sig][1]
    if sig == _LEGACY_TRUE_RULES and source.name == 'data.xp3':
        return 'en'
    _require(len(locales) == 1)
    return locales.pop()


def paired(archives, paths, signatures, layouts):
    # Only route *edited* pairs. Exact matches still need the old full
    # archive hashes and must never fall back to a weaker check.
    if len(archives) != 2 or set(paths.values()) != {'patch.xp3', 'data.xp3'}:
        return None
    keys = layouts.get('patch.xp3'), layouts.get('data.xp3')
    if keys not in _PAIRS:
        _require(not any(k in _PROJECTED for k in keys))
        return None
    patch, base = map(_paired_parent, keys)
    _require(patch and base)
    duo = kiri_kag._pair([patch, base])
    _require(duo and duo.patch == patch and duo.base == base)
    if all(signatures.get(item.path) == item.signature for item in (patch, base)):
        return None
    _require({a[0] for a in archives} == {patch.path, base.path})
    for path, identity, spec, _ in archives:
        ed = patch if path == patch.path else base
        _require(identity['size'] <= _MAX and spec.codec_id == 'vn_kirikiri:xp3'
                 and kiri_kag._matches(ed, spec.config.get('variant'))
                 and not any(s.signature == signatures.get(path) and s != ed for s in kiri_kag._ARCHIVES))
    return duo


def pair_keys(layouts):
    keys = layouts['patch.xp3'], layouts['data.xp3']
    _require(keys in _PAIRS)
    return keys


def verify_pair(layouts, edition, index, visit, assets, formats, check):
    keys = pair_keys(layouts)
    patch = edition.path == 'patch.xp3'
    key = keys[0 if patch else 1]
    _require(directory(index) == key and _paired_parent(key).digest == edition.digest)
    actual, bindings = fingerprint(edition, index, visit, assets, formats, check, paired=True)
    if not patch:
        expected = _PAIRS[keys][0]
    elif key in _PROJECTED:
        expected = _PROJECTED_PATCH[key]
    else:
        expected = _LAYOUTS[key][1]
    _require(actual == expected)
    return bindings


def check_pair_source(layouts, source, signature):
    keys = pair_keys(layouts)
    slot = 0 if source.name == 'patch.xp3' else 1
    original = _paired_parent(keys[slot])
    _require(original.path == source.name and (signature == original.signature) == (source.sha256 == original.digest))
    _require(layout(source.name, source.rules) == _PAIRS[keys][slot + 1])


def _pair_language(sources):
    _require(len(sources) == 2)
    patch, base = sources
    _require((patch.name, base.name) == ('patch.xp3', 'data.xp3') and patch.sha256 != base.sha256)
    for s in sources:
        _require(s.archive.codec_id == 'vn_kirikiri:xp3' and s.archive.version == '1.0.0'
                 and set(s.archive.config) == {'variant'}
                 and s.sha256 and s.rules)
    _require(all(rule.kind == 'image' for rule in base.rules))
    both = (layout(patch.name, patch.rules), layout(base.name, base.rules))
    matches = [keys for keys, (_, p, b) in _PAIRS.items() if (p, b) == both
               or (keys[0] == _IO_EN_KEY and (_IO_PAIR_LEGACY, b) == both)
               or (keys[0] == _HAZE_KEY and (_HAZE_PAIR_LEGACY, b) == both)
               or (keys[0] == _CICADAS_KEY and (_CICADAS_PAIR_LEGACY, b) == both)]
    _require(len(matches) == 1)
    editions = tuple(_paired_parent(k) for k in matches[0])
    _require(all(kiri_kag._matches(e, s.archive.config['variant']) for e, s in zip(editions, sources, strict=True)))
    originals = tuple(e.digest for e in editions)
    _require((patch.sha256, base.sha256) != originals)
    for source, digest in zip(sources, originals, strict=True):
        _require(source.sha256 == digest or all(a.digest != source.sha256 for a in kiri_kag._ARCHIVES))
    return 'en'
