# SPDX-License-Identifier: GPL-3.0-only
"""Native display labels beside immutable FaceData identifiers and layout fields."""

from dataclasses import dataclass
from struct import pack, unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit

from .coffee2_stream_package import TextRecord
from .freeze import configuration, mapping
from .ward_title_vectors import WardResourcesWithTitleVectors


ARCHIVE = 'vn_unity_container:ward-resources-title-vectors-and-face-names'
FORMAT = 'vn_unity_container:ward-native-face-name-labels'
VARIANT = 'ward-unity56-face-display-name-labels-v1'
IDENTITY = b'ward-face-name-labels'
ENVELOPES = {'en': b'SNWF\x01EN\x00', 'ja': b'SNWF\x01JA\x00'}
PAIRS = dict(zip((4008,4009,4010,4011,4012,4013,4014,4015,4016,4017,4018,4019,4020,4021,4022,4023,4024,4289,4290,4291,4430),
                 (2674,2675,2676,2677,2678,2679,2680,2681,2682,2683,2684,2685,2686,2687,2688,2689,2690,2584,2585,2586,2477),strict=True))
COMPONENT_LIMIT = 8 * 1024
LABEL_LIMIT = 255
SCRIPT = 189


@dataclass(frozen=True)
class Field:
    key: str
    begin: int
    end: int
    text: str


def require(condition,message):
    if not condition:
        raise FormatError('ward_face_name_labels',message)


def read_string(raw,offset):
    require(offset+4 <= len(raw),'Truncated native FaceData field')
    length, = unpack_from('<I',raw,offset)
    stop = offset+4+length
    end = (stop+3)&~3
    require(length <= LABEL_LIMIT and end <= len(raw) and not any(raw[stop:end]), 'Invalid native FaceData string extent')
    try:
        return raw[offset+4:stop].decode('utf8'),end
    except UnicodeError as exc:
        raise FormatError('ward_face_name_labels','Native FaceData field must be UTF-8') from exc


def selected_fields(raw,locale):
    require(type(raw) is bytes and 36 <= len(raw) <= COMPONENT_LIMIT and locale in ENVELOPES,'Invalid FaceData component')
    _,at = read_string(raw,28)
    require(at+4 <= len(raw),'Truncated FaceData entry count')
    count, = unpack_from('<I',raw,at)
    require(count <= 20,'FaceData record count exceeds the exact source format')
    at += 4
    tags = set()
    fields = []
    for ordinal in range(count):
        tag,at = read_string(raw,at)
        at += 12
        ja_begin = at
        ja,en_begin = read_string(raw,at)
        en,end = read_string(raw,en_begin)
        if tag and tag not in tags:
            label,begin,stop = (ja,ja_begin,en_begin) if locale == 'ja' else (en,en_begin,end)
            if label.strip():
                fields.append(Field(f'face-{ordinal+1:02d}',begin,stop,label))
        tags.add(tag)
        at = end+52
    require(at == len(raw),'Native FaceData component has unexpected trailing data')
    return tuple(fields)


def label_bytes(value):
    require(type(value) is str and value.strip() and all(ord(ch) >= 32 and ord(ch) != 127 for ch in value),
            'Enter a nonempty display label without control characters')
    try:
        raw = value.encode('utf8')
    except UnicodeError as exc:
        raise FormatError('ward_face_name_labels','Display label must be UTF-8') from exc
    require(len(raw) <= LABEL_LIMIT,'Display label exceeds 255 UTF-8 bytes')
    return pack('<I',len(raw))+raw+bytes(-len(raw)%4)


def apply_labels(raw,fields,edits):
    require(set(edits) <= {field.key for field in fields},'Unknown FaceData display label')
    result, at = bytearray(),0
    for field in fields:
        result.extend(raw[at:field.begin])
        content = edits.get(field.key,field.text)
        body = raw[field.begin:field.end] if content == field.text else label_bytes(content)
        result.extend(body)
        at = field.end
    result.extend(raw[at:])
    require(len(result) <= COMPONENT_LIMIT,'Edited FaceData component exceeds its native scope limit')
    return bytes(result)


class WardFaceNameLabels:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT
    can_write = True

    def parse(self,raw,config):
        require(dict(configuration(config)) == {'variant':VARIANT},'Select the exact Ward FaceData format')
        locale = next((key for key,header in ENVELOPES.items() if raw.startswith(header)),None)
        require(locale is not None,'Missing the admitted FaceData language envelope')
        fields = selected_fields(raw[len(ENVELOPES[locale]):],locale)
        return Document(FORMAT,raw,tuple(Unit(field.key,field.text,order=ordinal) for ordinal,field in enumerate(fields)),(locale,fields))

    def render(self,document,translations,config):
        fresh = self.parse(document.raw,config)
        require(document == fresh and document.state == fresh.state,'FaceData source snapshot differs')
        locale,fields = fresh.state
        edits = mapping(translations,len(fields))
        prefix = ENVELOPES[locale]
        changed = prefix+apply_labels(fresh.raw[len(prefix):],fields,edits)
        self.parse(changed,config)
        return changed


class WardResourcesWithFaceLabels(WardResourcesWithTitleVectors):
    codec_id = ARCHIVE

    def inspect(self,sources,config,*,context):
        config = configuration(config)
        base = super().inspect(sources,config,context=context)
        asset = config['asset_file']
        index = base.state.asset_index
        language = context.source_locale
        if language not in ENVELOPES:
            raise GameAssetError('ward_face_name_labels','Choose an English or Japanese source branch')
        rows, seen = [],set()
        for member in index.members:
            record = member.state
            if record.path_id not in PAIRS:
                continue
            offset = index.state.data_offset+record.relative_offset
            if record.class_id != 114 or not 36 <= member.size <= COMPONENT_LIMIT:
                raise GameAssetError('ward_face_name_labels','Exact FaceData component shape differs')
            raw = self.serialized.read(sources[asset],offset,member.size)
            parent_file,parent,_,script_file,script = unpack_from('<iqiiq',raw)
            if parent_file or parent != PAIRS[record.path_id] or script_file != 1 or script != SCRIPT:
                raise GameAssetError('ward_face_name_labels','FaceData prefab or script identity differs')
            seen.add(record.path_id)
            envelope = ENVELOPES[language]
            try:
                fields = selected_fields(raw,language)
            except FormatError as error:
                raise GameAssetError('ward_face_name_labels',str(error)) from error
            if fields:
                name = f'class-114/path-p{record.path_id}.ward-face-labels'
                rows.append(ArchiveMember(member.key,name,len(envelope)+member.size,TextRecord(asset,offset,IDENTITY,b'',envelope)))
        if seen != set(PAIRS):
            raise GameAssetError('ward_face_name_labels','One of 21 exact FaceData components is missing')
        return ArchiveIndex(self.codec_id,(*base.members,*rows),base.state)

    def max_text_replacement_size(self,entry):
        return COMPONENT_LIMIT if entry.prefix == IDENTITY else super().max_text_replacement_size(entry)

    def validate_text_replacement(self,entry,original,raw):
        if entry.prefix != IDENTITY:
            return super().validate_text_replacement(entry,original,raw)
        try:
            locale, = (key for key,header in ENVELOPES.items() if header == entry.envelope)
            before,after = selected_fields(original,locale),selected_fields(raw,locale)
            require(tuple(field.key for field in before) == tuple(field.key for field in after), 'FaceData display field identities differ')
            edits = {old.key:new.text for old,new in zip(before,after,strict=True) if old.text != new.text}
            require(apply_labels(original,before,edits) == raw, 'FaceData output changed data outside the selected localized labels')
        except (FormatError,ValueError) as error:
            raise GameAssetError('ward_face_name_labels',str(error)) from error
