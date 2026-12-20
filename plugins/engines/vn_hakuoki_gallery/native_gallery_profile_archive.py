# SPDX-License-Identifier: GPL-3.0-only
"""Preserve direct PAC member identities while adding exact oversized CL3 image leaves."""

from collections.abc import Mapping
from contextlib import contextmanager
from pathlib import PurePosixPath
import re

from plugins.vn_dwpack.archive import alias, directory, size
from plugins.vn_dwpack.huffman import MAX_BYTES
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError

from .cl3_facts import walk_offsets
from .compact_dwpack import MAX_NATIVE_OUTPUT, captured_member, read_exact, rebuild, write
from .directory_mirror import DirectoryMirror
from .flat_gallery_archive import check, check_CL3_metadata_spans, digest, portable


ID = 'vn_hakuoki_gallery:composite-pac'
VARIANT = 'hakuoki-stock-direct-and-qualified-nested-TID-v1'


def require(condition, reason):
    if not condition:
        raise GameAssetError('hakuoki_gallery',reason)


def filename(value):
    return (type(value) is str and value and len(value) <= 260 and '\\' not in value
            and all(part not in ('','.','..') for part in value.split('/'))
            and all(ord(c) >= 32 and c not in ':<>"|?*' for c in value))


def catalogue(config):
    require(isinstance(config,Mapping) and set(config) == {'variant','qualified_leaves'} and config['variant'] == VARIANT,
            'Use the exact Hakuoki gallery profile')
    entries = config['qualified_leaves']
    require(isinstance(entries,(list,tuple)) and 1 <= len(entries) <= 103,'Invalid qualified Hakuoki gallery size')
    reviewed = {}
    for record in entries:
        require(isinstance(record,Mapping) and set(record) == {'outer','nested','extent','header_sha256'},
                'Unexpected Hakuoki leaf declaration')
        outer,name,extent,pin = (record[key] for key in ('outer','nested','extent','header_sha256'))
        require(filename(outer) and filename(name) and outer.lower().endswith('.cl3') and name.lower().endswith('.tid')
                and type(extent) is int and 128 <= extent <= MAX_BYTES and type(pin) is str and re.fullmatch('[a-f0-9]{64}',pin)
                and (outer,name) not in reviewed,'Invalid or repeated Hakuoki leaf metadata')
        reviewed[outer,name] = (extent,pin)
    return reviewed


class CompositeGalleryArchive:
    api_version = 1
    batch_read_api_version = 1
    codec_id = ID
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        catalogue(config)

    def inspect(self,source,config):
        from hashlib import sha256

        wanted = catalogue(config)
        parents = {outer for outer,_ in wanted}
        before = digest(source)
        slots,base,(length,table) = directory(source)
        require(1 <= len(slots) <= 8192 and length <= MAX_NATIVE_OUTPUT,'Hakuoki gallery exceeds its native bound')
        members,direct,cursor = [],[],base
        for ordinal,slot in enumerate(slots):
            check()
            require(slot.offset == cursor and slot.compressed == 1,'Hakuoki gallery has unqualified physical gaps or flags')
            cursor += slot.stored
            if slot.name not in parents:
                direct.append(ArchiveMember(f'member-{ordinal:05d}',slot.name,slot.expanded,(ordinal,0,slot.expanded,False)))
                continue
            # The edited leaves and their backing CL3 share physical bytes.
            # Exposing that CL3 as a separate unchanged logical member would
            # cause the SDK to reject a correct leaf edit as a parent change.
            raw = captured_member(source,slot)
            check_CL3_metadata_spans(raw)
            for number,(name,at,amount,_) in enumerate(walk_offsets(raw)):
                extent = wanted.pop((slot.name,name),None)
                if extent is None:
                    continue
                require(raw[at:at+3] == b'TID' and extent == (amount,sha256(raw[at:at+128]).hexdigest()),
                        'Hakuoki qualified nested TID header differs')
                members.append(ArchiveMember(f'outer-{ordinal:05d}-leaf-{number:05d}',
                    f'gallery/{ordinal:05d}/{number:05d}-{portable(name)}',amount,(ordinal,at,amount,True)))
        require(not wanted and cursor == length and digest(source) == before,'Hakuoki qualified gallery or source extent differs')
        return ArchiveIndex(ID,tuple(direct+members),(length,before,table))

    def checked(self,source,index,config):
        fresh = self.inspect(source,config)
        require(type(index) is ArchiveIndex and index == fresh and index.state == fresh.state
                and [row.state for row in index.members] == [row.state for row in fresh.members],
                'Hakuoki composite archive snapshot changed')
        return fresh

    def read_member(self,source,index,key,output,config):
        @contextmanager
        def alternate(_):
            yield output
        self.read_members(source,index,(key,),alternate,config)

    def read_members(self,source,index,keys,open_output,config):
        index = self.checked(source,index,config)
        members = {entry.key:entry for entry in index.members}
        require(type(keys) is tuple and len(set(keys))==len(keys) and set(keys) <= members.keys(),
                'Hakuoki gallery requested unknown or repeated member keys')
        slots,_,_ = directory(source)
        previous,raw = None,None
        for key in keys:
            check()
            ordinal,at,amount,_ = members[key].state
            if ordinal != previous:
                raw = captured_member(source,slots[ordinal])
                previous = ordinal
            with open_output(key) as output:
                require(not alias(source,output) and size(output)==0,'Hakuoki gallery output must start empty')
                write(output,raw[at:at+amount])
        require(digest(source)==index.state[1],'Hakuoki archive changed during gallery capture')

    def rebuild(self,source,index,replacements,output,config):
        current = self.checked(source,index,config)
        members = {entry.key:entry for entry in current.members}
        require(isinstance(replacements,Mapping) and set(replacements) <= members.keys()
                and not alias(source,output) and size(output)==0,'Invalid Hakuoki gallery rebuild destinations')
        slots,base,_ = directory(source)
        selected = {}
        for key,stream in replacements.items():
            require(not alias(stream,source) and not alias(stream,output),'Hakuoki replacement aliases its archive')
            entry = members[key]
            selected.setdefault(slots[entry.state[0]].name,[]).append((entry,stream))

        def transform(slot,supplier):
            edits = selected.get(slot.name)
            if edits is None:
                return None
            original = supplier()
            if any(not entry.state[3] for entry,_ in edits):
                require(len(edits)==1,'Direct PAC replacement conflicts with a nested gallery image edit')
                _,stream = edits[0]
                extent = size(stream)
                require(1 <= extent <= MAX_BYTES,'Direct Hakuoki image exceeds its native byte budget')
                stream.seek(0)
                return read_exact(stream,extent)
            revised = bytearray(original)
            for entry,stream in edits:
                check()
                _,at,extent,_ = entry.state
                require(size(stream)==extent,'Hakuoki nested texture extent changed')
                stream.seek(0)
                replacement = read_exact(stream,extent)
                require(replacement[:128] == original[at:at+128],'Hakuoki nested texture header changed')
                revised[at:at+extent] = replacement
            require(list(walk_offsets(revised))==list(walk_offsets(original)),'Hakuoki nested CL3 index changed')
            return bytes(revised)

        rebuild(source,DirectoryMirror(output,base),transform,check=check)
        require(digest(source)==current.state[1],'Hakuoki original PAC changed while rebuilding')
