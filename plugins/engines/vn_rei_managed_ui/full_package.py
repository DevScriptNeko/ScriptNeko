# SPDX-License-Identifier: GPL-3.0-only
"""Combine the exact Rei serialized menu with the existing Unity texture package."""

from io import BytesIO

from plugins.vn_rei_fixed_ui.rei_fixed_ui import ReiFixedUI, legitimate, SPACER
from plugins.vn_rei_fixed_ui.rei_fixed_scope import ASSET, FIELDS, SIZE, STOCK
from plugins.vn_unity_container.archive import _aliases, _size, _write
from plugins.vn_unity_container.mixed_package import MixedSerializedTexturePackageCodec
from plugins.vn_unity_container.snapshot import same
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit


ID = 'vn_rei_managed_ui:serialized-menu-and-textures'
MENU = 'menu/exact-bilingual-labels'


def projected_size(locale):
    return sum(last-first for _,first,last in FIELDS[locale])


class ProjectedMenu(ReiFixedUI):
    format_id = 'vn_rei_managed_ui:serialized-menu-fields'

    def parse(self, raw, config):
        self.validate_config(config)
        fields=FIELDS[config['locale']]
        if type(raw) is not bytes or len(raw)!=projected_size(config['locale']):
            raise FormatError('size','Use the exact set of native menu fields.')
        units=[]
        cursor=0
        try:
            for path_id,start,stop in fields:
                size=stop-start
                value=raw[cursor:cursor+size].decode('utf-8')
                if not legitimate(value):
                    raise FormatError('literal','Expected a plain native menu field.')
                units.append(Unit(f'ui-{path_id}',value,order=len(units)))
                cursor+=size
        except UnicodeError as error:
            raise FormatError('encoding','The native menu field is not valid UTF-8.') from error
        return Document(self.format_id,raw,tuple(units),None)

    def render(self, document, targets, config):
        original=self.parse(document.raw,config)
        if original!=document or targets.keys()-{row.key for row in original.units}:
            raise FormatError('keys','Keep the original native menu identities.')
        selected=[]
        for row in original.units:
            value=targets.get(row.key,row.source)
            if not legitimate(value):
                raise FormatError('literal','Use a plain menu field without markup or control characters.')
            old,new=(item.encode('utf-8').split(SPACER) for item in (row.source,value))
            if list(map(len,old))!=list(map(len,new)):
                raise FormatError('size','Keep the original UTF-8 width and separators.')
            selected.append(SPACER.join(new))
        return b''.join(selected)


class ReiPackage:
    api_version, version, codec_id, can_write, batch_read_api_version = 2, '1.0.0', ID, True, 1

    def __init__(self, cancellation=None):
        self.textures = MixedSerializedTexturePackageCodec(cancellation)
        self.menu = ProjectedMenu()

    def validate_config(self, config):
        self.textures.validate_config(config)
        if (config['asset_file'] != ASSET or tuple(config['resource_files']) != (ASSET+'.resS',)
                or config['unity_version'] != '2019.4.36f1' or config.get('resource_aliases')):
            raise GameAssetError('config', 'Use the exact Rei menu and texture carriers.')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        self.textures.validate_context(config, context=context)
        if context.source_locale not in FIELDS:
            raise GameAssetError('locale', 'Choose English or Japanese for this game edition.')

    def inspect(self, sources, config, *, context):
        self.validate_context(config, context=context)
        base = self.textures.inspect(sources, config, context=context)
        directory=base.state.asset_index
        records={member.state.path_id:member.state for member in directory.members if member.state.class_id==114}
        for positions in FIELDS.values():
            for path_id,first,stop in positions:
                record=records.get(path_id)
                if record is None:
                    raise GameAssetError('edition','A pinned Rei menu object is absent.')
                start=directory.state.data_offset+record.relative_offset
                if not start<=first<stop<=start+record.size:
                    raise GameAssetError('edition','The pinned menu field moved outside its native object.')
        locale=context.source_locale
        return ArchiveIndex(ID, (*base.members, ArchiveMember(MENU, MENU, projected_size(locale))), base)

    def checked(self, sources, index, config, context):
        fresh = self.inspect(sources, config, context=context)
        if (type(index) is not ArchiveIndex or not same(fresh, index) or any(
                index._members_by_key.get(item.key) is not item for item in index.members)):
            raise GameAssetError('snapshot', 'The Rei package source or index changed.')
        return fresh.state

    def read_member(self, sources, index, member_key, output, config, *, context):
        base = self.checked(sources, index, config, context)
        self.project(sources,base,member_key,output,context.source_locale)
        self.checked(sources,index,config,context)

    def project(self,sources,base,key,output,locale):
        if any(_aliases(source, output) for source in sources.values()):
            raise GameAssetError('stream', 'The menu output stream must be separate from the sources.')
        if key!=MENU:
            self.textures.project(sources,base.member(key),output)
            return
        _write(output,self.fields(sources[ASSET],locale))

    def fields(self,source,locale):
        read=self.textures.serialized.read
        return b''.join(read(source,first,stop-first) for _,first,stop in FIELDS[locale])

    def read_members(self,sources,index,keys,open_output,config,*,context):
        base=self.checked(sources,index,config,context)
        for key in keys:
            with open_output(key) as output:
                self.project(sources,base,key,output,context.source_locale)
        self.checked(sources,index,config,context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        base = self.checked(sources, index, config, context)
        if not any((name, size, digest.hex()) == (ASSET, SIZE, STOCK) for name, size, digest in base.state.files):
            raise GameAssetError('edition', 'Rei rebuild requires the exact unmodified menu and texture carrier.')
        delegate = {name: value for name, value in replacements.items() if name != MENU}
        if MENU not in replacements:
            self.textures.rebuild(sources, base, delegate, outputs, config, context=context)
            return
        if (set(outputs) != set(sources) or any(_size(stream) for stream in outputs.values())
                or any(_aliases(a, b) for a in outputs.values() for b in (*sources.values(), *replacements.values()))
                or _aliases(outputs[ASSET], outputs[ASSET+'.resS'])):
            raise GameAssetError('stream', 'Rei rebuild requires separate empty outputs for the exact source group.')
        read = self.textures.serialized.read
        locale = context.source_locale
        incoming,stock=replacements[MENU],self.fields(sources[ASSET],locale)
        if _size(incoming) != len(stock):
            raise GameAssetError('size', 'Rei menu replacements must keep their exact layout.')
        menu = read(incoming, 0, len(stock))
        settings = {'carrier': ASSET, 'locale': locale}
        original, edited = (self.menu.parse(raw, settings) for raw in (stock, menu))
        if self.menu.render(original, {row.key: row.source for row in edited.units}, settings) != menu:
            raise GameAssetError('layout', 'Only qualified menu fields may be changed.')
        with BytesIO() as intermediate:
            self.textures.rebuild(sources, base, delegate, {**outputs, ASSET: intermediate}, config, context=context)
            data = intermediate.getbuffer()
            try:
                cursor=0
                for _, first, stop in FIELDS[locale]:
                    end=cursor+stop-first
                    if data[first:stop] != stock[cursor:end]:
                        raise GameAssetError('layout', 'A rebuilt texture overlaps the fixed menu fields.')
                    data[first:stop] = menu[cursor:end]
                    cursor=end
                for offset in range(0, len(data), 65536):
                    self.textures.serialized.check()
                    _write(outputs[ASSET], bytes(data[offset:offset+65536]))
            finally:
                data.release()
