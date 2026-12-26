# SPDX-License-Identifier: GPL-3.0-only
"""Exact, unmodified plain XP3 editions using existing standalone providers.

The index signatures select a static parser. A full digest must subsequently
match before a package trial can publish an import plan. No game code runs.
"""
from hashlib import sha256

from scriptneko.game_assets.contracts import GameAssetError

from .model import Binding


# File name -> native size, directory signature, stock file SHA-256.
_CHRONO = {
    'Data.xp3': (1887121650, 'cd4925052b8fccbec43b835cdc406bbdf1116ffa7005df6d9ce8dffeecf22b6c',
                 'bd416a5fd48c97a4f0920356bdeb6a8fb2948470b9e04609ad0955f14be4731b'),
    'face.xp3': (1493388018, '04a58ae8daf8fec2374ef3205af113320d9dea7e693b0f20b7c16e7e961fe456',
                 '0bc7645ca4f788df0d619f57cb0e032296f1a76fe2ffdf6e9c0033b13f0d4c73'),
    'others.xp3': (1614223038, 'd1254d8f5010d9b985aa80b54cd64455478b7feb70d244ab70eec192323408d8',
                   '7ae7c88f435ec8f4c499ea09931a5b421cceaf09f949d2f03f22ff9097447f19'),
    'rule.xp3': (1186059821, 'c675edbaf3bffd8c9d4b27f4b500655ed3a42369db43ee060e21bea7f7284e42',
                 '418c722ff7bf5a9aa3823ff5ec6c696c769bc27e9300919341c0ee8bec4bc741'),
}
_SEVEN = {
    'data.xp3': (1256727277, 'bf19ed646bd3994b898e20c89f309d187677c7771d4fe91d26d63067fc156a81',
                 '743027e7084e2ad402a03f9b5bdbb35377a6a36af0c443191b73f28f137a4f75'),
    'video.xp3': (1021680479, 'f34e9e392c694a56de2630b01b05d1860882d5ca13f0303f6412348141d51d5a',
                  'fe9d9dbeba49791cbdccc604eefeb2de064995915a7648d6b46d3f38c8a26e61'),
    'voice.xp3': (1043234101, 'c9e1f2c5269235a2adf0c733a9126b339362c849e8bb05acd68a2426bd2c3601',
                  'c91b4df2804fda0bc6b69c9ecaccae94fb69bdbcf5c946fcfc146496261b2ac3'),
}
_LAYOUTS = {'chrono': _CHRONO, 'chrono-zh': _CHRONO, 'seven-en': _SEVEN, 'seven-ja': _SEVEN}

_PREFIX = 'vn_kirikiri:'
_UI = _PREFIX + 'chrono-jotter-direct-ui'
_ADJACENT = _PREFIX + 'chrono-jotter-adjacent-and-foreground-roles'
_ANONYMOUS = _PREFIX + 'chrono-jotter-anonymous-and-exact-roles'
_GAMEPLAY = _PREFIX + 'seven-days-en-voiced-gameplay-lines'
_PAIRED = _PREFIX + 'seven-days-ja-paired-display'
_RUBY = _PREFIX + 'seven-days-ja-paired-ruby-context-exact-anchors'
_EMPTY = _PREFIX + 'seven-days-ja-exact-empty-ruby'
_LAYERS = _PREFIX + 'seven-days-psd-layer-rgba'
# Only independent stock fields. The boot title requires a paired edit
# of the refresh path and is not exposed by this direct archive adapter.
_SEVEN_EN_UI = {
    'gsys/macro.ks': (_PREFIX + 'seven-days-en-speaker-captions', 'speaker-captions'),
    'gsys/SystemConfig.tjs': (_PREFIX + 'seven-days-en-dynamic-config-ui', 'seven-days-en-dynamic-config-ui-v1'),
    'gsys/scn/ExtHistoryLayer.ks': (_PREFIX + 'seven-days-en-window-ui', 'history-close-hint'),
}
_SEVEN_DISPLAY = 'seven-days-stock-ui-v1'
# These alerts have one fixed source language, regardless of the runtime UI.
_SEVEN_MESSAGES = {
    'gsys/AfterInit.tjs': ('d8d0bbaf65dec4ad1f4710edf1550532b9967bfacec16d2d75efcb225f23e57b',
        {'seven-ja': 'ja-copy'}),
    'gsys/Override.tjs': ('7826fac65962a53dc4fb721223a46870473c4e3453e52c243a2e33475bddbf29',
        {'seven-ja': 'ja-audio'}),
    'system/Initialize.tjs': ('8447d0289110c5498430371e5d5adc2eed14c3b4b40ad5d6422e2b2220f890f6',
        {'seven-en': 'en-launch'}),
    'system/MainWindow.tjs': ('d5c74761ed78cebdd0305ec5e42220d6977887641f5f478a17108aed64fbe3fe',
        {'seven-ja': 'ja-save-errors'}),
}
_SEVEN_FIELDS = {
    **_SEVEN_MESSAGES,
    'gsys/custom.ks': ('9719e1a3ecac6a6957c104a91481c72799c0c12bbfcdf8e4777cc6e7fd7eb8a5',
                       {'seven-ja': 'ja-choice', 'seven-en': 'en-choice'}),
    'gsys/scn/bookmark.ks': ('cb55a8d9f89643a3d7ba065b069f28d60ab8d0a06470132e624d05a327f3c109',
                             {'seven-ja': 'ja-page', 'seven-en': 'en-page'}),
    'gsys/scn/ExtHistoryLayer.ks': ('d5b5e8b37fce274127da44939de950efadcc63a348ceef6ae3ae62fea01714b7',
                                   {'seven-ja': 'ja-history'}),
    'gsys/SystemConfig.tjs': ('bb6ced91e2cbf0c76e2dd7f7da9bef8e9d45db2c1a0c3077970917c07e71f415',
                              {'seven-ja': 'ja-config'}),
}
# New imports include the shared chapter lookup and active save tooltips.
# Existing project plans retain the original independent projections.
_SEVEN_SAVES = {'gsys/scn/bookmark.ks': 'bookmark', 'gsys/SystemConfig.tjs': 'options'}


def save_dialect(stock, member):
    if stock in ('seven-en', 'seven-ja') and member in _SEVEN_SAVES:
        return stock[-2:] + '-' + _SEVEN_SAVES[member]
    return None


JA_IDS = frozenset((_PAIRED, _RUBY, _EMPTY))
CHRONO_IDS = frozenset((_UI, _ADJACENT, _ANONYMOUS, _UI + '-role-extras', _PREFIX + 'kag'))
SEVEN_EN_IDS = frozenset({_GAMEPLAY} | {value[0] for value in _SEVEN_EN_UI.values()})
EN_IDS = CHRONO_IDS | SEVEN_EN_IDS
DIALOGUE_IDS = EN_IDS | JA_IDS
IMAGE_IDS = frozenset((_LAYERS,))


def detect(archives, paths, source_locale, result, signatures):
    """Refuse competing sources or language ambiguity for a recognized edition."""
    # A patched or absent story alongside a known sibling must not fall
    # back to the generic single-language scanner.
    observed = {p: (identity['size'], signatures.get(p)) for p, identity, _, _ in archives}
    matches = [layout for layout in (_CHRONO, _SEVEN)
               if any(observed.get(p) == meta[:2] for p, meta in layout.items())]
    if not matches:
        return None
    layout = matches[0]
    if (len(matches) != 1 or len(archives) != len(layout) or result.conflicts or any(result.issues.values())
            or {p for p in paths.values() if p.casefold().endswith('.xp3')} != layout.keys()
            or any(p.casefold().endswith(('.ks', '.tjs')) for p in paths.values())
            or observed != {p: meta[:2] for p, meta in layout.items()}):
        result.issues['ambiguous'] += 1
        return 'refused'
    languages = ('en', 'zh-CN') if layout is _CHRONO else ('en', 'ja')
    result.languages.update(languages)
    if source_locale not in languages:
        result.issues['language_variant' if source_locale else 'source_language'] += 1
        return 'refused'
    if layout is _CHRONO:
        return 'chrono-zh' if source_locale == 'zh-CN' else 'chrono'
    return 'seven-' + source_locale


def validate(stock, path, digest):
    if stock is None:
        return
    metadata = _LAYOUTS.get(stock, {}).get(path)
    if metadata is None or metadata[2] != digest:
        raise GameAssetError('source_changed', 'The native XP3 file does not match the detected edition')


def candidate(stock, path, member):
    if stock == 'chrono-zh' and path == 'Data.xp3':
        return member.casefold().endswith('.ks') or member in CHRONO_ZH
    if stock == 'chrono' and path == 'Data.xp3':
        return member.casefold().endswith('.ks') or member in ('system/Menus.tjs', 'macro/systemstring.tjs')
    return (stock in ('seven-en', 'seven-ja') and path == 'data.xp3'
            and (member.casefold().endswith(('.ks', '.psd', '.psb'))
                 or (member in _SEVEN_FIELDS and (member not in _SEVEN_MESSAGES or stock in _SEVEN_MESSAGES[member][1]))
                 or (stock == 'seven-en' and member in _SEVEN_EN_UI)))


def _scenarios(stems):
    return frozenset('scenario/' + stem + '.ks' for stem in stems.split())


# The main story and the supplemental Chinese material are separate projects.
_PROMPT_SHA256 = '4a1ef7a4772a634e01fee720e608db34ae9e7657c497f2b686e510769855feb7'
# Supplementary files only. The installed English story has no proved
# Simplified Chinese counterpart. Preserve the two near-duplicate paths.
CHRONO_ZH = {
    'macro/systemstring.tjs': _PROMPT_SHA256,
    'system/Menus.tjs': '32773bff077b375b2b018d3a561cc643fc3d36ab509cbc0ed67c03ead4b735b4',
    'scenario/asainn.ks': 'efa357a2ec0e1d02941cb9bb5ff54e095041d8e655335d64575dcca47c7e0b69',
    'scenario/taketoya.ks': '428ec23f6f305bbe16b9d683409db0bcbd768cd15d2c088393414a8ea7362fd6',
    'scenario/test.ks': '5c46273c63d2f6150ee014bd575a94607e81de4fe9ffbd801652d4564a8da923',
    'scenario/yorukoi.ks': '976224b14395e99a9aa544198c7273a86c248b4d8f697e14c14965826328c6eb',
}


def chrono_zh_binding(name):
    if name not in CHRONO_ZH:
        return None
    mode = {'macro/systemstring.tjs': 'system-string-zh-cn', 'system/Menus.tjs': 'selection-menu'}.get(name, 'script')
    codec = _UI + '-role-extras' if mode == 'script' else _UI
    return Binding('dialogue', codec, dict(encoding='utf-16-le', variant='chrono-direct-interface-literals-v1',
                                           mode=mode, body='anonymous' if mode == 'script' else 'none'))


_ADJ = _scenarios('1-3-pro2 1-4-in1 2-1-pro1 2-2-pro1 2-2-pro2 2-2-re 2-5-re ⑥')
_UI_ADJ = _scenarios('1-5-my 2-2-in1 2-5-my lastreback rtest ②')
_EXTRA_ADJ = _scenarios('1-1-pro1 1-1-pro2 1-1 1-2 1-3-pro1 1-3 1-4-in2 1-4 1-5-re 1-5 1-6 '
                        '2-1-1 2-1-pro2 2-1 2-2 2-3-1 2-3 2-4-1 2-4 2-5-1 2-5 2-6 ④-1 ④-2 ⑤ ⑦')
_EXTRA_ANON = _scenarios('4-1 ③ ④ ⑧')
_UI_ANON = 'scenario/prologue.ks'


# New EN plans retain explicit paths for these projections. The archive
# digest is always required before a profile can be issued or restored.
CHRONO_NAMES = 'macro/macro_name.ks'
_NAME_SHA = 'b25dbef3503bc748cc3f6ca69de3f2df2092be213f8b2a872f9c1b0cff54baef'
_CHRONO_EFFECTS = _scenarios('1-1-pro1 1-1-pro2 1-1 1-2 1-3 3-1 ③ ⑥ ⑧')
CHRONO_NEW = _CHRONO_EFFECTS | {CHRONO_NAMES}
# Keep the six adjacent routes together. This replaces one scanner trial
# rather than adding a thirteenth witness to Data.xp3.
CHRONO_FLAGS = _scenarios('1-1-pro1 1-1-pro2 1-2 1-3-pro1 1-3 ⑥')
CHRONO_PAGES = {
    'scenario/1-1.ks': '2e74cca89ee6bf4b571d8e89f061a5748b6c4c7f630bbb4606a3b5202828fe80',
    'scenario/2-1.ks': 'fe313fdeab7a93a2aa672337a427d93bb6f08968f7e24d8fbe71d8d6d12965a3',
    'scenario/3-1.ks': '0fc416d86467c44596594ece209754aa7aab743f8053347e742dbe6319d0840f',
    'scenario/4-1.ks': '56b059e90535a1adf6037f56f1165bef2a81d6faa374abb8c2ee727834d0f1e8',
    'scenario/prologue.ks': '5dd3190e021443e9e7ed486581ab9a68b2ccbdcf55164e6b61a5e032a8302153',
}


def chrono_display(member, *, chapters=False, flags=False):
    if flags and member in CHRONO_FLAGS:
        return Binding('dialogue', _UI + '-role-extras', dict(encoding='utf-16-le',
                       variant='chrono-direct-interface-literals-v1', mode='script-flags', body='adjacent'))
    if chapters and member in CHRONO_PAGES:
        return Binding('dialogue', _UI + '-role-extras', dict(encoding='utf-16-le',
                       variant='chrono-direct-interface-literals-v1', mode='chapter', body='anonymous'))
    if member not in CHRONO_NEW:
        return None
    config = dict(encoding='utf-16-le', variant='chrono-direct-interface-literals-v1')
    if member == CHRONO_NAMES:
        return Binding('dialogue', _UI, dict(config, mode='nameplates', body='none'))
    body = 'anonymous' if member in _EXTRA_ANON or member == 'scenario/3-1.ks' else 'adjacent'
    return Binding('dialogue', _UI + '-role-extras', dict(config, mode='script-effects', body=body))


def _chrono(member):
    config = {'encoding': 'utf-16-le'}
    if member == 'main/about.ks':
        return Binding('dialogue', _PREFIX + 'kag', dict(config, variant='kag-text-v1'))
    if member in _ADJ:
        return Binding('dialogue', _ADJACENT, dict(config, variant='chrono-adjacent-speaker-v1'))
    if member == 'scenario/3-1.ks':
        return Binding('dialogue', _ANONYMOUS, dict(config, variant='chrono-exact-anonymous-kag-v2'))
    if member in _UI_ADJ or member == _UI_ANON:
        codec = _UI
    elif member in _EXTRA_ADJ or member in _EXTRA_ANON:
        codec = _UI + '-role-extras'
    else:
        return None
    body = 'anonymous' if member in _EXTRA_ANON or member == _UI_ANON else 'adjacent'
    return Binding('dialogue', codec, dict(config, variant='chrono-direct-interface-literals-v1',
                                           mode='script', body=body))


# Only the independently supported branch codecs. Projected package
# providers that require linked data cannot be used on archive bytes.
_DISPLAY = _scenarios('01-サクラ特典なし 03-マリ特典なし 04-イチル特典なし 07-千夜子特典なし '
                      'みつき戦 シズク戦 デビルロボ戦 戦闘 戦闘2 紫戦 魔王戦')
_CONTEXT = _scenarios('00-プロローグ 00-プロローグ２ 00-プロローグ３ 00-プロローグ４ 00-プロローグ５ '
                      '00-プロローグ６ 00-プロローグ７ 01-サクラ 01-サクラ２ 02-コトハ 02-コトハ特典なし '
                      '03-マリ 03-マリ２ 04-イチル 05-シズク 05-シズク特典なし 06-ネネ 07-千夜子 07-千夜子３ '
                      '08-ゼロ 09-紫特典なし 09-紫色の封筒篇 09-紫色の封筒篇２ 09-紫色の封筒篇３ test 紀伊国屋戦')
_EMPTY_RUBY = 'scenario/07-千夜子２.ks'
_STORIES = _DISPLAY | _CONTEXT | {_EMPTY_RUBY}
_LAYER_FILES = frozenset(('fgimage/マリa_涙（目閉じ）.psd', 'fgimage/マリd_髪下し.psd',
                          'image/extra/cg_cf@frame%layer.psd', 'image/system/load.psb', 'image/system/save.psb'))


def binding(stock, path, member, raw, *, include_saves=False, include_chrono=False):
    if not candidate(stock, path, member):
        return None
    if stock == 'chrono-zh':
        if member in CHRONO_ZH and sha256(raw).hexdigest() == CHRONO_ZH[member]:
            return chrono_zh_binding(member)
        return None
    if stock == 'chrono':
        if include_chrono and member in CHRONO_FLAGS:
            return chrono_display(member, flags=True)
        if include_chrono and member in CHRONO_PAGES:
            if sha256(raw).hexdigest() != CHRONO_PAGES[member]:
                return None
            return chrono_display(member, chapters=True)
        if include_chrono and member in CHRONO_NEW:
            if member == CHRONO_NAMES and sha256(raw).hexdigest() != _NAME_SHA:
                return None
            return chrono_display(member)
        if member == 'macro/systemstring.tjs' and sha256(raw).hexdigest() == _PROMPT_SHA256:
            return Binding('dialogue', _UI, {'encoding': 'utf-16-le', 'variant': 'chrono-direct-interface-literals-v1',
                                            'mode': 'system-string-en', 'body': 'none'})
        return _chrono(member)
    if member in _LAYER_FILES:
        return Binding('image', _LAYERS, {'variant': 'seven-days-psd-psb-layer-local-rgba-v1'})
    if member in _SEVEN_FIELDS:
        expected, options = _SEVEN_FIELDS[member]
        extended = save_dialect(stock, member) if include_saves else None
        if stock in options or extended:
            if len(raw) > 512 * 1024 or sha256(raw).hexdigest() != expected:
                return None
            return Binding('dialogue', _PREFIX + 'kag', {'variant': _SEVEN_DISPLAY, 'dialect': extended or options[stock]})
    if stock == 'seven-en' and member in _SEVEN_EN_UI:
        codec, variant = _SEVEN_EN_UI[member]
        return Binding('dialogue', codec, {'variant': variant})
    if member not in _STORIES:
        return None
    if include_saves:
        # New stock imports also have pinned Japanese literals and speaker
        # witnesses. Legacy readers continue to use their original variants.
        return Binding('dialogue', _GAMEPLAY if stock == 'seven-en' else _RUBY,
                       {'variant': 'seven-days-stock-' + stock[-2:] + '-marks-v1'})
    if stock == 'seven-en':
        return Binding('dialogue', _GAMEPLAY, {'variant': 'seven-days-en-voiced-gameplay-lines-v1'})
    if member == _EMPTY_RUBY:
        return Binding('dialogue', _EMPTY, {'variant': 'seven-days-ja-exact-empty-ruby-v1'})
    if member in _DISPLAY:
        return Binding('dialogue', _PAIRED, {'variant': 'seven-days-ja-paired-display-v1'})
    return Binding('dialogue', _RUBY, {'variant': 'seven-days-ja-paired-opaque-ruby-context-exact-anchors-v3'})
