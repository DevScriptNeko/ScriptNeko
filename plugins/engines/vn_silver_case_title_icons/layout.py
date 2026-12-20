# SPDX-License-Identifier: GPL-3.0-only
"""Expose fixed RGB planes from the two exact unsigned Silver Case launchers."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256

from plugins.vn_nknoevl_extra.pe_resources import PEPictureArchive, State
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError


ARCHIVE = 'vn_silver_case_title_icons:exact-windows-icon-layout'
OWNER = 'profile_silver_case_title_icons'
WIDTHS = (16,24,32,48,64,96,128,192,256)
LENGTHS = (1128,2440,4264,9640,16936,38056,67624,152104,270376)


@dataclass(frozen=True)
class Title:
    app_id: int
    name: str
    filename: str
    size: int
    stock: str
    metadata: str
    checksum: int
    text_size: int
    offsets: tuple[int,...]

    @property
    def profile(self):
        return f'{OWNER}:windows-steam-{self.app_id}-shell-icons','1.0.0'

    def spans(self):
        return tuple(sorted(((self.checksum,4),*((offset+40,width*width*4) for offset,width in zip(self.offsets,WIDTHS,strict=True)))))


TITLES = {row.app_id:row for row in (
    Title(476650,'The Silver Case','TheSilverCase.exe',17737216,
          'ff9b2e9bef4e7a745443b5234c45dd9cea74e794ddde1461fab654055d1f7c7f',
          '2f8b676265933fd637a386d52b3c7d80b59a1fa5bc060d995ece49cf8618bea4',376,14327808,
          (16608048,16609176,16611616,16615880,16625520,16642456,16680512,16748136,16900240)),
    Title(697650,'The 25th Ward: The Silver Case','The25thWard.exe',18195968,
          'de421736b3a030179d2474aaccc31d6d75c2e3afeb99d9a583967957e05f7837',
          '9f7af4fdc370023b513936038ec935b5d856275eb959c277a76cb9b2996daf09',368,14940160,
          (17034544,17035672,17038112,17042376,17052016,17068952,17107008,17174632,17326736)),
)}
BY_SIZE = {title.size:title for title in TITLES.values()}


class ChunkedWrite:
    def __init__(self, stream):
        self.stream = stream

    def tell(self):
        return self.stream.tell()

    def write(self, data):
        for offset in range(0,len(data),1024**2):
            chunk = data[offset:offset+1024**2]
            if self.stream.write(chunk)!=len(chunk):
                raise GameAssetError('io','The launcher output could not be written in full')
        return len(data)


class ExactTitleArchive(PEPictureArchive):
    codec_id = ARCHIVE

    @staticmethod
    def title(config):
        if not isinstance(config,Mapping) or set(config)!={'app_id'} or type(config['app_id']) is not int:
            raise GameAssetError('config','Select an exact Windows launcher edition')
        if config['app_id'] not in TITLES:
            raise GameAssetError('config','This launcher edition has no qualified icon layout')
        return TITLES[config['app_id']]

    def validate_config(self, config):
        self.title(config)

    @staticmethod
    def fixed_layout(data, title):
        if type(data) is not bytes or len(data)!=title.size:
            raise GameAssetError('variant','Launcher size differs from the verified edition')
        immutable = bytearray(data)
        immutable[title.checksum:title.checksum+4] = bytes(4)
        for offset,width in zip(title.offsets,WIDTHS,strict=True):
            start,end = offset+40,offset+40+4*width*width
            for channel in range(3):
                immutable[start+channel:end:4] = bytes(width*width)
        if sha256(immutable).hexdigest()!=title.metadata:
            raise GameAssetError('variant','Keep the executable code, icon alpha and other resources unchanged')
        members = tuple((f'ICON/{number}/1033',offset,length,3)
                        for number,(offset,length) in enumerate(zip(title.offsets,LENGTHS,strict=True),1))
        return State(sha256(data).digest(),title.size,title.checksum,1024,title.text_size,members)

    @staticmethod
    def stock_bytes(source, title):
        position = source.tell()
        try:
            source.seek(0)
            data = bytearray()
            while len(data)<=title.size:
                chunk = source.read(min(1024**2,title.size+1-len(data)))
                if not chunk:
                    break
                data.extend(chunk)
            return bytes(data)
        finally:
            source.seek(position)

    def inspect(self, source, config):
        title = self.title(config)
        state = self.fixed_layout(self.stock_bytes(source,title),title)
        members = tuple(ArchiveMember(f'member-{n:06d}',name,length,(offset,length))
                        for n,(name,offset,length,_) in enumerate(state.members))
        return ArchiveIndex(self.codec_id,members,state)

    def _verified(self, source, index, config):
        title = self.title(config)
        raw = self.stock_bytes(source,title)
        if type(index) is not ArchiveIndex or index.codec_id!=self.codec_id or self.fixed_layout(raw,title)!=index.state:
            raise GameAssetError('snapshot','The exact launcher snapshot differs')
        return raw

    def parse(self, data):
        title = BY_SIZE.get(len(data))
        if title is None:
            raise GameAssetError('variant','Launcher size differs from the verified editions')
        return self.fixed_layout(data,title)

    def rebuild(self, source, index, replacements, output, config):
        if source is output:
            raise GameAssetError('stream','Open a separate launcher output stream')
        return super().rebuild(source,index,replacements,ChunkedWrite(output),config)
