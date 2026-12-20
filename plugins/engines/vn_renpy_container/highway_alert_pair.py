# SPDX-License-Identifier: GPL-3.0-only
"""Exact English Highway source/RPC2 pairs with one atomic public member each."""
from contextlib import contextmanager
from dataclasses import dataclass, replace
from io import BytesIO
from struct import pack, unpack_from

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit

from .archive import aliases, fail, length
from .compiled import _controls
from .compiled_editable import targets
from .highway_alert_pair_core import paired_fields, prepare_pair
from .highway_help_self_voicing import HighwayHelpAndSelfVoicing
from .highway_route import HighwayScriptRoutes, MARKER, SCRIPT, admitted
from .highway_ui import DIALECT
from .loader_package import capture


CID = "vn_renpy_container:highway-blossoms-script-routes-with-alerts"
FID = "vn_renpy_container:highway-blossoms-paired-alert-text"
VARIANT = "highway-blossoms-rpc2-paired-alert-text-v1"
PAIRS = {"options.rpyc": ("config.name",),
         "MelanieKit.rpyc": ("compatibility.body", "compatibility.title", "alert.default_title")}
PUBLIC = {f"scriptneko-pair/{name}.native": name for name in PAIRS}
KEYS = {f"paired-alert-{n}": pair for n, pair in enumerate(PAIRS)}
PHYSICAL = {filename for name in PAIRS for filename in (name, name[:-1])}
HEADER = b"SNHWPAIR1"
LIMIT = 128 * 1024


def envelope(rpy, rpyc):
    if not 0 < len(rpy) <= LIMIT or not 0 < len(rpyc) <= LIMIT:
        raise FormatError("limit", "Highway source pair exceeds its byte extent")
    return HEADER + pack("<II", len(rpy), len(rpyc)) + rpy + rpyc


def unpack(raw):
    if type(raw) is not bytes or not raw.startswith(HEADER) or len(raw) < len(HEADER) + 8:
        raise FormatError("variant", "Expected the exact Highway source/compiled pair envelope")
    first, second = unpack_from("<II", raw, len(HEADER))
    start = len(HEADER) + 8
    if (not 0 < first <= LIMIT or not 0 < second <= LIMIT or len(raw) != start + first + second):
        raise FormatError("limit", "Invalid Highway pair extent")
    return raw[start:start + first], raw[start + first:]


def controls(value):
    if not 0 < len(value) <= 4096 or "\r" in value:
        raise FormatError("text", "Alert field must be bounded Unicode text")
    result = _controls(value, percent_s=True)
    if not result or not result[1]:
        raise FormatError("control", "Alert field contains unsupported controls")
    return result


class HighwayPairedAlertText:
    api_version = 1
    format_id = FID
    version = "1.0.0"

    def __init__(self):
        self.legacy = HighwayHelpAndSelfVoicing()

    def validate_config(self, config):
        try:
            values = capture(config, 2)
        except GameAssetError as error:
            raise FormatError("config", "Expected one Highway script pair") from error
        if (set(values) != {"variant", "member"} or values["variant"] != VARIANT
                or type(values["member"]) is not str or values["member"] not in PAIRS):
            raise FormatError("config", "Expected one Highway script pair")

    def mechanism(self, raw, config):
        self.validate_config(config)
        name = config["member"]
        rpy, rpyc = unpack(raw)
        try:
            authored = paired_fields(rpy, rpyc, name)[-1]
        except (KeyError, TypeError, ValueError, RecursionError) as error:
            raise FormatError("variant", "Unexpected Highway graph or mismatched source/compiled pair") from error
        if tuple(authored) != PAIRS[name]:
            raise FormatError("variant", "The Highway pair does not expose the pinned fields")
        for value in authored.values():
            controls(value)
        legacy = self.legacy.parse(rpyc, {"variant": DIALECT, "access_file": name[:-1]}) if name == "MelanieKit.rpyc" else None
        units = legacy.units if legacy else ()
        combined = units + tuple(Unit(key, value, order=len(units) + i)
                                 for i, (key, value) in enumerate(authored.items()))
        return name, rpy, rpyc, authored, legacy, Document(FID, raw, combined, None, legacy.diagnostics if legacy else ())

    def parse(self, raw, config):
        return self.mechanism(raw, config)[-1]

    def render(self, document, translations, config):
        if type(document) is not Document:
            raise FormatError("snapshot", "Expected an intact native Highway alert document")
        name, rpy, rpyc, authored, legacy, fresh = self.mechanism(document.raw, config)
        if document != fresh:
            raise FormatError("snapshot", "This native Highway alert document changed")
        edits = targets(translations, {unit.key for unit in fresh.units})
        added = {key: value for key, value in edits.items() if key in authored and value != authored[key]}
        for key, value in added.items():
            old = authored[key]
            if value.count("\n") != old.count("\n") or controls(value) != controls(old):
                raise FormatError("control", "Preserve substitutions, style tags and line breaks in the alert")
        active = rpyc
        prior = {key: value for key, value in edits.items() if key not in authored}
        if prior:
            if legacy is None:
                raise FormatError("variant", "Unexpected previous caption route")
            active = self.legacy.render(legacy, prior, {"variant": DIALECT, "access_file": name[:-1]})
        try:
            if added:
                rpy, active, _ = prepare_pair(rpy, rpyc, name, existing_active_edit=active if prior else None, targets=added)
        except (KeyError, TypeError, ValueError, RecursionError) as error:
            raise FormatError("variant", "Cannot safely rewrite this Highway source/compiled pair") from error
        rebuilt = envelope(rpy, active)
        reread = self.parse(rebuilt, config)
        expected = tuple(replace(unit, source=edits.get(unit.key, unit.source)) for unit in fresh.units)
        if reread.units != expected:
            raise FormatError("verification", "Fresh native Highway pair did not preserve all document fields")
        return rebuilt


@dataclass(frozen=True, slots=True)
class AlertSnapshot:
    parent: ArchiveIndex
    names: tuple


class HighwayAlertPairRoutes(HighwayScriptRoutes):
    codec_id = CID

    def _visible(self, parent, context):
        if context.source_locale != "en":
            return parent.members, ()
        native = {member.name: member for member in parent.members if member.name in PHYSICAL}
        if native.keys() != PHYSICAL or any(not 0 < item.size <= LIMIT for item in native.values()):
            fail("source_fingerprint", "Both exact native Highway title/alert pairs must be present")
        active = tuple(member for member in parent.members if member.name not in PHYSICAL)
        replacements = tuple(ArchiveMember(key, f"scriptneko-pair/{name}.native",
                            len(HEADER) + 8 + native[name].size + native[name[:-1]].size) for key, name in KEYS.items())
        names = tuple((name, native[name[:-1]].key, native[name].key) for name in PAIRS)
        return (*active, *replacements), names

    def inspect(self, sources, config, *, context):
        parent = super().inspect(sources, config, context=context)
        visible, names = self._visible(parent, context)
        return ArchiveIndex(CID, visible, AlertSnapshot(parent, names))

    def _snapshot(self, index, context, config):
        if type(index) is not ArchiveIndex or index.codec_id != CID or type(index.state) is not AlertSnapshot:
            fail("index", "Expected scoped Highway alert archive")
        snapshot = index.state
        self.checked(snapshot.parent, context.source_locale, admitted(config))
        visible, names = self._visible(snapshot.parent, context)
        if index.members != visible or snapshot.names != names or any(index.member(m.key) is not m for m in index.members):
            fail("index", "Scoped Highway archive membership changed")
        return snapshot

    def _capture_pairs(self, streams, parent, names, config, context):
        raw = {}

        @contextmanager
        def capture_member(key):
            stream = BytesIO()
            yield stream
            raw[key] = stream.getvalue()

        super().read_members(streams, parent, tuple(k for _, *keys in names for k in keys), capture_member,
                             config, context=context)
        return raw

    def read_members(self, sources, index, member_keys, open_output, config, *, context):
        streams = self.inputs(sources, config, context)
        snapshot = self._snapshot(index, context, config)
        if (type(member_keys) is not tuple or len(member_keys) > len(index.members) or not callable(open_output)):
            fail("contract", "Expected bounded keys and output factory for Highway alerts")
        for key in member_keys:
            index.member(key)
        if len(set(member_keys)) != len(member_keys):
            fail("contract", "Expected unique Highway archive members")
        pair_members = tuple(key for key in member_keys if key in KEYS and snapshot.names)
        inherited = tuple(key for key in member_keys if key not in pair_members)
        if inherited:
            super().read_members(streams, snapshot.parent, inherited, open_output, config, context=context)
        if pair_members:
            names = {name: (rpy, rpyc) for name, rpy, rpyc in snapshot.names}
            selected = tuple((KEYS[key], *names[KEYS[key]]) for key in pair_members)
            raw = self._capture_pairs(streams, snapshot.parent, selected, config, context)
            for key, (_, rpy, rpyc) in zip(pair_members, selected, strict=True):
                body = envelope(raw[rpy], raw[rpyc])
                if len(body) != index.member(key).size:
                    fail("conflict", "Native Highway pair extent changed")
                with open_output(key) as output:
                    self.native.output(streams[SCRIPT], output)
                    if aliases(streams[MARKER], output) or output.write(body) != len(body):
                        fail("stream", "Invalid output stream for Highway source pair")

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        streams = self.inputs(sources, config, context)
        snapshot = self._snapshot(index, context, config)
        replacements = capture(replacements, len(index.members))
        if not replacements.keys() <= index._members_by_key.keys():
            fail("unknown_member", "Replacement outside the selected native profile")
        pair_keys = tuple(key for key in replacements if snapshot.names and key in KEYS)
        if pair_keys:
            outputs = capture(outputs, 2)
            names = {name: (rpy, rpyc) for name, rpy, rpyc in snapshot.names}
            raw = self._capture_pairs(streams, snapshot.parent,
                                      tuple((KEYS[key], *names[KEYS[key]]) for key in pair_keys), config, context)
            codec = HighwayPairedAlertText()
            for key in pair_keys:
                incoming = replacements.pop(key)
                if any(aliases(incoming, f) for f in (*streams.values(), *outputs.values(), *replacements.values())):
                    fail("stream", "Native Highway pair edit must use a separate stream")
                size = length(incoming)
                if not 0 < size <= len(HEADER) + 8 + 2 * LIMIT:
                    fail("limit", "Edited Highway pair exceeds its byte extent")
                incoming.seek(0)
                body = incoming.read(size + 1)
                incoming.seek(0)
                if len(body) != size or incoming.read(size + 1) != body or length(incoming) != size:
                    fail("conflict", "Edited Highway pair changed during capture")
                name = KEYS[key]
                source, compiled = names[name]
                format_config = {"variant": VARIANT, "member": name}
                try:
                    before = codec.parse(envelope(raw[source], raw[compiled]), format_config)
                    after = codec.parse(body, format_config)
                    if tuple(item.key for item in before.units) != tuple(item.key for item in after.units):
                        fail("verification", "Edited Highway pair changed its original member identities")
                    edits = {old.key: new.source for old, new in zip(before.units, after.units, strict=True)
                             if old.source != new.source}
                    if codec.render(before, edits, format_config) != body:
                        fail("verification", "Edited Highway pair includes opaque changes")
                    rpy, rpyc = unpack(body)
                except FormatError as error:
                    raise GameAssetError("variant", "Invalid native Highway alert pair edit") from error
                replacements[source], replacements[compiled] = BytesIO(rpy), BytesIO(rpyc)
        super().rebuild(streams, snapshot.parent, replacements, outputs, config, context=context)
