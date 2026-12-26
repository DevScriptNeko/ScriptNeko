# SPDX-License-Identifier: GPL-3.0-only
"""Reviewed standalone KAG archives and exact English patch/base pairs.

An installer is not a game directory. These rules select plain XP3 streams
only. Pair mode uses English scripts from patch and unique base art only.
It does not infer a runtime search order for arbitrary sibling archives.
"""
from dataclasses import dataclass, replace
from hashlib import sha256
from unicodedata import normalize

from scriptneko.game_assets.contracts import GameAssetError

from .model import Binding


@dataclass(frozen=True)
class Archive:
    path: str
    locale: str
    size: int
    signature: str
    digest: str
    scripts: int
    images: int
    labels: bool = False
    roles: bool = False
    wide_wrap: bool = False
    variant: str = ''
    pair: str = ''
    shadowed: frozenset[str] = frozenset()


# Fingerprints are metadata, not copies of game resources. The counts guard
# against silently importing one menu when a story or image probe failed.
_ARCHIVES = (
    Archive('data.xp3', 'ja', 6417962,
            '143a0d97163cd831d9344ccecdd96e165ae72c4d900b108be4ec6f1b852dbdf9',
            '48f3300a9ed1605c76b80ba7cc39305e4403fa67b6ca634aaa9b88f59aafc47c', 3, 52,
            variant='plain-natsusemi-ja-v1', pair='cicadas'),
    Archive('patch.xp3', 'en', 798563,
            '823051276f440307d27b8d02006de000d32a664c8dc1a42f658a7ea3a9e76eca',
            '3ad93b57e7a9c989a74a1f0acf2f53a50d7558cecdb09e3cbf80527d45e03cb1', 1, 16,
            variant='plain-soremata-en-v1', pair='soremata'),
    Archive('data.xp3', 'ja', 7021604,
            '1854de94f6f5e865ab07759bf9da8460155b9bf44f85369dfc94cc20dbf5bac5',
            '7311ba21c77f39b01b706ccedd58422af3f7da64c30b0440eb1b2c41a98ff271', 12, 41, pair='io'),
    Archive('patch.xp3', 'en', 215091,
            '57b5cc59bb2133616e70dad3e2e5d1ec72d34140ffee732b81d70cf85d130685',
            '42fdb6558db5342e2fc18ba3b4c14561bd13dbe497f4180a3523b4d2907d362f', 9, 3, pair='io'),
    Archive('patch.xp3', 'en', 697088,
            '6c5f663499a33bb876208d1a61c73c03b18f3f3552f2238eb9c9d0121929f659',
            '07732c55d152e18c88f00ddcba3d7c2d5d741eaf6e23b84a2fa3bdb973e5acc0', 12, 5, pair='collage'),
    Archive('patch.xp3', 'en', 274244,
            '0f66b12972cde88a10d91b66846abfb6bf6e491f92d89c94494fa3e9fd99d2cb',
            'fd7fe43ffa800bc345efa06a8a21b7411cea3226c41e215263d202ae87b6520f', 1, 15, pair='haze'),
    Archive('patch.xp3', 'en', 173852,
            '25d3f6ec60d815267d1cafeee69a2fddc3c87536f8ce979855ecd6f4d51eb707',
            '92bf1bfb8e76cfbab9ee806e278f363179fede980ea6bb51ca3eb98a807548e0', 3, 4, pair='cicadas'),
    Archive('data.xp3', 'ja', 2094747,
            '098d6602f0ac6ebbccebffbc7a16133849f821060fe1a8c00890baa505be0dc6',
            'fd713248830930ca027ce4bfe218c5f51c61c48708f45eee0342d937337d7bf3', 1, 57, True, pair='haze'),
    Archive('data.xp3', 'ja', 17674135,
            '28cbc9e09fb3ae059234cc75027283b2ea5399f02a621c3073634a0aba8a1656',
            'ee046d949b633f52e164ffc01cd1bd287763e42a7ae872ee963753ab3d5ebd78', 1, 112, roles=True, pair='soremata'),
    Archive('data.xp3', 'ja', 6078862,
            'bc9e44b14febd8fa434f5cdc3fcd8c91a0b4f1cdfe77e841b910be2a39705ff3',
            '3b3a73ebeddc0aae8d3a90fb3f303af9a00aeede48aa79d2c0e0d21a42ec621e', 11, 130, roles=True, pair='collage'),
    Archive('data.xp3', 'en', 71852381,
            'd03018a1c1d0311a966a23a3498c8c87d8cff6d490f00d6d20f65f499c6cb5f8',
            '3bde8963f3cc39862ceccb6e9da0470a7636aa1e940523ec512bd616ea7b5707', 19, 618, wide_wrap=True),
)
_STANDARD = ('standard-unprotected-v1', 'standard-unprotected-chain-v1')
_VARIANT = 'kag-unicode-v1'
_COLLAGE_UI = {
    ('3b3a73ebeddc0aae8d3a90fb3f303af9a00aeede48aa79d2c0e0d21a42ec621e', 'scenario/rclick_tjs.ks'):
        '2522e66e6e1307d35d028620ae8251569b6136e3330bc2216b388fc66cd7fcf5',
    ('07732c55d152e18c88f00ddcba3d7c2d5d741eaf6e23b84a2fa3bdb973e5acc0', 'rclick_tjs.ks'):
        'ab181bd58bee19266aa732c3c537789ae19025d0a021f430bc4a4a789fdc4773',
}

_IO_ARCHIVES = {
    '7311ba21c77f39b01b706ccedd58422af3f7da64c30b0440eb1b2c41a98ff271': 'ja',
    '42fdb6558db5342e2fc18ba3b4c14561bd13dbe497f4180a3523b4d2907d362f': 'en',
}
_IO_FILES = {
    'ja': {
        'AfterInit.tjs': ('io-ja-afterinit',
            '348cba600d5a191d61ef9a07ad9dd8e53a10ad66322e713c565e752700ee26a9'),
        'scenario/first.ks': ('io-ja-first',
            '8fbe186d9bb897ff5410a99ca3721612e10a4ae5343abfc1f3789728a2d44103'),
        'scenario/gvolume2.ks': ('io-ja-gvolume2',
            '605177de44a54c5c3c4bdf6d7583eae4163356d5a8e35b795ad18732ffc808c7'),
        'system/HistoryLayer.tjs': ('io-ja-historylayer',
            '0935c29d64cf103c2a53dc32073666ac7df2431c1620867a00c099e4d142884c'),
        'system/MainWindow.tjs': ('io-ja-mainwindow',
            '44e146bbfd3586e44083c2780b1773c8fafeba839f799236a3cd8ec8bb0cd371'),
        'system/Menus.tjs': ('io-ja-menus',
            '080f901dd318258880e78bfe951839936dd005e9c7d03f390c59d82cee5f5dae'),
        'system/YesNoDialog.tjs': ('io-ja-yesnodialog',
            '06fcfa6a39c4406ee6e75963c8e999064c68103c732a4186324ca7080d7b84ef'),
    },
    'en': {
        'first.ks': ('io-en-first',
            '4d537fe718b02f48bf676999e9867b279512fd8816b8be49a26beffd9cc03c36'),
        'MainWindow.tjs': ('io-en-mainwindow',
            'fb47f04cb5bed6c2c01496cc09335f1a6dfb452907365c7ea28a96d87abb7c8d'),
        'Menus.tjs': ('io-en-menus',
            'ec2f85a95342e4deb174bc01c1f74a0795afac9aa83ba588e98e502d583830b2'),
        'YesNoDialog.tjs': ('io-en-yesnodialog',
            '5eb9114f0e0cc11b108dfe32f0c454c60a5d0f767513bf8faff747e0c432998c'),
        'postscript.ks': ('io-en-postscript',
            'ae579977361dd6652f0f2d5425d5ef1621c0b9679d15c4d7e807fd9ce2c7a291'),
    },
}


# Additional literal attributes on already counted plain scripts.
_IO_INLINE = {
    'ja': {
        'scenario/about.ks': ('io-ja-about',
            '1e0df953c1ae0fc39b6944ab0738ba6f1dea89d40ea7ced0304eefe45da4c01b'),
        'scenario/eve.ks': ('io-ja-eve',
            'cd0d3d85ca60869f04b902b5869a4cac1615c72780c4b63c3d9fa8fb3fa93a11'),
    },
    'en': {
        'about.ks': ('io-en-about',
            'd2eb69533f0b28966900091ce512a5558041cb38e1c9d87164eedc9f377f8cf7'),
    },
}
_IO_PLANS = {
    'ja': '66e3200aa9667a3d2dff9d30682a5f142636d36fc2312d996b6a410f579405f2',
    'en': '943d387fe1d19831ec8420fdb60ab6d91ddc3a63c05b9397b45cace87fd9758f',
}


def io_fields(edition):
    return _IO_FILES.get(_IO_ARCHIVES.get(edition.digest), {})


_MENU_FILES = {
    '3bde8963f3cc39862ceccb6e9da0470a7636aa1e940523ec512bd616ea7b5707': {
        'system/HistoryLayer.tjs': ('ui-remembrance-en-historylayer',
            '3e3271b790f8aa63d6c36977850e53c70687e2ed11f0c51062ce6f747f2a3538'),
        'system/MainWindow.tjs': ('ui-remembrance-en-mainwindow',
            'd3de6b929ae2d537c4b62071b03bb3a6792fbc34cd1230b3d4242c86531d8f84'),
        'system/Menus.tjs': ('ui-remembrance-en-menus',
            'b9df3c510204ae37bc9e3315fac7b1d1868614c7515d155f50223198b98103a9'),
        'system/YesNoDialog.tjs': ('ui-remembrance-en-yesnodialog',
            '58d6d4d913476b8955f5ec875cfdf8d109068995aceb4cd88528d6198b2eb268'),
    },
    '07732c55d152e18c88f00ddcba3d7c2d5d741eaf6e23b84a2fa3bdb973e5acc0': {
        'HistoryLayer.tjs': ('ui-collage-en-historylayer',
            'e170aeb4fbb9815101cd78701d417bc34ce85004b7288883bc1f9a4456c486f3'),
        'MainWindow.tjs': ('ui-collage-en-mainwindow',
            '0d33b2c728e55eb2ab0ba97e05306fb8888f8041c1218f6b749c0228b8ded047'),
        'YesNoDialog.tjs': ('ui-collage-en-yesnodialog',
            '021e65ee26ddd650f68566e03a079d1ea13cc38fd8b5c80e46f6626269b96199'),
    },
    'fd7fe43ffa800bc345efa06a8a21b7411cea3226c41e215263d202ae87b6520f': {
        'MainWindow.tjs': ('ui-haze-en-mainwindow',
            'da8c0e92fc4cf49796ae0de9b0a1ae3bc5e517e285eb78e85feba1b91e48de1a'),
        'Menus.tjs': ('ui-haze-en-menus',
            'e33b6995ef550473b93b1001b75d6d81ce4409d38752674463b46699d4c0fa46'),
        'YesNoDialog.tjs': ('ui-haze-en-yesnodialog',
            '751b8e62337e3abd78bb02e171aa7f9a64294788c9363705ce4d1f1d66effbc0'),
    },
    '92bf1bfb8e76cfbab9ee806e278f363179fede980ea6bb51ca3eb98a807548e0': {
        'AfterInit.tjs': ('ui-cicadas-en-afterinit',
            '0a5e4094154acfb8f9136f68a098fc9ad64a06f16a9a95f92725d28e8482dc5f'),
        'MainWindow.tjs': ('ui-cicadas-en-mainwindow',
            '2ba4ebea5db092367d749667f4e5984841bcf0438ef3e7ca4e94ba3038564fe7'),
        'Override.tjs': ('ui-cicadas-en-override',
            'e9c6e850b768286bda14c5eff20c155c862d59df84747c79023484bfdef64a32'),
        'YesNoDialog.tjs': ('ui-cicadas-en-yesnodialog',
            'e636f15d817e9b4b0eb814e5e85c7acb50fdc4a00ad584dd1762b616191efd10'),
        'end_roll_g.ks': ('ui-cicadas-en-end-roll-g',
            '960d5648aa0179b968cdf537a7b8a82874a180f4d79f90feb31345715de94865'),
    },
    '3b3a73ebeddc0aae8d3a90fb3f303af9a00aeede48aa79d2c0e0d21a42ec621e': {
        'system/HistoryLayer.tjs': ('ui-collage-ja-historylayer',
            '45e946651aac8c0d05d80609d65e95d781d0f1d3f0eb8a09a048823dbf241621'),
        'system/MainWindow.tjs': ('ui-collage-ja-mainwindow',
            'edb2a129d495a6120d2eca66d2c7b4a189cf7553a89a81f2f7bd2e4a211ce25a'),
        'system/YesNoDialog.tjs': ('ui-collage-ja-yesnodialog',
            '04de76e42e156fa56ec265c679e320e8f084fd25f5f21f2785a3521f20239830'),
    },
    'fd713248830930ca027ce4bfe218c5f51c61c48708f45eee0342d937337d7bf3': {
        'system/HistoryLayer.tjs': ('ui-haze-ja-historylayer',
            '452c184f00a3ea4204f1771b174af30282bd8f9e6d192d64ff1edaff69961e75'),
        'system/MainWindow.tjs': ('ui-haze-ja-mainwindow',
            '42da186335e4ad3c40902dd9b0eea92316fc9f9dc5bbf8cbecba18a99806aa1b'),
        'system/Menus.tjs': ('ui-haze-ja-menus',
            '79c700b82846a404e8b5a7a62ae483fbdc8c93c3ebf15b00d7afcb5d8008fe4d'),
        'system/YesNoDialog.tjs': ('ui-haze-ja-yesnodialog',
            '526d2f06b61088c4d3b4b11b737961c61269f53df00a070ffd2cd5e5699cbf21'),
    },
    'ee046d949b633f52e164ffc01cd1bd287763e42a7ae872ee963753ab3d5ebd78': {
        'system/HistoryLayer.tjs': ('ui-soremata-ja-historylayer',
            '404d57f551fef4260cbffcd9bbf269000c9625d85520b13bd7b6911d08c01673'),
        'system/MainWindow.tjs': ('ui-soremata-ja-mainwindow',
            'ecad5c6a402bef905cc8b7f66bfd8eabfb9f953cd12f013a3ce7eecdf835e888'),
        'system/Menus.tjs': ('ui-soremata-ja-menus',
            '19a1b8110a90aef6773d3843225fa783aca1240706a8dc188aeaee49af13bec6'),
        'system/YesNoDialog.tjs': ('ui-soremata-ja-yesnodialog',
            'f9caf186402828862b47060514f6721a0d7462ccbf6f9da0a6780400a4d5c4a1'),
    },
}


_TRUE_CONTROLS = {
    'scenario/about.ks': ('ui-remembrance-en-controls',
        'bd65fdfae3c8bc9557a8bc1a11b5083a1155cb45df541151c7f669aabf5f45e3'),
    'scenario/extra.ks': ('ui-remembrance-en-controls',
        'fd14a3ca274e372ee62c282dd098a07c328d102ffa3227a6d98cfb3aebc5af73'),
    'scenario/first.ks': ('ui-remembrance-en-controls',
        'c68ff56c959b06ed2daf5c9508a19e24b75e5b7e38810c6a956e905bc55b3eb9'),
    'scenario/gallery.ks': ('ui-remembrance-en-controls',
        '4090ec518dd62252be841d1b4339611b418fefefc37748b81c833e33db9d2155'),
    'scenario/gvolume.ks': ('ui-remembrance-en-controls',
        '297d75a6a746159be0ccf040f1a0fce4e8cce043a3513786fd9e1ef1e6299f11'),
    'scenario/rclick_tjs5.ks': ('ui-remembrance-en-controls',
        '304334af70a77deac09915dad077d5cb7d2cab1aa8a472fc1f7d7e2e754ca68e'),
    'scenario/setting.ks': ('ui-remembrance-en-controls',
        '0bdb2f980b5e119f74f0a23709a52675e1b77c831e4a837818b41d95fcff48b3'),
    'system/Initialize.tjs': ('ui-remembrance-en-controls',
        'c22cd57bfa2231d8161baf79338e79e246e35142c1a2cea4919b2a56077ad071'),
}


def menu_fields(edition):
    return _MENU_FILES.get(edition.digest, {}) if edition.scripts else {}


def _fields(edition):
    fields = io_fields(edition) or menu_fields(edition)
    if fields and edition.pair == 'haze':
        return {name: (dialect.replace('-mainwindow', '-prompts'), digest)
                for name, (dialect, digest) in fields.items()}
    # The 11 wrap scripts and the 8 additional controls are included in
    # scripts. Each of the 4 single-layout menu documents counts separately.
    if edition.wide_wrap and fields:
        return {**fields, **_TRUE_CONTROLS}
    # This file already contributes one ordinary scenario. Bind its extra
    # title labels together with prose, without counting the document twice.
    if fields and edition.digest == '07732c55d152e18c88f00ddcba3d7c2d5d741eaf6e23b84a2fa3bdb973e5acc0':
        return {**fields, 'first.ks': ('ui-collage-en-first',
            'ffc60d2f9c348979958da64fca17cef8ba38f770ea5f36a16f69beb0f755665e')}
    return fields


_HAZE_STORY = {'en': 'first.ks', 'ja': 'scenario/first.ks'}
_CICADAS_EN = '92bf1bfb8e76cfbab9ee806e278f363179fede980ea6bb51ca3eb98a807548e0'
_CICADAS_MAIN = '08a0a22c34e79546a0fa991f2c81a9d3d00862859f9f1abd4b5cb887e5fb42d9'


def _io_rules(edition, rules):
    fields = _fields(edition)
    hits = [r for r in rules if r.kind == 'dialogue'
            and str(r.codec.config.get('dialect')).startswith(('io-', 'ui-'))]
    if any(r.codec.config.get('dialect') in {'io-ja-about', 'io-en-about', 'io-ja-eve'} for r in hits):
        from .kiri_reopen import layout
        return _IO_PLANS.get(_IO_ARCHIVES.get(edition.digest)) == layout(edition.path, rules)
    enriched = [r for r in rules if r.codec and r.codec.config.get('dialect') == 'cicadas-en']
    haze = [r for r in rules if r.codec and r.codec.config.get('dialect') in (
        'haze-en-quoted', 'haze-ja-quoted', 'ui-haze-en-prompts', 'ui-haze-ja-prompts')]
    if haze:
        if edition.pair != 'haze' or len(haze) != 2:
            return False
        scenario = [r for r in rules if r.kind == 'dialogue' and r not in hits]
        if (len(scenario) != 1 or scenario[0].pattern != _HAZE_STORY[edition.locale] or scenario[0].excludes
                or scenario[0].codec.config['dialect'] != f'haze-{edition.locale}-quoted'):
            return False
    if enriched:
        from .kiri_reopen import layout
        return (edition.digest == _CICADAS_EN and len(enriched) == 1
                and layout(edition.path, rules) == 'eae480f231b37fd34d665841e857b8415a844b84e6f55d05a55dad5d05ac21f0')
    # Existing projects retain the original plain and wrap dialects.
    story = any(r.kind == 'dialogue' and r.codec.config.get('dialect') == 'remembrance-quoted' for r in rules)
    if story and not edition.wide_wrap:
        return False
    if edition.wide_wrap:
        if story:
            scenarios = [r for r in rules if r.kind == 'dialogue' and r not in hits]
            if (len(scenarios) != 1 or scenarios[0].pattern != '*.ks'
                    or len(scenarios[0].excludes) != 14
                    or sha256('\n'.join(scenarios[0].excludes).encode()).hexdigest()
                    != '7fd1ece570a95f23415b5055a9c4436e7466741b53ebd5eedd740cf3d4130bc4'
                    or not hits):
                return False
        else:
            fields = _MENU_FILES.get(edition.digest, {})
    if (edition.pair == 'haze'
            and not any(r.codec.config['dialect'].endswith('-prompts') for r in hits)):
        fields = menu_fields(edition)
    if not hits:
        return True
    return (len(hits) == len(fields)
            and all(not r.excludes and r.pattern in fields
                    and fields[r.pattern][0] == r.codec.config['dialect'] for r in hits)
            and len({r.pattern for r in hits}) == len(fields))


_STOCK_POINTERS = {'plain-soremata-en-v1': 797750, 'plain-natsusemi-ja-v1': 6413984}


def reviewed_archive(path, size, head):
    for opt in _ARCHIVES:
        if (opt.variant in _STOCK_POINTERS and opt.path == path and opt.size == size
                and head.startswith(b'XP3\r\n \n\x1a\x8bg\x01')
                and int.from_bytes(head[11:19], 'little') == _STOCK_POINTERS[opt.variant]):
            return opt
    return None


def edited_projection(path, size, head, stream, check):
    """Only recognize a bounded original prefix, including its stock index.

    The XP3 codec still verifies the full original and every appended edit.
    No title, directory or name alone can authorize a projected variant.
    """
    if not head.startswith(b'XP3\r\n \n\x1a\x8bg\x01') or len(head) < 19:
        return None
    pointer = int.from_bytes(head[11:19], 'little')
    for ed in _ARCHIVES:
        if (ed.path != path or ed.variant not in _STOCK_POINTERS
                or not ed.size < pointer < size <= 256 * 1024**2):
            continue
        digest = sha256(head[:11] + _STOCK_POINTERS[ed.variant].to_bytes(8, 'little'))
        pos = 19
        while pos < ed.size:
            check()
            stream.seek(pos)
            chunk = stream.read(min(ed.size - pos, 1024**2))
            if not chunk or len(chunk) > ed.size - pos:
                return None
            digest.update(chunk)
            pos += len(chunk)
        if digest.hexdigest() == ed.digest:
            return ed
    return None


def _matches(edition, variant):
    return variant == edition.variant if edition.variant else variant in _STANDARD


_OVERLAPS = {'io': 3, 'collage': 5, 'haze': 15, 'soremata': 13, 'cicadas': 0}
_ART = ('.jpg', '.png', '.bmp', '.tlg')


def _key(name):
    return normalize('NFC', name.rsplit('/', 1)[-1]).casefold().rsplit('.', 1)[0]


def candidate(edition, member):
    if not edition.scripts:
        return member.casefold().endswith(_ART) and _key(member) not in edition.shadowed
    return member in _fields(edition) or member.casefold().endswith(('.ks', *_ART))


@dataclass(frozen=True)
class Pair:
    patch: Archive
    base: Archive

    def select(self, names):
        stems = frozenset(_key(n) for n in names if n.casefold().endswith(_ART))
        if len(stems) != self.patch.images:
            raise GameAssetError('ambiguous', 'Unexpected patch image names')
        return {self.patch.path: self.patch,
                self.base.path: replace(self.base, scripts=0, shadowed=stems,
                                        images=self.base.images - _OVERLAPS[self.base.pair])}


def _pair(candidates):
    if len(candidates) == 2:
        base, patch = sorted(candidates, key=lambda a: a.path)
        if (base.path == 'data.xp3' and base.locale == 'ja'
                and patch.path == 'patch.xp3' and patch.locale == 'en'
                and base.pair == patch.pair and base.pair in _OVERLAPS):
            return Pair(patch, base)
    return None


def choose(archives, paths, signatures):
    candidates = [s for s in _ARCHIVES if s.signature in signatures.values()]
    if not candidates:
        return None
    pair = _pair(candidates)
    if pair and len(archives) == 2 and set(paths.values()) == {'data.xp3', 'patch.xp3'}:
        known = {opt.path: opt for opt in candidates}
        if ({a[0] for a in archives} == known.keys()
                and all(identity['size'] == known[p].size and signatures.get(p) == known[p].signature
                        and spec.codec_id == 'vn_kirikiri:xp3' and _matches(known[p], spec.config.get('variant'))
                        for p, identity, spec, _ in archives)):
            return pair
    if len(candidates) == len(archives) == 1:
        selected, = candidates
        path, identity, spec, _ = archives[0]
        if (path == selected.path and identity['size'] == selected.size
                and signatures.get(path) == selected.signature
                and spec.codec_id == 'vn_kirikiri:xp3' and _matches(selected, spec.config.get('variant'))
                and not any(p != path and p.casefold().endswith(('.xp3', '.ks', '.tjs')) for p in paths.values())):
            return selected
    raise GameAssetError('ambiguous', 'Select a single reviewed KAG archive or a matched pair in its own folder')


def binding(edition, member, raw):
    if not candidate(edition, member):
        return None
    if field := _IO_INLINE.get(_IO_ARCHIVES.get(edition.digest), {}).get(member):
        dialect, expected = field
        if len(raw) > 128 * 1024 or sha256(raw).hexdigest() != expected:
            return None
        return Binding('dialogue', 'vn_kirikiri:kag', {'variant': _VARIANT, 'dialect': dialect})
    if edition.pair == 'haze' and member == _HAZE_STORY[edition.locale]:
        expected = ('5b1a5972f499859cd0009de66625501cbf9bf4da447f382d1e8dcce99612b1f8'
                    if edition.locale == 'en' else 'c69672f8b9291ce8a111275c8ce1262778601c63c64efcc0c297e16ff1a5c707')
        if len(raw) > 160 * 1024 or sha256(raw).hexdigest() != expected:
            return None
        return Binding('dialogue', 'vn_kirikiri:kag',
                       {'variant': _VARIANT, 'dialect': f'haze-{edition.locale}-quoted'})
    if edition.digest == _CICADAS_EN and member == 'scenario.ks':
        if len(raw) != 77765 or sha256(raw).hexdigest() != _CICADAS_MAIN:
            return None
        return Binding('dialogue', 'vn_kirikiri:kag', {'variant': _VARIANT, 'dialect': 'cicadas-en'})
    if field := _fields(edition).get(member):
        dialect, expected = field
        limit = 256 if dialect == 'ui-remembrance-en-mainwindow' else 160
        if len(raw) > limit * 1024 or sha256(raw).hexdigest() != expected:
            return None
        return Binding('dialogue', 'vn_kirikiri:kag', {'variant': _VARIANT, 'dialect': dialect})
    name = member.casefold()
    if name.endswith('.ks'):
        if (expected := _COLLAGE_UI.get((edition.digest, member))) is not None:
            if len(raw) > 128 * 1024 or sha256(raw).hexdigest() != expected:
                return None
            return Binding('dialogue', 'vn_kirikiri:kag', {'variant': _VARIANT, 'dialect': 'collage-ui'})
        dialect = 'labels' if edition.labels else 'wrap' if b'[wrap ' in raw else 'plain'
        if edition.wide_wrap:
            if not raw.startswith(b'\xff\xfe') or '[wrap text="'.encode('utf-16-le') not in raw:
                return None
            dialect = 'remembrance-quoted'
        if edition.roles and (b'[m][k]' in raw or edition.scripts == 1):
            dialect = 'roles'
        if edition.variant == 'plain-natsusemi-ja-v1' and b'[ps ' in raw:
            dialect = 'cicadas'
        return Binding('dialogue', 'vn_kirikiri:kag', {'variant': _VARIANT, 'dialect': dialect})
    if name.endswith('.jpg'):
        return Binding('image', 'vn_kirikiri:seven-days-jpeg-metadata',
                       {'format': 'jpeg', 'variant': 'kag-native-jpeg-v1'})
    if edition.variant == 'plain-natsusemi-ja-v1' and name.endswith('.tlg'):
        return Binding('image', 'vn_kirikiri:tlg5-rgba', {'variant': 'natsusemi-tlg6-v1'})
    if edition.wide_wrap and name.endswith('.tlg'):
        variant = ('tlg5-sds-rgb-opaque-v1' if raw.endswith(b'4:mode=6:opaque,') else
                   'tlg5-four-channel-straight-alpha-v1')
        return Binding('image', 'vn_kirikiri:tlg5-rgba', {'variant': variant})
    if name.endswith(('.png', '.bmp')):
        # The existing registered RasterImageCodec is format-selectable.
        return Binding('image', 'vn_kirikiri:png', {'format': name[-3:]})
    return None


def language(sources):
    tagged = any(r.codec.config.get('variant') == _VARIANT for s in sources for r in s.rules)
    if not tagged:
        marked = {opt.variant for opt in _ARCHIVES if opt.variant}
        if any(s.archive and s.archive.config.get('variant') in marked for s in sources):
            raise GameAssetError('lineage', 'Expected KAG dialogue for a reviewed archive')
        return None
    if len(sources) == 2:
        patch, base = sources
        pair = _pair([a for a in _ARCHIVES if a.digest in (patch.sha256, base.sha256)])
        if (pair and all(src.name == opt.path and src.sha256 == opt.digest
                         and src.archive.codec_id == 'vn_kirikiri:xp3'
                         and _matches(opt, src.archive.config.get('variant'))
                         for src, opt in ((patch, pair.patch), (base, pair.base)))
                and base.rules and all(r.kind == 'image' for r in base.rules)
                and any(r.kind == 'dialogue' for r in patch.rules)
                and any(r.kind == 'image' for r in patch.rules)
                and language((patch,)) == 'en'):
            return 'en'
    if len(sources) == 1:
        source, = sources
        for opt in _ARCHIVES:
            if (source.name == opt.path and source.sha256 == opt.digest
                    and source.archive.codec_id == 'vn_kirikiri:xp3'
                    and _matches(opt, source.archive.config.get('variant'))
                    and _io_rules(opt, source.rules)
                    and all(r.codec.codec_id == 'vn_kirikiri:kag' and r.codec.config.get('variant') == _VARIANT
                            for r in source.rules if r.kind == 'dialogue')):
                return opt.locale
    raise GameAssetError('lineage', 'Unrecognized KAG source or mixed archive plan')
