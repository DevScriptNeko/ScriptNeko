# SPDX-License-Identifier: GPL-3.0-only
"""GNOSIA. Steam app 1608290, depot 1608291 / 20264817 raw graphics and English entity tables.
No runtime dependency on UnityPy. No assembly inspection, execution, or inferred character roles.
"""

from dataclasses import dataclass
import re
import struct
from scriptneko.sdk import (
    ArchiveIndex,
    ArchiveMember,
    Document,
    Unit,
    FormatError,
    GameAssetError,
)
from plugins.vn_unity_container.coffee2_stream_package import (
    Coffee2StreamPackage,
    TextRecord,
)
from plugins.vn_unity_container.freeze import configuration, mapping
from plugins.vn_unity_container.texture_package import SerializedTexturePackageCodec

from .roles import ROLE_LINKS

ASSET = "Gnosia_Data/sharedassets0.assets"
SCRIPTS = dict(
    enumerate(
        (
            99,
            579,
            894,
            133,
            300,
            612,
            332,
            895,
            665,
            381,
            147,
            485,
            49,
            720,
            729,
            453,
            551,
            953,
            909,
            716,
            73,
            495,
        ),
        274,
    )
)
SCHEMA = "gnosia-2019-english-triplets-v1"
LIMIT = 4 * 1024**2
SPECIAL = re.compile(r"\{[0-9]+\}|[{}]|\\[\s\S]?|\r|\n|%")
INT = struct.Struct("<I")


def require(condition):
    if not condition:
        raise FormatError(
            "variant", "Expected a bounded GNOSIA three-locale entity table"
        )


def packed(value):
    try:
        block = value.encode("utf8")
    except UnicodeError as error:
        raise FormatError("encoding", "The target must be valid UTF-8") from error
    return INT.pack(len(block)) + block + bytes((-len(block)) % 4)


@dataclass(frozen=True)
class Field:
    key: str
    start: int
    stop: int
    text: str


def fields(raw):
    require(type(raw) is bytes and 40 <= len(raw) <= LIMIT)
    require(struct.unpack_from("<iqIi", raw) == (0, 0, 1, 1))
    require(struct.unpack_from("<q", raw, 20)[0] in SCRIPTS.values())
    pos = 28

    def number():
        nonlocal pos
        require(pos + 4 <= len(raw))
        value = INT.unpack_from(raw, pos)[0]
        pos += 4
        return value

    def string():
        nonlocal pos
        n = number()
        end = pos + n
        require(n <= 16384 and end <= len(raw))
        try:
            s = raw[pos:end].decode("utf8")
        except UnicodeError as exc:
            raise FormatError("encoding", "Invalid UTF-8") from exc
        pos = end + (-n) % 4
        require(pos <= len(raw) and not any(raw[end:pos]) and "\0" not in s)
        return s

    title = string()
    require(title.endswith("Text"))
    groups = number()
    require(1 <= groups <= 64)
    keys = set()
    out = []
    for group in range(groups):
        label = string()
        require(label and label not in keys)
        keys.add(label)
        rows = number()
        require(0 <= rows <= 4096)
        for row in range(rows):
            require(number() == 3)
            string()
            start = pos
            en = string()
            if en.strip():
                out.append(Field(f"group-{group}:row-{row}", start, pos, en))
            string()
    require(pos == len(raw) and 1 <= len(out) <= 12000)
    return tuple(out)


def replace_en(raw, rows, edits):
    require(set(edits) <= {r.key for r in rows})
    pieces = []
    total = len(raw)
    p = 0
    for row in rows:
        if row.key not in edits:
            continue
        value = edits[row.key]
        require(
            type(value) is str
            and value.strip()
            and "\0" not in value
            and len(value) <= 4096
        )
        require(SPECIAL.findall(value) == SPECIAL.findall(row.text))
        block = packed(value)
        total += len(block) - (row.stop - row.start)
        require(total <= LIMIT)
        pieces.extend((raw[p : row.start], block))
        p = row.stop
    result = b"".join(pieces + [raw[p:]])
    require(len(result) <= LIMIT)
    return result


class English:
    api_version = 1
    format_id = "vn_gnosia_tables:english"
    version = "1.0.0"

    def validate_config(self, config):
        try:
            require(dict(configuration(config)) == {"variant": SCHEMA})
        except (ValueError, TypeError) as exc:
            raise FormatError(
                "config", "Select the GNOSIA English table variant"
            ) from exc

    def parse(self, raw, config):
        self.validate_config(config)
        parsed = fields(raw)
        units = tuple(Unit(row.key, row.text, order=i) for i, row in enumerate(parsed))
        return Document(self.format_id, raw, units, parsed)

    def render(self, document, translations, config):
        try:
            capture = mapping(translations, 12000)
        except ValueError as exc:
            raise FormatError("targets", "Invalid GNOSIA targets") from exc
        require(type(document) is Document)
        fresh = self.parse(document.raw, config)
        require(fresh == document)
        return replace_en(fresh.raw, fresh.state, capture)


class Package(Coffee2StreamPackage):
    codec_id = "vn_gnosia_tables:textures-and-text"
    version = "1.0.0"
    unity_versions = ("2019.4.17f1",)
    offset_format = "I"

    @staticmethod
    def validate_config(config):
        SerializedTexturePackageCodec.validate_config(config)
        if (
            set(config) != {"variant", "unity_version", "asset_file", "resource_files"}
            or config["unity_version"] != "2019.4.17f1"
            or config["asset_file"] != ASSET
            or tuple(config["resource_files"]) != (ASSET + ".resS",)
        ):
            raise GameAssetError("config", "Wrong native file selection")

    def inspect(self, sources, config, *, context):
        try:
            sources = mapping(sources, 2)
            config = configuration(config)
        except ValueError as exc:
            raise GameAssetError("config", "Invalid GNOSIA source package") from exc
        if context.source_locale != "en":
            raise GameAssetError("config", "This GNOSIA candidate selects only English")
        index = super().inspect(sources, config, context=context)
        inner = index.state.asset_index
        text = []
        for m in inner.members:
            n = m.state.path_id
            if n not in SCRIPTS:
                continue
            if m.state.class_id != 114 or not 40 <= m.size <= LIMIT:
                raise GameAssetError("variant", "Invalid GNOSIA record")
            offset = inner.state.data_offset + m.state.relative_offset
            raw = self.serialized.read(sources[ASSET], offset, m.size)
            if struct.unpack_from("<q", raw, 20)[0] != SCRIPTS[n]:
                raise GameAssetError("variant", "Unexpected MonoScript reference")
            try:
                fields(raw)
            except FormatError as exc:
                raise GameAssetError(
                    "variant", "Unexpected GNOSIA language table"
                ) from exc
            text.append(
                ArchiveMember(
                    m.key,
                    f"english/p{n}.object",
                    m.size,
                    TextRecord(ASSET, offset, b"", b""),
                )
            )
        if len(text) != len(SCRIPTS):
            raise GameAssetError("variant", "Missing text tables")
        return ArchiveIndex(self.codec_id, index.members + tuple(text), index.state)

    def max_text_replacement_size(self, entry):
        return LIMIT

    def validate_text_replacement(self, entry, original, raw):
        try:
            rows = fields(original)
            edited = {r.key: r.text for r in fields(raw)}
            require(
                len(edited) == len(rows) and replace_en(original, rows, edited) == raw
            )
        except FormatError as exc:
            raise GameAssetError(
                "variant", "A translation changed a protected field"
            ) from exc



# Exact table identities include the two non-English columns, group names,
# script reference, all empty rows and the ordered English control signatures.
from hashlib import sha256
from dataclasses import replace

LINKS = {'0ba2d24f6faa3658307dc85e03de7cd329700e109d611e576b98c0641dfe0e81': {'group-2:row-13': 'Shigemichi',
                                                                      'group-2:row-15': 'Shigemichi',
                                                                      'group-2:row-16': 'Comet',
                                                                      'group-2:row-17': 'Comet',
                                                                      'group-2:row-18': 'Gina',
                                                                      'group-2:row-20': 'Sha-Ming',
                                                                      'group-2:row-21': 'Sha-Ming',
                                                                      'group-2:row-28': 'Comet',
                                                                      'group-2:row-39': 'Jonas',
                                                                      'group-2:row-41': 'Jonas',
                                                                      'group-2:row-42': 'Jonas',
                                                                      'group-2:row-43': 'Jonas',
                                                                      'group-2:row-44': 'Raqio',
                                                                      'group-2:row-45': 'Jonas',
                                                                      'group-2:row-47': 'Otome',
                                                                      'group-2:row-48': 'Kukrushka',
                                                                      'group-2:row-50': 'Stella',
                                                                      'group-2:row-52': 'Raqio',
                                                                      'group-2:row-53': 'Jonas',
                                                                      'group-2:row-54': 'Remnan',
                                                                      'group-2:row-57': 'Remnan',
                                                                      'group-2:row-67': 'Otome',
                                                                      'group-2:row-69': 'Otome',
                                                                      'group-2:row-8': 'Comet',
                                                                      'group-2:row-84': 'Stella',
                                                                      'group-2:row-88': 'Stella',
                                                                      'group-3:row-10': 'Jonas',
                                                                      'group-3:row-101': 'Raqio',
                                                                      'group-3:row-11': 'Comet',
                                                                      'group-3:row-13': 'Jonas',
                                                                      'group-3:row-16': 'Jonas',
                                                                      'group-3:row-18': 'Raqio',
                                                                      'group-3:row-21': 'Raqio',
                                                                      'group-3:row-4': 'Sha-Ming',
                                                                      'group-3:row-6': 'Jonas',
                                                                      'group-3:row-7': 'Jonas'},
 '0d22ed99427eafdd0ce3bd5bf12b5c1349ba193c345af8bf1ca9ffca0dc0a2fb': {},
 '118c8515bc051cb60737e61dc64da75db0a3f23d6585c64acb16d09877ba6437': {},
 '178f980247b25245a28b49b8f7579b8a3a6b836814257cdd3d24e4040e1515b5': {},
 '1876cef771c9011dc35a7cc64bee70df780b3f7e5d9803942992fc170bea4290': {'group-1:row-27': 'Stella'},
 '1e37c2fca6fcc8b6a6d53180e5b7834d22ac48eb6b98673355298fbde78a63b8': {},
 '1eb758c7b1be46cf0058fea4c32c219f37025f54988d2edd5add4fa7e507e4be': {'group-2:row-10': 'Setsu',
                                                                      'group-2:row-11': 'Setsu',
                                                                      'group-2:row-12': 'Setsu',
                                                                      'group-3:row-28': 'LeVi',
                                                                      'group-3:row-35': 'LeVi',
                                                                      'group-4:row-54': 'LeVi',
                                                                      'group-4:row-60': 'LeVi',
                                                                      'group-4:row-62': 'LeVi',
                                                                      'group-4:row-65': 'LeVi',
                                                                      'group-4:row-74': 'LeVi',
                                                                      'group-4:row-88': 'LeVi'},
 '3426ea645f94643bd38e87ee160054c9dac6a6b734b242542bffa4bffaefbe33': {'group-2:row-107': 'LeVi'},
 '42702fb355836f3712667baa1767fe8be74c6bbb55f3d0cd8d848bc4dbc0ddc0': {'group-1:row-54': 'LeVi',
                                                                      'group-1:row-57': 'LeVi',
                                                                      'group-1:row-58': 'LeVi',
                                                                      'group-1:row-59': 'LeVi',
                                                                      'group-1:row-60': 'LeVi',
                                                                      'group-1:row-90': 'LeVi',
                                                                      'group-1:row-92': 'LeVi',
                                                                      'group-1:row-94': 'LeVi'},
 '457fc97306ad7a76f856aa1ab2a1b4bf3ea0e019d1b86f37d3b43ce9ae165e64': {},
 '4da3d286475878dae8cbbf862e38a9be8af408ab7cf615f354f905d7810f783c': {},
 '4e7e979a30a5ddcac0c3c849df18666bd4b39dbd2f163150a85bedb4e11637d3': {'group-2:row-31': 'LeVi',
                                                                      'group-2:row-32': 'LeVi',
                                                                      'group-2:row-36': 'LeVi',
                                                                      'group-2:row-40': 'LeVi',
                                                                      'group-2:row-42': 'LeVi',
                                                                      'group-2:row-44': 'LeVi',
                                                                      'group-2:row-46': 'LeVi',
                                                                      'group-4:row-18': 'LeVi',
                                                                      'group-4:row-19': 'LeVi',
                                                                      'group-5:row-3': 'Raqio',
                                                                      'group-5:row-5': 'Setsu',
                                                                      'group-5:row-7': 'Shigemichi',
                                                                      'group-5:row-9': 'Stella'},
 '5f1c271f6f53cb18ce1f8f7c0bad12df9e4e64348e5c6166fc71e87b902b872f': {'group-3:row-10': 'Remnan',
                                                                      'group-3:row-11': 'Setsu',
                                                                      'group-3:row-113': 'LeVi',
                                                                      'group-3:row-114': 'LeVi',
                                                                      'group-3:row-115': 'LeVi',
                                                                      'group-3:row-117': 'LeVi',
                                                                      'group-3:row-51': 'Setsu',
                                                                      'group-3:row-57': 'LeVi',
                                                                      'group-3:row-58': 'LeVi',
                                                                      'group-3:row-62': 'Raqio',
                                                                      'group-3:row-63': 'Remnan',
                                                                      'group-3:row-85': 'LeVi'},
 '65f1bcb0a8ce87e3570cf3c556bda7bfb778bd7e500ce7f632c3a28bf65675d1': {'group-2:row-11': 'Remnan',
                                                                      'group-2:row-17': 'Remnan'},
 '6f1b63cb6ec854cb82b4eab090b90809222cf2145f81cc2b499f0a27142d9919': {},
 '7b50e557d6dab5fab10493b24c9c4da36c4cde93dd6036254ad06b3ca4b1a36d': {},
 '7ee66eea5de01d23fdd57b10c0fc9056df2bcbea9682c92f943e85fe033a2e92': {},
 '80574b4d83dc161f6e0bf89f3f97f0c002d87d63248909feb19758b47a596672': {},
 '88d97d8b267ac1d314bc757f5b994da32054337b3c3e1d83b2b4475c45f51ef8': {},
 '9136b6f3637a3c63a9d3413906ca074930ec9713e5b355b97bcdacc0685537b7': {'group-0:row-10': 'Setsu',
                                                                      'group-0:row-11': 'Setsu',
                                                                      'group-0:row-13': 'Setsu',
                                                                      'group-0:row-16': 'Setsu',
                                                                      'group-0:row-18': 'Setsu',
                                                                      'group-0:row-19': 'Jonas',
                                                                      'group-0:row-21': 'Setsu',
                                                                      'group-0:row-22': 'Setsu',
                                                                      'group-0:row-3': 'Setsu',
                                                                      'group-0:row-5': 'Setsu',
                                                                      'group-0:row-6': 'Setsu',
                                                                      'group-10:row-14': 'LeVi',
                                                                      'group-10:row-18': 'Shigemichi',
                                                                      'group-10:row-20': 'Chipie',
                                                                      'group-12:row-10': 'Setsu',
                                                                      'group-12:row-11': 'Stella',
                                                                      'group-12:row-12': 'Gina',
                                                                      'group-12:row-14': 'Jonas',
                                                                      'group-12:row-15': 'Raqio',
                                                                      'group-12:row-17': 'Shigemichi',
                                                                      'group-12:row-18': 'LeVi',
                                                                      'group-12:row-19': 'Chipie',
                                                                      'group-12:row-20': 'Setsu',
                                                                      'group-12:row-4': 'Jonas',
                                                                      'group-13:row-10': 'Jonas',
                                                                      'group-13:row-11': 'Jonas',
                                                                      'group-13:row-19': 'Setsu',
                                                                      'group-13:row-20': 'Setsu',
                                                                      'group-13:row-21': 'Chipie',
                                                                      'group-13:row-22': 'Yuriko',
                                                                      'group-13:row-26': 'Raqio',
                                                                      'group-13:row-30': 'Stella',
                                                                      'group-13:row-33': 'Jonas',
                                                                      'group-13:row-38': 'Sha-Ming',
                                                                      'group-13:row-4': 'Yuriko',
                                                                      'group-13:row-41': 'LeVi',
                                                                      'group-13:row-44': 'Setsu',
                                                                      'group-13:row-6': 'Yuriko',
                                                                      'group-13:row-9': 'Kukrushka',
                                                                      'group-16:row-12': 'LeVi',
                                                                      'group-1:row-122': 'LeVi',
                                                                      'group-1:row-123': 'LeVi',
                                                                      'group-1:row-138': 'LeVi',
                                                                      'group-1:row-244': 'Raqio',
                                                                      'group-1:row-245': 'Setsu',
                                                                      'group-1:row-254': 'Gina',
                                                                      'group-1:row-259': 'Gina',
                                                                      'group-1:row-271': 'Gina',
                                                                      'group-1:row-278': 'Gina',
                                                                      'group-1:row-284': 'Gina',
                                                                      'group-1:row-309': 'Gina',
                                                                      'group-1:row-316': 'LeVi',
                                                                      'group-1:row-318': 'LeVi',
                                                                      'group-1:row-321': 'LeVi',
                                                                      'group-1:row-322': 'LeVi',
                                                                      'group-1:row-324': 'LeVi',
                                                                      'group-1:row-328': 'Gina',
                                                                      'group-1:row-333': 'Gina',
                                                                      'group-1:row-339': 'Gina',
                                                                      'group-1:row-341': 'Gina',
                                                                      'group-1:row-345': 'Gina',
                                                                      'group-1:row-346': 'Gina',
                                                                      'group-1:row-349': 'Gina',
                                                                      'group-1:row-351': 'Gina',
                                                                      'group-1:row-352': 'Gina',
                                                                      'group-1:row-354': 'Gina',
                                                                      'group-1:row-359': 'Gina',
                                                                      'group-1:row-387': 'Gina',
                                                                      'group-1:row-420': 'LeVi',
                                                                      'group-1:row-422': 'LeVi',
                                                                      'group-1:row-433': 'LeVi',
                                                                      'group-1:row-435': 'LeVi',
                                                                      'group-1:row-437': 'LeVi',
                                                                      'group-1:row-439': 'LeVi',
                                                                      'group-1:row-441': 'LeVi',
                                                                      'group-1:row-60': 'Gina',
                                                                      'group-1:row-67': 'Setsu',
                                                                      'group-1:row-68': 'Setsu',
                                                                      'group-1:row-70': 'Setsu',
                                                                      'group-1:row-77': 'LeVi',
                                                                      'group-1:row-78': 'LeVi',
                                                                      'group-2:row-101': 'LeVi',
                                                                      'group-2:row-109': 'LeVi',
                                                                      'group-2:row-112': 'LeVi',
                                                                      'group-2:row-113': 'LeVi',
                                                                      'group-2:row-12': 'Raqio',
                                                                      'group-2:row-130': 'LeVi',
                                                                      'group-2:row-131': 'LeVi',
                                                                      'group-2:row-132': 'LeVi',
                                                                      'group-2:row-161': 'LeVi',
                                                                      'group-2:row-163': 'LeVi',
                                                                      'group-2:row-46': 'LeVi',
                                                                      'group-2:row-57': 'Raqio',
                                                                      'group-2:row-58': 'Gina',
                                                                      'group-2:row-60': 'LeVi',
                                                                      'group-2:row-73': 'LeVi',
                                                                      'group-2:row-74': 'LeVi',
                                                                      'group-2:row-78': 'LeVi',
                                                                      'group-2:row-80': 'LeVi',
                                                                      'group-2:row-82': 'LeVi',
                                                                      'group-2:row-87': 'LeVi',
                                                                      'group-2:row-91': 'LeVi',
                                                                      'group-2:row-93': 'LeVi',
                                                                      'group-2:row-96': 'LeVi',
                                                                      'group-2:row-97': 'LeVi',
                                                                      'group-3:row-14': 'Gina',
                                                                      'group-3:row-16': 'Setsu',
                                                                      'group-3:row-23': 'LeVi',
                                                                      'group-3:row-24': 'LeVi',
                                                                      'group-3:row-3': 'Setsu',
                                                                      'group-3:row-7': 'Raqio',
                                                                      'group-4:row-19': 'Shigemichi',
                                                                      'group-4:row-20': 'Setsu',
                                                                      'group-4:row-22': 'Raqio',
                                                                      'group-4:row-23': 'Setsu',
                                                                      'group-4:row-72': 'Shigemichi',
                                                                      'group-4:row-74': 'Gina',
                                                                      'group-4:row-75': 'Raqio',
                                                                      'group-4:row-76': 'Stella',
                                                                      'group-4:row-79': 'Stella',
                                                                      'group-4:row-88': 'Setsu',
                                                                      'group-4:row-98': 'Setsu',
                                                                      'group-5:row-12': 'Setsu',
                                                                      'group-5:row-14': 'Setsu',
                                                                      'group-5:row-16': 'Setsu',
                                                                      'group-5:row-5': 'Stella',
                                                                      'group-5:row-7': 'Setsu',
                                                                      'group-5:row-8': 'Raqio',
                                                                      'group-8:row-19': 'LeVi',
                                                                      'group-8:row-20': 'LeVi',
                                                                      'group-8:row-21': 'LeVi',
                                                                      'group-8:row-22': 'LeVi',
                                                                      'group-8:row-64': 'LeVi',
                                                                      'group-8:row-66': 'LeVi',
                                                                      'group-9:row-11': 'Setsu',
                                                                      'group-9:row-12': 'Setsu',
                                                                      'group-9:row-13': 'Setsu',
                                                                      'group-9:row-15': 'Gina',
                                                                      'group-9:row-16': 'Stella',
                                                                      'group-9:row-23': 'Raqio',
                                                                      'group-9:row-24': 'Setsu',
                                                                      'group-9:row-25': 'Setsu',
                                                                      'group-9:row-26': 'Gina',
                                                                      'group-9:row-28': 'Comet',
                                                                      'group-9:row-31': 'Stella',
                                                                      'group-9:row-32': 'Setsu',
                                                                      'group-9:row-6': 'Shigemichi',
                                                                      'group-9:row-8': 'Raqio'},
 'c4b3ad02ec92c0db956811241fa5245d347e2ab254e4460e36277dff2d33f05f': {'group-1:row-23': 'LeVi',
                                                                      'group-1:row-9': 'LeVi'},
 'fd95745854150b50a96a314ec1206b20b9bcf3d2f5636751b332a4b5ea8dea77': {'group-4:row-107': 'LeVi',
                                                                      'group-5:row-7': 'LeVi',
                                                                      'group-7:row-10': 'Raqio',
                                                                      'group-7:row-11': 'Yuriko',
                                                                      'group-7:row-13': 'Raqio',
                                                                      'group-7:row-6': 'Sha-Ming',
                                                                      'group-7:row-7': 'Stella',
                                                                      'group-7:row-8': 'Shigemichi',
                                                                      'group-7:row-82': 'LeVi',
                                                                      'group-7:row-83': 'LeVi',
                                                                      'group-7:row-88': 'LeVi'}}
LINKED_SCHEMA = 'gnosia-2019-en-verified-speakers-v1'


def carrier_id(raw, rows):
    digest = sha256()
    pos = 0
    for row in rows:
        digest.update(raw[pos:row.start])
        digest.update(packed(''.join(SPECIAL.findall(row.text))))
        pos = row.stop
    digest.update(raw[pos:])
    return digest.hexdigest()


class LinkedEnglish(English):
    format_id = 'vn_gnosia_tables:english-verified-speakers'

    def validate_config(self, config):
        try:
            require(dict(configuration(config)) == {'variant': LINKED_SCHEMA})
        except (ValueError, TypeError) as exc:
            raise FormatError('config', 'Select GNOSIA verified English tables') from exc

    def parse(self, raw, config):
        document = super().parse(raw, config)
        roles = LINKS.get(carrier_id(raw, document.state))
        require(roles is not None and roles.keys() <= {u.key for u in document.units})
        return replace(document, units=tuple(replace(u, speaker=roles[u.key]) if u.key in roles else u
                                             for u in document.units))


ROLE_SCHEMA = 'gnosia-2019-en-roles-v1'


class RoleEnglish(English):
    """Pinned English tables with static names, owner templates and native slots."""

    format_id = 'vn_gnosia_tables:english-roles'

    def validate_config(self, config):
        try:
            require(dict(configuration(config)) == {'variant': ROLE_SCHEMA})
        except (ValueError, TypeError) as exc:
            raise FormatError('config', 'Select GNOSIA English role tables') from exc

    def parse(self, raw, config):
        document = super().parse(raw, config)
        signature = carrier_id(raw, document.state)
        roles = ROLE_LINKS.get(signature)
        require(roles is not None and roles.keys() <= {u.key for u in document.units})
        # The game splits speech on a vertical bar. No supported English row
        # contains it, even when the remaining control sequence is unchanged.
        require(all('|' not in row.text for row in document.state))
        units = tuple(replace(u, speaker=roles[u.key]) if u.key in roles else u
                      for u in document.units)
        return replace(document, units=units)

    def render(self, document, translations, config):
        result = super().render(document, translations, config)
        self.parse(result, config)
        return result


def setup(context):
    from .bundle_art import BundleArt
    from .player import PlayerPackage, IMAGES
    context.register_package_codec(BundleArt())
    context.register_package_codec(PlayerPackage())
    for image in IMAGES:
        context.register_image_codec(image())
    context.register_format(RoleEnglish())
    context.register_format(LinkedEnglish())
    context.register_package_codec(Package())
    context.register_format(English())
