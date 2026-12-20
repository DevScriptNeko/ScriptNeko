# SPDX-License-Identifier: GPL-3.0-only
"""Write through exact DR2 US-installation LIN edits to one-to-one PAK mirrors."""
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

from scriptneko.sdk import FormatError
from scriptneko.sdk import ArchiveIndex

from .archive import _fail, _length
from .batch_archive import BatchedAgarWadCodec
from .lin_text import Lin2FixedText, VARIANT as LIN
from .pak import DanganPakCodec, VARIANT as PAK


ID = "vn_agar:dr2-us-direct-lin-mirror-wad"
VARIANT = "dr2-us-agar-stock-direct-lin-mirror-v1"
CONFIG = {"variant": VARIANT, "name_encoding": "utf-8"}
MAP_PIN = "d3be44b2533e4a78da2a5158a14f58206104df54ac5dd3aeca3791c56adfd1a0"
MAX_LIN = 128 * 1024
MAX_PAK = 512 * 1024
FIXED = {"variant": LIN}
OFFSET_LIST = {"variant": PAK}


def pin(data):
    return sha256(data).hexdigest()


def enrolled():
    raw = Path(__file__).with_name("dr2_lin_mirrors_en.json").read_bytes()
    if pin(raw) != MAP_PIN:
        _fail("lineage", "Exact DR2 US-installation LIN mirror enrollment changed")
    return json.loads(raw)


def validate_literal_replacement(original, replacement, editor):
    try:
        baseline = editor.parse(original, FIXED)
        modified = editor.parse(replacement, FIXED)
        edits = {unit.key: unit.source for unit in modified.units}
        if editor.render(baseline, edits, FIXED) != replacement:
            _fail("document_integrity", "A DR2 mirror edit changed bytes outside its original literal fields")
    except FormatError as error:
        _fail("document_integrity", f"DR2 mirrored LIN requires the existing literal grammar ({error.diagnostic.code})")


@dataclass(frozen=True)
class _Projection:
    native: ArchiveIndex
    members: tuple


class Dr2MirrorAgar(BatchedAgarWadCodec):
    literal_editor = Lin2FixedText
    codec_id = ID
    version = "1.1.0"

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            _fail("config", "Select the exact DR2 US-installation AGAR direct-LIN write-through rule")

    def _visible(self, native, banks):
        if any(native.member(key).name != route[0] for key, route in banks.items()):
            _fail("lineage", "DR2 derived script banks do not match their enrolled paths")
        return tuple(member for member in native.members if member.key not in banks)

    def inspect(self, source, config):
        native = super().inspect(source, config)
        visible = self._visible(native, enrolled()["banks"])
        return ArchiveIndex(self.codec_id, visible, _Projection(native, visible))

    def _native(self, index, banks):
        if (type(index) is not ArchiveIndex or index.codec_id != self.codec_id
                or type(index.state) is not _Projection or index.members is not index.state.members
                or type(index.state.native) is not ArchiveIndex):
            _fail("index", "DR2 write-through requires its original projected index")
        canonical = self._visible(index.state.native, banks)
        if len(canonical) != len(index.members) or any(
                native is not visible for native, visible in zip(canonical, index.members, strict=True)):
            _fail("index", "DR2 direct-LIN projection differs from its native member list")
        # The base reader and writer admit this index through the full
        # canonical AGAR checks before reading or emitting physical bytes.
        return index.state.native

    def metadata_summary(self, source, config):
        visible = self.inspect(source, config)
        state = visible.state.native.state
        extensions = Counter(m.name.rsplit(".", 1)[-1].lower() if "." in m.name else "<none>"
                             for m in visible.members)
        return {"version": [1, 1], "extra_header_bytes": 0, "member_count": len(visible.members),
                "member_bytes": sum(m.size for m in visible.members), "directory_count": state.directory_count,
                "child_count": state.child_count, "metadata_bytes": len(state.metadata),
                "extension_counts": dict(sorted(extensions.items())), "payload_read": False,
                "inner_formats_decoded": 0, "offset_base": "complete metadata end"}

    def read_member(self, source, index, member_key, output, config):
        banks = enrolled()["banks"]
        native = self._native(index, banks)
        if type(member_key) is not str or member_key in banks:
            _fail("unknown_member", "DR2 derived script banks are outside the public index")
        return super().read_member(source, native, member_key, output, config)

    def read_members(self, source, index, member_keys, open_output, config):
        banks = enrolled()["banks"]
        native = self._native(index, banks)
        if type(member_keys) is not tuple:
            _fail("contract", "DR2 batch reads require a tuple of public member keys")
        if any(type(key) is not str or key in banks for key in member_keys):
            _fail("unknown_member", "DR2 derived script banks are outside the public index")
        return super().read_members(source, native, member_keys, open_output, config)

    def rebuild(self, source, index, replacements, output, config):
        map_ = enrolled()
        native = self._native(index, map_["banks"])
        state = self._checked(source, native, config)
        if source is output or not isinstance(replacements, Mapping):
            _fail("stream", "DR2 mirror rebuilding needs separate source, output and replacement streams")
        if (state.source_size, state.signature.hex()) != (map_["stock_size"], map_["directory_sha256"]):
            _fail("lineage", "DR2 mirror writer requires the exact stock US WAD directory and extent")
        pending, synchronized = {}, defaultdict(dict)
        editor = self.literal_editor(self.cancellation)
        for key, supplied in replacements.items():
            self._check()
            member = self._member(state, key)
            if supplied is source or supplied is output:
                _fail("stream", "DR2 mirror replacement streams must remain independent")
            if key in map_["banks"]:
                _fail("conflict", "DR2 mirrored script PAKs can only be updated through the verified direct LIN")
            pending[key] = supplied
            route = map_["direct_to_pak"].get(key)
            ambiguity = map_["ambiguous_direct"].get(key)
            if route is None and ambiguity is None:
                if member.name.startswith("Dr2/data/us/script/") and member.name.endswith(".lin"):
                    length = _length(supplied)
                    if not 12 <= length == member.size <= 4 * 1024**2:
                        _fail("document_integrity", "A DR2 direct LIN edit must preserve its exact extent")
                    stock = self._read(source, member.state.offset, member.size)
                    proposed = self._read(supplied, 0, length)
                    if proposed != stock:
                        validate_literal_replacement(stock, proposed, editor)
                    pending[key] = BytesIO(proposed)
                continue
            name, size, checksum = (route or ambiguity)[:3]
            length = _length(supplied)
            if ((member.name, member.size, length) != (name, size, size) or member.size > MAX_LIN):
                _fail("lineage", "DR2 mirror direct member identity or fixed extent changed")
            stock = self._read(source, member.state.offset, size)
            if pin(stock) != checksum:
                _fail("lineage", "DR2 mirror original direct LIN does not match its enrolled digest")
            proposed = self._read(supplied, 0, length)
            # Capture direct bytes once so subsequent upload mutation cannot
            # make the direct file differ from its prepared mirror.
            pending[key] = BytesIO(proposed)
            if proposed == stock:
                continue
            if ambiguity is not None:
                _fail("conflict", "A native DR2 LIN body has ambiguous scene aliases and remains read-only")
            validate_literal_replacement(stock, proposed, editor)
            bank, ordinal, pad = route[3:]
            synchronized[bank][ordinal] = stock, proposed, pad
        for key, edits in synchronized.items():
            self._check()
            member = self._member(state, key)
            name, checksum, size = map_["banks"][key]
            if (member.name, member.size) != (name, size) or size > MAX_PAK:
                _fail("lineage", "DR2 mirror target PAK identity or extent changed")
            stock_bank = self._read(source, member.state.offset, size)
            if pin(stock_bank) != checksum:
                _fail("lineage", "DR2 mirror PAK does not match the exact enrolled stock bytes")
            pak = DanganPakCodec(self.cancellation).inspect(BytesIO(stock_bank), OFFSET_LIST)
            updated = bytearray(stock_bank)
            for ordinal, (original, proposed, pad) in edits.items():
                child = pak.members[ordinal]
                start = child.state.offset
                end = start + len(original)
                if child.size != len(original) + pad or stock_bank[start:end] != original or any(
                        stock_bank[end:start + child.size]):
                    _fail("lineage", "DR2 mirror child bytes or exact exterior alignment changed")
                updated[start:end] = proposed
            pending[key] = BytesIO(updated)
        stock_hash = sha256()
        for block in self._blocks(source, 0, state.source_size):
            stock_hash.update(block)
        if stock_hash.hexdigest() != map_["stock_wad_sha256"]:
            _fail("lineage", "DR2 mirror writer requires the exact stock US WAD contents")
        return super().rebuild(source, native, pending, output, config)
