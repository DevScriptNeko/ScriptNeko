# SPDX-License-Identifier: GPL-3.0-only
"""CFSI Japanese projection with a native actor roster outside physical RTZ."""

from collections.abc import Mapping
from dataclasses import replace
import json

from scriptneko.sdk import ArchiveIndex, FormatError

from .archive import CfsiArchive, aliases, directory, exact, fail, index_directory, size_of
from .rtz import EVENT, actor_names
from .rtz_named import ROSTER_MARKER, U32, ZtdNamedRtz, FORMAT_CONFIG

ID = "vn_zero_escape_cfsi:ja-context-archive"
VARIANT = "ztd-cfsi-japanese-actor-rtz-v1"


class CfsiJapaneseArchive(CfsiArchive):
    codec_id = ID

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {"variant": VARIANT}:
            fail("config", "Select the exact ZTD Japanese CFSI adapter")

    def project(self, source):
        entries, base, state = directory(source)
        raw = json.dumps(actor_names(slot.name for slot in entries), sort_keys=True,
                         separators=(",", ":")).encode("ascii")
        prefix = ROSTER_MARKER + U32.pack(len(raw)) + raw
        prefixes = {slot.name: prefix for slot in entries if EVENT.fullmatch(slot.name)}
        metadata = index_directory(entries, state, prefixes)
        return entries, base, state, prefixes, replace(metadata, codec_id=ID)

    def inspect(self, source, config):
        self.validate_config(config)
        return self.project(source)[-1]

    def checked(self, source, index, config):
        self.validate_config(config)
        entries, base, state, prefixes, fresh = self.project(source)
        if type(index) is not ArchiveIndex or fresh != index or fresh.state != index.state:
            fail("conflict", "Japanese CFSI directory changed after inspection")
        members = dict(zip((member.key for member in fresh.members), entries, strict=True))
        return members, base, state, prefixes

    def adapter_for(self, member):
        return ZtdNamedRtz(), FORMAT_CONFIG

    def rebuild(self, source, index, replacements, output, config):
        members, base, _, prefixes = self.checked(source, index, config)
        if not isinstance(replacements, Mapping) or set(replacements) - members.keys():
            fail("stream", "Japanese CFSI rebuild requires known replacement members")
        for key, replacement in replacements.items():
            member = members[key]
            prefix = prefixes.get(member.name)
            if prefix is None:
                continue
            if aliases(source, replacement) or aliases(output, replacement):
                fail("stream", "Japanese RTZ replacement cannot alias a native input or output")
            size = size_of(replacement)
            if not len(prefix) < size <= 2 * 1024**2 + len(prefix):
                fail("bounds", "Japanese RTZ replacement size exceeds the verified source budget")
            try:
                adapter, format_config = self.adapter_for(member.name)
                source.seek(base + member.offset)
                original = adapter.parse(prefix + exact(source,member.size),format_config)
                replacement.seek(0)
                raw = exact(replacement,size)
                candidate = adapter.parse(raw,format_config)
                if len(candidate.units)!=len(original.units):
                    fail("variant", "Japanese RTZ replaced or removed visible unit identity")
                edits = {before.key:after.source for before,after in
                         zip(original.units,candidate.units,strict=True) if before.source!=after.source}
                if adapter.render(original,edits,format_config)!=raw:
                    fail("variant", "Japanese RTZ replacement is not original-based rendering")
            except FormatError as error:
                fail("variant", "Japanese RTZ replacement failed normal source verification")
        super().rebuild(source,index,replacements,output,config)

