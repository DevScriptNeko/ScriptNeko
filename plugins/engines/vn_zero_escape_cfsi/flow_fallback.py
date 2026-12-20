# SPDX-License-Identifier: GPL-3.0-only
"""The four stock ZTD flow labels resolved by the English gettext fallback."""

from collections.abc import Mapping
from dataclasses import replace
from gettext import GNUTranslations
from hashlib import sha256
from io import BytesIO

from scriptneko.sdk import Document, FormatError, Unit
from .archive import exact, fail as archive_fail, index_directory, size_of
from .dialogue import fail, visible
from .english_ui_mo import MAX_BYTES as MO_LIMIT
from .negative_actor_archive import CfsiNegativeLiteralActorArchive

FORMAT = 'vn_zero_escape_cfsi:en-flow-fallback'
FORMAT_VARIANT = 'ztd-en-four-native-flow-fallbacks-v1'
ARCHIVE = 'vn_zero_escape_cfsi:en-flow-fallback-archive'
ARCHIVE_VARIANT = 'ztd-cfsi-en-flow-fallback-and-static-v1'
FLOW, SCRIPT, CATALOG = 'db/flow.bin', 'system/glflow_detail.rtz', 'locale/us.mo'
SCRIPT_PIN = '03b5037d61c90803f384121a8a6a42253fdb70aec74d2f2ea8acce64690b0b60'
KEY_PIN = 'e8e1b801f4692b98a6e00e40c1dcc3456928bb775fb8b30ec222f61e439d7ab0'
FLOW_NORMALIZED_PIN = '124cc1ff06274388a91e8a03642263728ce87e19cb51123dcb0e9cf6f88d8b07'
SCENES = ('s18aa1','s78xc1','s78yq1','s78zd1')
GAPS = (2271,17462,112,112)
TAIL = 1105
MAGIC = b'ZTD-English-flow-fallbacks\0'
KEYS_BYTES = 925 * 32
BASE_BYTES = sum(GAPS) + TAIL
MAX_LENGTH = 65535


def encoded(value):
    try:
        data = value.encode('utf-8')
    except UnicodeError:
        fail('encoding', 'ZTD flow label requires valid UTF-8')
    if not 0 < len(data) <= MAX_LENGTH:
        fail('limit', 'ZTD flow label exceeds its UTF-8 field extent')
    size = bytes([len(data)]) if len(data)<252 else b'\xfc'+len(data).to_bytes(2,'little')
    return size + data


def table(raw):
    if type(raw) is not bytes or not BASE_BYTES+8 <= len(raw) <= BASE_BYTES+4*(MAX_LENGTH+3):
        fail('layout', 'ZTD flow table has an unsupported byte extent')
    position = 0
    literals = []
    normalized = sha256()
    for gap in GAPS:
        start = position + gap
        if start >= len(raw):
            fail('layout', 'ZTD flow label field is truncated')
        normalized.update(raw[position:start]+b'\0')
        position = start + 1
        length = raw[start]
        if length>252:
            fail('layout', 'ZTD flow label has an unknown length marker')
        if length == 252:
            length = int.from_bytes(raw[position:position+2],'little')
            position += 2
            if length < 252:
                fail('layout', 'ZTD flow label has a noncanonical length')
        end = position + length
        if length == 0 or end > len(raw):
            fail('layout', 'ZTD flow label exceeds its native boundary')
        try:
            value = raw[position:end].decode('utf-8')
        except UnicodeError:
            fail('encoding', 'ZTD flow label is malformed UTF-8')
        if not visible(value):
            fail('text', 'ZTD flow label must retain visible text')
        literals.append((start,end,value))
        position = end
    normalized.update(raw[position:])
    if len(raw)-position!=TAIL or normalized.hexdigest()!=FLOW_NORMALIZED_PIN:
        fail('edition', 'Data outside the four independently qualified ZTD flow labels differs')
    return tuple(literals)


class ZtdFlowFallback:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant':FORMAT_VARIANT}:
            fail('config', 'Select the four stock English flow fallback entries')

    def parse(self, raw, config):
        self.validate_config(config)
        prefix_end=len(MAGIC)+KEYS_BYTES
        if type(raw) is not bytes or not raw.startswith(MAGIC) or len(raw)<=prefix_end:
            fail('envelope', 'ZTD flow labels require their stock catalogue key envelope')
        hashes = raw[len(MAGIC):prefix_end]
        if sha256(hashes).hexdigest()!=KEY_PIN:
            fail('edition', 'The original English lookup keys differ')
        keys = frozenset(hashes[i:i+32] for i in range(0,len(hashes),32))
        fields = table(raw[prefix_end:])
        if any(sha256(value.encode('utf-8')).digest() in keys for _,_,value in fields):
            fail('conflict', 'A flow fallback label collides with an English catalogue lookup key')
        units = tuple(Unit(f'flow-{scene}', value, order=i) for i,(scene,(_,_,value)) in enumerate(zip(SCENES,fields,strict=True)))
        return Document(self.format_id, raw, units, (prefix_end, fields))

    def render(self, document, replacements, config):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            fail('contract', 'ZTD flow operation requires a source snapshot and replacements')
        before = self.parse(document.raw, config)
        if before!=document or before.state!=document.state:
            fail('snapshot', 'ZTD flow snapshot differs from its source')
        edits = dict(replacements)
        if edits.keys()-{unit.key for unit in before.units} or any(type(value) is not str for value in edits.values()):
            fail('key', 'Only the four inspected flow entries may be edited')
        prefix_end, fields = before.state
        raw = document.raw[prefix_end:]
        parts, cursor = [document.raw[:prefix_end]], 0
        desired = []
        for unit,(start,end,source) in zip(before.units,fields,strict=True):
            value = edits.get(unit.key,source)
            if not visible(value):
                fail('text', 'ZTD flow label must retain visible text')
            parts.extend((raw[cursor:start],raw[start:end] if value==source else encoded(value)))
            desired.append(replace(unit,source=value))
            cursor=end
        parts.append(raw[cursor:])
        rendered=b''.join(parts)
        if self.parse(rendered,config).units!=tuple(desired):
            fail('verify', 'Edited ZTD flow fields changed on reopening')
        return rendered


class CfsiFlowFallbackArchive(CfsiNegativeLiteralActorArchive):
    codec_id = ARCHIVE

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {'variant':ARCHIVE_VARIANT}:
            archive_fail('config', 'Select the exact ZTD English flow and actor projection')

    def project(self, source):
        entries, base, state, prefixes, _ = super().project(source)
        slots = {entry.name:entry for entry in entries}
        if not {FLOW,SCRIPT,CATALOG} <= slots.keys() or slots[CATALOG].size > MO_LIMIT or slots[SCRIPT].size > MO_LIMIT:
            archive_fail('edition', 'The ZTD flow table, runtime script or English catalogue is absent')
        source.seek(base+slots[SCRIPT].offset)
        if sha256(exact(source,slots[SCRIPT].size)).hexdigest()!=SCRIPT_PIN:
            archive_fail('edition', 'The stock ZTD flow lookup routine differs')
        source.seek(base+slots[CATALOG].offset)
        try:
            catalog = GNUTranslations(BytesIO(exact(source,slots[CATALOG].size)))._catalog
            hashes = b''.join(sorted(sha256(key.encode('utf-8')).digest() for key in catalog))
        except (OSError, ValueError, AttributeError):
            archive_fail('edition', 'The ZTD catalogue no longer has the qualified gettext layout')
        if len(hashes)!=KEYS_BYTES or sha256(hashes).hexdigest()!=KEY_PIN:
            archive_fail('edition', 'The ZTD English lookup keys differ')
        prefixes[FLOW] = MAGIC + hashes
        index = replace(index_directory(entries,state,prefixes),codec_id=ARCHIVE)
        return entries, base, state, prefixes, index

    def rebuild(self, source, index, replacements, output, config):
        slots, _, _, _ = self.checked(source,index,config)
        flow_key, = (key for key,slot in slots.items() if slot.name==FLOW)
        if isinstance(replacements,Mapping) and flow_key in replacements:
            incoming = dict(replacements)
            replacement = incoming[flow_key]
            extent = size_of(replacement)
            if extent > len(MAGIC)+KEYS_BYTES+BASE_BYTES+4*(MAX_LENGTH+3):
                archive_fail('limit', 'Projected ZTD flow label table is too large')
            replacement.seek(0)
            raw = exact(replacement,extent)
            try:
                ZtdFlowFallback().parse(raw,{'variant':FORMAT_VARIANT})
            except FormatError as error:
                archive_fail(error.diagnostic.code,str(error))
            incoming[flow_key]=BytesIO(raw)
            replacements=incoming
        return super().rebuild(source,index,replacements,output,config)


# SPDX-License-Identifier: GPL-3.0-only
# Supplementary exact quest records in the English manual profile.
from .rtz import (
    ENVELOPE,
    actor_names,
    functions,
    instructions,
    literal_int,
    MAX_INFLATED,
)
import json
import zlib

PINS = {'s21yq1': ('eeed28926f1e00e88a42317fd1b4f0f04cfafce4d30f0f99c293d8d52f9a3b4b', 'd559aa3913cb87f2bd98a3ccaeb9315160738ecc0587ff94694b924f7cf33965', 413, 'ebd9be722e7d35a8cdce6e9a9cbba6c0c53622207fce6fe28ca02e6291bcf358'), 's21zd1': ('77fe9007fb05fd4a8bdbcb4c2551bf5f3d135429fddedf722e876cd2ef7be1f9', '4377720eae3e2296a0e4678b0c832c5d22c243e9d891d479f6ea4bc8efb0ddc3', 508, 'd70339ca15572d04c6dfb42cc6ff582b8b22fe73078838b3b0e08ac51ba98d1f'), 's21zd2': ('b95d805d4bbdbb4e4f5e4ce0469e27bf0100da54ed1e8d1bd1be763ef5cc6da2', '9d172a5a040cfd5ade70c5f01a230521c96a16e7aa287a540684486facf1991b', 393, 'b3bd2e29b051cd8d992199a0885f468dbd5383e58550008c55471fac41a63413'), 's22xc1': ('a88754e351207d2e698a2175945a841101961b24ef97557bccdb476daec43974', '3b91919d29f2e58a6cae8e42840765df214c8b5061b0b7083922f3df90236052', 362, '6c15a122f4bfe1c86f380af03f756a91bc2b259f00a81d706bec98e8987053d7'), 's22zd1': ('2b1f2a52a4f2c615b6eb969dd1b88b28c5f7d4979d1dc8ee05a6253e4e9b9db8', 'dc72f03eb1d963bd0c81153bdde9d6c2734ddc502604aaa8e37f6ba3956dcada', 419, 'f41618b85f245e76b27656f8814f385ebea190c8d89a2ccf4b85fe372b9c66d6'), 's23xc1': ('aeb8f7a8c94f27e3e9770fd6aee8852d05acf644dfe36dc19fb70d91fcef37eb', '22c24ca89c051cd005b2822c09d0f67129f5df94eb0457c3525760f0ecd51863', 331, 'a9cfec9379775201843dc9aec7069d33f20a7e7e65c3039b116d840aaf59682e'), 's23yq1': ('a79c168b52e4e46adebfee8e08cb5a58f30c4d63dc18974f914dee6c656c08b5', '95a61493c8fd3489a1d32816683422af251426fb2133a34575faf6a1e45af385', 398, 'bd490472fbe9e907a183cdbc6488c20dfb146f41e4bf1c327a8b630e187f6cc3'), 's23yq2': ('d4e115a43d7fcc58a85adf207564b2ca8b885530b758ad600dea0a1d99e450c3', '6a0aca4f08755de34b9470998d5150d9864505a93c9ed3b2efff406191e6e9b7', 505, '19da95b6b83ae05205c79dce5b486c7dd2b18bb5c61905e251a026611c742d4c'), 's23zd1': ('d590a3a1057b4fc759e92bc7049230df28f966d06cc852da7d4e1903b3a5fa99', '1d2654d256c57fac18f4fd4b6fa1ddb9aa81e4b3989255749dc983fdf6d9c53c', 530, '1d6e9adf848584169e0ed9b30d9d35e75fc187911b70f0f5e6f564e03628acbb'), 's32xc1': ('5db9b977a00f1cbe14bf47b0a1d8e5c47e050425635a2bacf4a095ed6e88500b', 'dadde90cab3031833641c40a4bdc6a9a45adab3a44ec4445c00ea618f17373a9', 614, 'd1c2201593e8b6bf5438095ecd290dfb5958f88a01b0fc25a9a39e8c1251b790'), 's32xc2': ('1b83488dd2bffbafd691fcdd17f23bbd52c5885b50aa3e567d3b688f53ba32b8', 'a909858e8ec46e5a54d0371ae09448a53439534c74d7aaa0ed4aed668fef48a0', 490, '8567e3ae2ddc1eb77d1a1abe49f4b597b4fffc39bc139761d93791ed2b4f10db'), 's32xc3': ('6707e12f9ac9aa9331a39034e9810073aac6d45c8c0bf5e9c011c9ce95d6feed', 'b88ca5ccb599ea6b629eb0db0600ef1d26df8928894ba452b71a6057a4b9b4f8', 319, 'e24d22e244efb11a9d7aea89eb8de14768e9ba19923834145f677d0540a111aa'), 's32zd1': ('4ddbb3b6a002f8c784c2077c948407e9998ef535ddc67a55557a4991618f6e10', '5fa98a2a56a70d3c90fa64e1ba15c84d1a1bc16a5f24dd956ebcfeafbb0df077', 340, 'ad5e5f3f9a815588eabce93fe3ad744b9633f90879b24d0b61b3866f3cd41945')}


def quest_roles(raw, roster):
    try:
        table = functions(raw)
        (constructor,) = [
            i for i, (tag, n, _) in enumerate(table) if tag == 0x5772ECC0 and n == 3
        ]
    except ValueError, zlib.error:
        archive_fail(
            "edition", "The reviewed quest constructor is missing or ambiguous"
        )
    roles = {}
    for _, _, body in table:
        rows = instructions(body)
        for pos in range(6, len(rows)):
            r = rows[pos]
            if (
                r[0] != 90
                or r[3] != 3
                or int.from_bytes(r[1:3], "little") != constructor
            ):
                continue
            row = rows[pos - 6 : pos]
            if tuple(op[0] for op in row) != (88, 10, 84, 11, 84, 14):
                continue
            ident, slot = literal_int(row[1]), literal_int(row[3])
            if roles.setdefault(ident, slot) != slot:
                archive_fail("conflict", "Conflicting quest role slots")
    return {k: v for k, v in roles.items() if v in roster}


class CfsiQuestActors(CfsiFlowFallbackArchive):
    codec_id = "vn_zero_escape_cfsi:en-quest-actor-flow-archive"

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {
            "variant": "ztd-cfsi-en-quest-actor-flow-v1"
        }:
            archive_fail("config", "Select the exact English quest role projection")

    def project(self, source):
        from .dialogue import ZtdSubtitles, VARIANT as text_variant

        entries, base, state, prefixes, _ = super().project(source)
        slots = {e.name: e for e in entries}
        roster = actor_names(slots)

        def read(name, pin=None):
            slot = slots.get(name)
            if slot is None or slot.size > MAX_INFLATED:
                archive_fail(
                    "edition", "A quest event or table is missing or exceeds its budget"
                )
            source.seek(base + slot.offset)
            raw = exact(source, slot.size)
            if pin and sha256(raw).hexdigest() != pin:
                archive_fail("edition", "A reviewed event has changed")
            return raw

        for scene, (av, quest, count, digest) in PINS.items():
            read(f"event/{scene}_avn.rtz", av)
            candidates = quest_roles(read(f"event/{scene}_que.rtz", quest), roster)
            table = f"locale/{scene}.bin"
            if table not in prefixes:
                archive_fail("edition", "Missing English subtitle metadata")
            try:
                doc = ZtdSubtitles().parse(read(table), {"variant": text_variant})
            except FormatError as error:
                archive_fail("edition", str(error))
            keys = {int(u.key.split("-")[1]) for u in doc.units}
            admitted = {k: v for k, v in candidates.items() if k in keys}
            if (
                len(admitted) != count
                or sha256(json.dumps(admitted, sort_keys=True).encode()).hexdigest()
                != digest
            ):
                archive_fail("conflict", "A quest identity or speaker link has changed")
            names = json.loads(prefixes[table][len(ENVELOPE) + 4 :])
            for k, slot in admitted.items():
                if str(k) in names:
                    archive_fail(
                        "conflict", "An existing subtitle speaker would be replaced"
                    )
                names[str(k)] = roster[slot]
            payload = json.dumps(names, sort_keys=True, separators=(",", ":")).encode(
                "ascii"
            )
            prefixes[table] = ENVELOPE + len(payload).to_bytes(4, "little") + payload
        return (
            entries,
            base,
            state,
            prefixes,
            replace(index_directory(entries, state, prefixes), codec_id=self.codec_id),
        )


# SPDX-License-Identifier: GPL-3.0-only
# Only admitted secondary-log IDs and the direct primary log for one scene.
CONDITIONAL_PINS = {'s20xc1': ('28df5fe914de3f873541703b0716d59404ef4773050fbbbef4afe658230b94e4', None, {'11216': 10}), 's20yq1': ('9129db0861929a3dbe7916873d7a081f6fff5dbad36d216c1d2ee19ae8b1d13d', None, {'11359': 6, '11466': 10}), 's20zd1': ('68fd679e5def17b8dd9e09658d9cf389a2b22a54d46345f9c423b5456bcd8d3a', None, {'11629': 8, '11689': 10}), 's21yq1': ('eeed28926f1e00e88a42317fd1b4f0f04cfafce4d30f0f99c293d8d52f9a3b4b', None, {'11831': 10, '12119': 4}), 's21zd2': ('b95d805d4bbdbb4e4f5e4ce0469e27bf0100da54ed1e8d1bd1be763ef5cc6da2', None, {'12545': 9, '12653': 10}), 's22zd1': ('2b1f2a52a4f2c615b6eb969dd1b88b28c5f7d4979d1dc8ee05a6253e4e9b9db8', None, {'13163': 10}), 's31yq1': ('6f104570707b0fb5ef1e7e556ad45d28c24e6c2c6ac1ac251d452abaf45f83f7', None, {'15058': 10}), 's32xc1': ('5db9b977a00f1cbe14bf47b0a1d8e5c47e050425635a2bacf4a095ed6e88500b', None, {'15264': 3, '15534': 1}), 's32xc2': ('1b83488dd2bffbafd691fcdd17f23bbd52c5885b50aa3e567d3b688f53ba32b8', None, {'15786': 2}), 's32zd1': ('4ddbb3b6a002f8c784c2077c948407e9998ef535ddc67a55557a4991618f6e10', None, {'16354': 10}), 's39xc1': ('ec9f1330accd54449d54db57303edc2b9e41db8dd4240b971c9ddb0f5c5c83dd', None, {'17218': 2, '17230': 2}), 's39yq1': ('3b6b430c967ba7c25ad7d6d70f3050c0506a5541780d4c15572ab1afe35850f1', None, {'17326': 5, '17331': 4}), 's39zd1': ('db00b64ec941f70e37228754d57bdac8ab835d26030304c7c8cb0c40431d4373', None, {'17467': 8}), 's40aa1': ('a9f5de5970b7587c80b8f06a6736c4ef95fb0aa762444f8955439a5bf7c01b73', None, {'7841': 3, '17567': 2, '17579': 4, '17677': 11, '17712': 11, '17762': 11, '17841': 3}), 's81xc1': ('7bafd31869410bac4fa7a8481f70b6b72b178013fff336c06761aeda8e66f85d', None, {'17967': 10}), 's99aa1': ('9afe753808b278f79cb045774e935a6ec1552b040a976c39cd45a082be02050b', None, {'18188': 1}), 's23zd1': ('d590a3a1057b4fc759e92bc7049230df28f966d06cc852da7d4e1903b3a5fa99', '1d2654d256c57fac18f4fd4b6fa1ddb9aa81e4b3989255749dc983fdf6d9c53c', {'1071403': 7, '1201103': 7, '1071404': 9, '1201104': 9, '1071405': 7, '1201105': 7, '1071406': 9, '1201106': 9, '1071407': 7, '1201107': 7, '1071409': 7, '1201109': 7, '1071411': 9, '1201111': 9, '1071412': 7, '1201112': 7, '1071413': 9, '1201113': 9})}


class CfsiConditionalActors(CfsiQuestActors):
    codec_id = "vn_zero_escape_cfsi:en-conditional-role-flow-archive"

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != {
            "variant": "ztd-cfsi-en-conditional-role-flow-v1"
        }:
            archive_fail("config", "Select the exact English conditional role profile")

    def project(self, source):
        from .dialogue import ZtdSubtitles, VARIANT as text_variant

        entries, base, state, prefixes, _ = super().project(source)
        slots = {e.name: e for e in entries}
        roster = actor_names(slots)

        def read(name):
            f = slots.get(name)
            if f is None or f.size > MAX_INFLATED:
                archive_fail("edition", "Missing English event or table")
            source.seek(base + f.offset)
            return exact(source, f.size)

        for scene, (pin, quest_pin, actors) in CONDITIONAL_PINS.items():
            if sha256(read(f"event/{scene}_avn.rtz")).hexdigest() != pin:
                archive_fail("edition", "The reviewed conditional event changed")
            table = f"locale/{scene}.bin"
            if table not in prefixes:
                archive_fail("conflict", "Missing English subtitle metadata")
            try:
                doc = ZtdSubtitles().parse(read(table), {"variant": text_variant})
            except FormatError as error:
                archive_fail("edition", str(error))
            names = json.loads(prefixes[table][len(ENVELOPE) + 4 :])
            keys = [u.key.split("-")[1] for u in doc.units]
            for key, slot in sorted(actors.items(), key=lambda x: int(x[0])):
                if key in names or keys.count(key) != 1 or slot not in roster:
                    archive_fail(
                        "conflict", "Conditional subtitle identity or actor changed"
                    )
                if quest_pin:
                    if (
                        scene != "s23zd1"
                        or sha256(read(f"event/{scene}_que.rtz")).hexdigest()
                        != quest_pin
                    ):
                        archive_fail("conflict", "The calculated role source changed")
                elif int(key) > 10000:
                    if names.get(str(int(key) - 10000)) != roster[slot]:
                        archive_fail(
                            "conflict",
                            "Conditional and primary source roles do not agree",
                        )
                elif (scene, key) != ("s40aa1", "7841"):
                    archive_fail("conflict", "Unexpected direct subtitle ID")
                names[key] = roster[slot]
            payload = json.dumps(names, sort_keys=True, separators=(",", ":")).encode(
                "ascii"
            )
            prefixes[table] = ENVELOPE + len(payload).to_bytes(4, "little") + payload
        return (
            entries,
            base,
            state,
            prefixes,
            replace(index_directory(entries, state, prefixes), codec_id=self.codec_id),
        )
