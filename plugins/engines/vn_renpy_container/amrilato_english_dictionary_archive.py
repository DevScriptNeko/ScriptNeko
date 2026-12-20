# SPDX-License-Identifier: GPL-3.0-only
"""Bind an English dictionary editor projection to Amrilato's original RPA."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from tempfile import SpooledTemporaryFile

from .archive import HEADER_SIZE, MAX_ARCHIVE, RPA3ArchiveCodec, length
from .data_vm import DataVM
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Cancellation, FormatError, GameAssetError

from .amrilato_dictionary_source import original_keys
from . import amrilato_english_dictionary_projection as dictionary


ARCHIVE_CONFIG = {'variant': 'rpa-3.0-single-segment-data-v1'}
STOCK_PIN = 'bc92c98ad60ed563359054e6c16b651c5bf69248da74bcc834bfbc61a62ab91d'
CARRIER = 'scriptneko_amrilato_dictionary_en.rpyc'
BASE = '01dictionary.rpyc'


def stock_member(codec, source, index, member):
    output = BytesIO()
    codec.read_member(source,index,member.key,output,ARCHIVE_CONFIG)
    return output.getvalue()


CODEC = 'vn_renpy_container:amrilato-en-dictionary-rpa'
VARIANT = 'amrilato-en-stock-dictionary-rpa-v1'
VIRTUAL_KEY = 'amrilato-dictionary-display'
VIRTUAL_NAME = 'scriptneko-amrilato-en-dictionary.json'
STOCK_LENGTH = 14_797_199
STOCK_BODY = 'fc92195769c85a06686e3f22ee2f030ca85eece82e794d7f662b10b27c838349'


@dataclass(frozen=True, slots=True)
class Snapshot:
    index: ArchiveIndex
    virtual: ArchiveMember
    projected: bytes
    pin: str


class AmrilatoEnglishDictionaryArchive:
    api_version = 1
    version = '1.0.0'
    codec_id = CODEC
    can_write = True

    def __init__(self,cancellation=None):
        self.cancellation = cancellation if cancellation is not None else Cancellation()
        self.native = RPA3ArchiveCodec(self.cancellation)

    @staticmethod
    def validate_config(config):
        if (not isinstance(config,Mapping) or set(config)!={'variant','source_identity_sha256'}
                or config['variant']!=VARIANT or not isinstance(config['source_identity_sha256'],str)):
            raise GameAssetError('config','Use the fingerprinted Amrilato English dictionary archive recipe')

    def inspect(self,source,config):
        self.validate_config(config)
        self.cancellation.check()
        size=length(source)
        original=size==STOCK_LENGTH and self.native.copy(source,0,STOCK_LENGTH).hex()==STOCK_PIN
        rebuilt=size>STOCK_LENGTH and self.native.copy(source,HEADER_SIZE,STOCK_LENGTH-HEADER_SIZE).hex()==STOCK_BODY
        if not (original or rebuilt):
            raise GameAssetError('source_fingerprint','Expected the original Amrilato archive or its verified append-only output')
        index = self.native.inspect(source,ARCHIVE_CONFIG)
        by_name = {member.name:member for member in index.members}
        physical=by_name.get(CARRIER)
        if (BASE not in by_name or VIRTUAL_NAME in by_name or original and physical is not None
                or physical is not None and physical.state.offset<STOCK_LENGTH):
            raise GameAssetError('source_fingerprint','Protected dictionary member or local sidecar differs')
        keys,_,_,_ = original_keys(stock_member(self.native,source,index,by_name[BASE]))
        roles = {sha256(key.encode()).hexdigest():(key,role) for key,role in keys.items()}
        retained = {key:row for key,row in roles.items() if row[1] in dictionary.ROLES}
        fingerprint = dictionary.identities(retained)
        if fingerprint!=config['source_identity_sha256']:
            raise GameAssetError('source_fingerprint','Protected dictionary display identities differ')
        projected = dictionary.project(roles)
        if physical is not None:
            try:
                known={key:identity for identity,(key,_) in retained.items()}
                edited=self.read_sidecar(stock_member(self.native,source,index,physical))
                updates={known[key]:value for key,value in edited.items()}
                config={'source_identity_sha256':fingerprint}
                formatter=dictionary.AmrilatoEnglishDictionary()
                projected=formatter.render(formatter.parse(projected,config),updates,config)
            except (KeyError,FormatError,ValueError) as error:
                raise GameAssetError('source_fingerprint','Installed dictionary carrier differs from admitted fields') from error
        virtual=ArchiveMember(VIRTUAL_KEY,VIRTUAL_NAME,len(projected))
        return ArchiveIndex(CODEC,tuple(row for row in index.members if row is not physical)+(virtual,),
                            Snapshot(index,virtual,projected,fingerprint))

    @staticmethod
    def read_sidecar(raw):
        from .amrilato_dictionary_wire import extract

        return extract(raw)

    def checked(self,source,index,config):
        if type(index) is not ArchiveIndex or index.codec_id!=CODEC or type(index.state) is not Snapshot:
            raise GameAssetError('index','Expected a fingerprinted Amrilato dictionary snapshot')
        current=self.inspect(source,config)
        if current!=index or current.state!=index.state:
            raise GameAssetError('source_changed','The original Amrilato archive snapshot changed')
        return current.state

    def read_member(self,source,index,member_key,output,config):
        self.validate_config(config)
        if type(index) is not ArchiveIndex or index.codec_id!=CODEC or type(index.state) is not Snapshot:
            raise GameAssetError('index','Expected a fingerprinted Amrilato dictionary snapshot')
        if member_key!=VIRTUAL_KEY:
            self.native.read_member(source,index.state.index,member_key,output,ARCHIVE_CONFIG)
            return
        snapshot=self.checked(source,index,config)
        self.native.output(source,output)
        self.native.write(output,snapshot.projected)

    def append(self,source,output,raw):
        index=self.native.inspect(source,ARCHIVE_CONFIG)
        state=index.state
        entries=[(row.name,row.state.offset,row.size) for row in index.members]
        entries.append((CARRIER,state.size,len(raw)))
        native_index=self.native.encode_native_index(entries,state.public_key)
        DataVM(native_index,self.cancellation,sparse_py2_memo=self.native.sparse_py2_memo).run()
        directory=self.native.compress_index(native_index)
        offset=state.size+len(raw)
        if offset+len(directory)>MAX_ARCHIVE:
            raise GameAssetError('limit','The translated Amrilato archive exceeds its size budget')
        self.native.output(source,output)
        self.native.write(output,f'RPA-3.0 {offset:016x} {state.public_key:08x}\n'.encode('ascii'))
        self.native.copy(source,HEADER_SIZE,state.size-HEADER_SIZE,output)
        self.native.write(output,raw)
        self.native.write(output,directory)
        self.cancellation.check()

    def rebuild(self,source,index,replacements,output,config):
        snapshot=self.checked(source,index,config)
        self.native.output(source,output)
        if length(source)!=STOCK_LENGTH:
            raise GameAssetError('source_fingerprint','Use the original Amrilato archive for editing')
        if not isinstance(replacements,Mapping) or len(replacements)>len(index.members):
            raise GameAssetError('contract','Expected bounded Amrilato replacement streams')
        real=dict(replacements)
        stream=real.pop(VIRTUAL_KEY,None)
        if stream is not None:
            try:
                stream.seek(0)
                projected=stream.read(dictionary.DOCUMENT_LIMIT+1)
                raw=dictionary.compiled_from_projection(projected,snapshot.pin)
            except (FormatError,ValueError) as error:
                raise GameAssetError('native_replacement','Dictionary target text or required controls differ') from error
            if raw is not None:
                with SpooledTemporaryFile(max_size=24*1024**2) as rebuilt:
                    self.native.rebuild(source,snapshot.index,real,rebuilt,ARCHIVE_CONFIG)
                    self.append(rebuilt,output,raw)
                return
        self.native.rebuild(source,snapshot.index,real,output,ARCHIVE_CONFIG)
