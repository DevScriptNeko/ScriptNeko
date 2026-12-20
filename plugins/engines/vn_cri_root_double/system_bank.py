# SPDX-License-Identifier: GPL-3.0-only
"""Clear Root Double 1035581 system banks with fixed native texture views."""

from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from io import BytesIO
from struct import Struct, unpack_from

from plugins.vn_cri_iwaihime import cpk, lzss, lzss_patch, texture, type1
from scriptneko.sdk import ArchiveIndex, ArchiveMember


ARCHIVE = 'vn_cri_root_double:system-itoc-1035581'
CONFIG = {'variant': 'root-double-1035581-system-v1'}
ROW = Struct('<II8s')
BANKS = 16
MAX_BUNDLE = 40 * 1024**2
MAX_BANK = 32 * 1024**2
HCA_BANK, CTAB_BANK = 1, 9
TEXTURE_COUNTS = (248,0,5,44,78,1,196,9,14,0,50,178,132,69,95,19)
MODE_ONE = (0, (85,))


def require(condition, message):
    if not condition:
        cpk.fail('variant', message)


@dataclass(frozen=True)
class Leaf:
    bank: int
    path: tuple[int, ...]
    offset: int
    length: int
    mode: int


def slots(raw, start, length):
    require(length >= ROW.size + 4, 'Root Double system table is too short.')
    table = unpack_from('<I', raw, start)[0]
    require(ROW.size <= table <= min(length - 4, 4096) and table % ROW.size == 0,
            'Invalid Root Double system directory size.')
    cursor = table
    for position in range(start, start + table, ROW.size):
        offset, size, reserved = ROW.unpack_from(raw, position)
        require(offset == cursor and 4 <= size <= length - offset and not any(reserved),
                'Root Double system directory contains an invalid entry.')
        yield start + offset, size
        cursor += size
    require(cursor == length, 'Root Double system directory does not fill the original bank.')


def leaves(bank, raw, start=0, length=None, parent=()):
    for index,(offset,size) in enumerate(slots(raw, start, len(raw) if length is None else length)):
        path = (*parent,index)
        head = raw[offset:offset+32]
        if bank == HCA_BANK:
            require(len(path)==1 and head.startswith(b'HCA\0'), 'Unknown Root Double audio bank record.')
            yield Leaf(bank,path,offset,size,-1)
        elif bank == CTAB_BANK and len(path) == 2:
            require(head[8:12]==b'CTAB', 'Unknown Root Double shader-table record.')
            yield Leaf(bank,path,offset,size,-2)
        elif head.startswith(b'xtx\0'):
            require(bank != CTAB_BANK and len(head)==32, 'Unexpected Root Double system texture.')
            if (bank,path)==MODE_ONE:
                type1.validate(raw[offset:offset+size],type1.BGR)
                yield Leaf(bank,path,offset,size,1)
            else:
                require(texture.layout(head,size).mode==2, 'Expected a clear Root Double BC3 texture.')
                yield Leaf(bank,path,offset,size,2)
        else:
            require(len(path)==1, 'Unexpected nested Root Double system object.')
            yield from leaves(bank,raw,offset,size,path)


def outer_table(source):
    length = cpk.size(source)
    require(4096 < length <= MAX_BUNDLE, 'Root Double system CPK exceeds the admitted extent.')
    head,_ = cpk.one_row_packet(cpk.read(source,0,2048),0,b'CPK ')
    cpk.require_fields(head, {'ContentOffset':6,'ContentSize':6,'ItocOffset':6,'ItocSize':6,
                             'EnabledPackedSize':6,'EnabledDataSize':6,'Files':4,
                             'Version':2,'Revision':2,'Align':2})
    forbidden = ('TocOffset','EtocOffset','HtocOffset','GtocOffset','HgtocOffset','EnableTocCrc',
                 'EnableFileCrc','CrcMode','CrcTable','TocCrc','ItocCrc','GtocCrc','Codec')
    require(not any(head.get(key) and head[key].value for key in forbidden) and
            tuple(head[key].value for key in ('Version','Revision','Align','ItocOffset','ContentOffset','Files'))
            ==(7,1,2048,2048,4096,BANKS), 'Expected the original clear Root Double system CPK envelope.')
    prefix = cpk.read(source,0,4096)
    packet_size = cpk.PACKET.size + cpk.PACKET.unpack_from(prefix,2048)[2]
    require(cpk.PACKET.size < packet_size <= 2048 and packet_size==head['ItocSize'].value,
            'Root Double system CPK index extent differs.')
    outer, payload = cpk.one_row_packet(prefix,2048,b'ITOC')
    cpk.require_fields(outer, {'FilesL':4,'FilesH':4,'DataL':11,'DataH':11})
    rows = []
    stop = payload
    for field,width in (('L',2),('H',4)):
        offset,amount = unpack_from('>2I',prefix,outer['Data'+field].position)
        require(stop <= payload+offset and payload+offset+amount <= 2048+packet_size,
                'Root Double system CPK subtable is outside its original index.')
        found,_ = cpk.table(prefix,payload+offset,amount)
        require(len(found)==outer['Files'+field].value, 'Root Double system CPK index lost records.')
        for row in found:
            cpk.require_fields(row, {'ID':2,'FileSize':width,'ExtractSize':width})
            rows.append(row)
        stop = payload+offset+amount
    require(len(rows)==BANKS, 'Root Double system CPK requires sixteen banks.')
    records, start = [],4096
    for index,row in enumerate(sorted(rows,key=lambda item:item['ID'].value)):
        stored,native = row['FileSize'],row['ExtractSize']
        require(row['ID'].value==index and 48 <= stored.value==native.value <= MAX_BANK
                and start+stored.value<=length, 'Invalid Root Double system CPK bank extent.')
        records.append(cpk.Record(start,stored.value,native.value,stored,native,None))
        start += cpk.aligned(stored.value)
    packed,stored,aligned = (head[key] for key in ('EnabledPackedSize','EnabledDataSize','ContentSize'))
    require(sum(record.stored for record in records)==stored.value==packed.value
            and len({r.size_field.position for r in records})==BANKS
            and records[-1].start+records[-1].stored==length and start-4096==aligned.value,
            'Root Double system CPK sizes disagree with native tables.')
    return cpk.Snapshot(length,prefix,stored,packed,aligned,tuple(records),False)


def native_bank(source, record, bank):
    raw = cpk.read(source,record.start,record.stored)
    return raw, raw if bank==HCA_BANK else lzss.unpack(raw,maximum=MAX_BANK)


class RootDoubleSystemBank(cpk.IwaihimeCpk):
    codec_id = ARCHIVE

    @staticmethod
    def validate_config(config):
        require(isinstance(config,Mapping) and dict(config)==CONFIG, 'Select the qualified Root Double system archive.')

    def inspect(self, source, config):
        self.validate_config(config)
        outer = outer_table(source)
        members = []
        for bank,record in enumerate(outer.records):
            self.check()
            _,raw = native_bank(source,record,bank)
            counted = Counter()
            for view in leaves(bank,raw):
                counted[view.mode] += 1
                if view.mode > 0:
                    key = f'{bank:02d}-' + '-'.join(f'{index:03d}' for index in view.path)
                    members.append(ArchiveMember(key,f'images/mode{view.mode}/{key}.xtx',view.length,view))
            require(counted[1]+counted[2]==TEXTURE_COUNTS[bank] and counted[-1]==(22 if bank==HCA_BANK else 0)
                    and counted[-2]==(42 if bank==CTAB_BANK else 0), 'Root Double system bank coverage changed.')
        return ArchiveIndex(self.codec_id,tuple(members),outer)

    def snapshot(self, source, index, config):
        self.validate_config(config)
        require(type(index) is ArchiveIndex and index.codec_id==self.codec_id and index.state==outer_table(source),
                'Root Double system metadata changed after inspecting the archive.')
        return index.state

    def selected(self, index, keys):
        groups = defaultdict(list)
        for key in keys:
            view = index.member(key).state
            groups[view.bank].append((key,view))
        return groups

    def read_members(self, source, index, keys, open_output, config):
        outer = self.snapshot(source,index,config)
        for bank,group in self.selected(index,keys).items():
            self.check()
            _,raw = native_bank(source,outer.records[bank],bank)
            available = set(leaves(bank,raw))
            for key,view in group:
                require(view in available, 'Root Double system texture no longer matches its indexed slot.')
                with open_output(key) as output:
                    cpk.write(output,raw[view.offset:view.offset+view.length])

    def read_member(self, source, index, member_key, output, config):
        from contextlib import nullcontext

        self.read_members(source,index,(member_key,),lambda _:nullcontext(output),config)

    def rebuild(self, source, index, replacements, output, config):
        outer = self.snapshot(source,index,config)
        updated = {}
        for bank,group in self.selected(index,replacements).items():
            self.check()
            before,raw = native_bank(source,outer.records[bank],bank)
            revised = bytearray(raw)
            available = set(leaves(bank,raw))
            for key,view in group:
                require(view in available and cpk.size(replacements[key])==view.length,
                        'Preserve the indexed Root Double system texture extent.')
                edit = cpk.read(replacements[key],0,view.length)
                require(edit[:32]==raw[view.offset:view.offset+32], 'Preserve the original Root Double XTX header.')
                revised[view.offset:view.offset+view.length] = edit
            if revised!=raw:
                body = lzss_patch.rewrite(before,bytes(revised),self.check,maximum=MAX_BANK)
                updated[bank] = (BytesIO(body),len(body),len(body))
        self.rebuild_entries(source,outer,updated,output)
