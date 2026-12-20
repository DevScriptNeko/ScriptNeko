# SPDX-License-Identifier: GPL-3.0-only
"""Rebuild one language slot while copying the unchanged plain ZIP records."""

from collections.abc import Mapping
from hashlib import sha256

from scriptneko.sdk import ArchiveIndex

from . import raw_zip
from .compact_zip import SIZE, STOCK
from .zip_locale import MAX_EXPANDED, MAX_MEMBER, MAX_SOURCE, MoonLocaleZip, alias, archive, body, bounded_bytes, emit, fail


CODEC = 'vn_moon_locale:language-zip-menus'
VARIANT = 'moon-lang-zip-menus-v1'
SLOTS = ('de','zh-CN','es','sk','ko','ru','pt-BR','pl','it','fr','tr')


def dialogue_name(slot):
    return f'lang/{slot}/lang.rxdata'


def admitted(slot, name):
    if slot not in SLOTS:
        return False
    suffixes = ('.png','.jpg','.jpeg') if slot=='pt-BR' else ('.png',)
    return name in (dialogue_name(slot),f'lang/{slot}/meta.rxdata') or name.startswith(f'lang/{slot}/') and name.endswith(suffixes)


class MenuLocaleZip(MoonLocaleZip):
    codec_id = CODEC

    def validate_config(self, config):
        if (not isinstance(config, Mapping) or set(config)!={'variant','slot'} or config['variant']!=VARIANT
                or config['slot'] not in SLOTS):
            fail('config','Choose one exact plain To the Moon language slot')

    def index(self, raw):
        raw_zip.layout(raw)
        native=super().index(raw)
        return ArchiveIndex(CODEC,native.members,native.state)

    def rebuild(self, source, index, replacements, output, config):
        stock,registered=self.checked(source,index,config)
        if len(stock)!=SIZE or sha256(stock).hexdigest()!=STOCK:
            fail('edition','The original plain To the Moon lang.dat fingerprint differs')
        if alias(source,output) or not isinstance(replacements,Mapping):
            fail('stream','Plain slot rebuild requires distinct source and output streams')
        changes={}
        total=0
        with archive(stock) as (original,_):
            for key,stream in replacements.items():
                if type(key) is not str or alias(source,stream) or alias(output,stream):
                    fail('stream','Invalid plain slot replacement or alias')
                member=registered.member(key)
                if not admitted(config['slot'],member.name):
                    fail('variant','The selected slot only admits its own native dialogue, menu and raster entries')
                value=bounded_bytes(stream,MAX_MEMBER)
                total+=len(value)
                if total>MAX_EXPANDED:
                    fail('limit','Plain slot replacements exceed the aggregate budget')
                if value!=body(original,original.getinfo(member.name)):
                    changes[member.name]=value
        content=raw_zip.rebuild(stock,changes)
        if bounded_bytes(source,MAX_SOURCE)!=stock:
            fail('conflict','The plain source ZIP changed during rebuilding')
        with archive(content) as (reread,_):
            if any(body(reread,reread.getinfo(name))!=value for name,value in changes.items()):
                fail('integrity','The native plain ZIP did not reopen the authored changes')
        emit(output,content)
