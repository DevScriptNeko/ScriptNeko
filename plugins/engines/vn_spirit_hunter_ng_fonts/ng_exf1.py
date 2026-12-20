# SPDX-License-Identifier: GPL-3.0-only
"""SDK archive for the five independently verified NG U+0041 alpha masks."""

from hashlib import sha256

from plugins.vn_death_mark_exgr.death_mark1_exgr_zip import aliases
from plugins.vn_death_mark_exgr.native_exf1 import GLYPH, exact_glyph, read as read_font
from plugins.vn_spirit_hunter_ng_bra import ng_bra_archive as bra
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError


ARCHIVE_ID = 'vn_spirit_hunter_ng_fonts:system-exf1-alpha'
VERSION = '1.0.0'
VARIANT = 'spirit-hunter-ng-system-exf1-verified-alpha-v1'
KEY_CODE = 0x41
CARRIERS = {
    'System.bra': (10_674_582, '3856bbbc08c37c4adf5208b1d417b334ad5c4c1301fdfe78a7d84e373fa4f08f'),
    'SystemJP.bra': (12_214_263, 'dd9aea461cfa2d63ee4a74fbb1ed785880688def2eb4f46f2692a4fad44574ca'),
}
MAP_PINS = {
    'table_sjis2uni.tbl': 'dbcd8985be4f70b570a0415c6bcc80edf3993792866f9b05e14c3ba2580ab64d',
    'table_uni2sjis.tbl': 'fe73969bc179b52cf91a303f763f02b545175d649f8f01c202342b6dd1074da7',
}
DEBUG = (3_894_072, 264_887, 265_217, '4f545ce5145d32968a6706360db3f8fde2884b4d8e57d9d745e1aa22f16bd893')
FONTS = {
    'System.bra': {
        'fontdata_fontdata01.exp': (10_098_221, 274_467, 275_459, '0fac518006dad5d846f2fab1afb74adfe69bb21d5ff11e096a28a6880ebeb4e6'),
        'fontdata_fontdata02.exp': (6_967_544, 269_140, 269_790, '4372e9293c5e45951e05ccab029e85e5282be2b6658e978543ede54721356c1a'),
        'fontdata_fontdata_debug.exp': DEBUG,
    },
    'SystemJP.bra': {
        'fontdata_fontdata01.exp': (12_886_322, 273_267, 273_795, '0cf9f799ec591cef9357719bda5a2790873bfafcbb903a74355651cc314e4313'),
        'fontdata_fontdata_debug.exp': DEBUG,
    },
}


def require(value, detail):
    if not value:
        raise GameAssetError('variant', detail)


def test_font(raw, specification):
    size, begin, end, exact = specification
    require(len(raw) == size, 'NG EXF1 font size changed')
    try:
        glyph = exact_glyph(read_font(raw), KEY_CODE)
    except ValueError as error:
        raise GameAssetError('variant', str(error)) from error
    integrity = sha256(raw[:begin])
    integrity.update(memoryview(raw)[end:])
    require((glyph.begin, glyph.end) == (begin, end) and integrity.hexdigest() == exact,
            'NG EXF1 source may change only the approved U+0041 alpha mask')
    return glyph


def selected(source, carrier):
    state = bra.index(source, system=True)
    by_name = {entry.name: entry for entry in state.entries}
    require(set(FONTS[carrier]) | MAP_PINS.keys() <= by_name.keys(), 'NG EXF1 expected members are absent')
    for name, pin in MAP_PINS.items():
        require(sha256(bra.body(source, by_name[name])).hexdigest() == pin, 'NG system character map changed')
    return state, {name: by_name[name] for name in FONTS[carrier]}


class NgExf1Archive:
    api_version = 1
    codec_id = ARCHIVE_ID
    version = VERSION
    can_write = True

    def validate_config(self, config):
        if set(config) != {'variant', 'carrier'} or config['variant'] != VARIANT or config['carrier'] not in FONTS:
            raise GameAssetError('config', 'Choose the exact supported NG system font carrier')

    def inspect(self, source, config):
        self.validate_config(config)
        carrier = config['carrier']
        state, by_name = selected(source, carrier)
        members = []
        for name, entry in by_name.items():
            glyph = test_font(bra.body(source, entry), FONTS[carrier][name])
            key = name.removesuffix('.exp')
            members.append(ArchiveMember(key, f'{key}-U+0041.exfalpha', GLYPH.size + glyph.end - glyph.begin))
        return ArchiveIndex(self.codec_id, tuple(members), (carrier, state, by_name))

    def checked(self, source, prior, config):
        self.validate_config(config)
        require(type(prior) is ArchiveIndex and prior.codec_id == self.codec_id, 'Expected the exact NG font archive snapshot')
        carrier, state, names = prior.state
        require(carrier == config['carrier'] and bra.index(source, system=True) == state, 'NG font archive source changed')
        return carrier, state, names

    def read_member(self, source, prior, key, output, config):
        carrier, _, names = self.checked(source, prior, config)
        prior.member(key)
        name = key + '.exp'
        raw = bra.body(source, names[name])
        glyph = test_font(raw, FONTS[carrier][name])
        value = raw[glyph.begin - GLYPH.size:glyph.end]
        require(not aliases(source, output) and not bra.length(output) and output.write(value) == len(value), 'NG font mask output failed')

    def rebuild(self, source, prior, replacements, output, config):
        carrier, state, names = self.checked(source, prior, config)
        require(not aliases(source, output), 'NG font rebuild output must be independent')
        updates = {}
        for key, stream in replacements.items():
            prior.member(key)
            name, entry = key + '.exp', names[key + '.exp']
            stock = bra.body(source, entry)
            glyph = test_font(stock, FONTS[carrier][name])
            descriptor = glyph.begin - GLYPH.size
            native = stock[descriptor:glyph.end]
            require(not aliases(source, stream) and not aliases(output, stream) and bra.length(stream) == len(native),
                    'NG font replacement requires the exact independent glyph extent')
            stream.seek(0)
            donor = bra.read(stream, len(native))
            require(donor[:GLYPH.size] == native[:GLYPH.size], 'NG font glyph metrics changed')
            if donor != native:
                updates[entry.key] = stock[:glyph.begin] + donor[GLYPH.size:] + stock[glyph.end:]
        bra.rebuild(source, state, updates, output, system=True)
