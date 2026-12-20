# SPDX-License-Identifier: GPL-3.0-only
"""Opt-in bounded Tokyo Babel chapter-title fields beside authored dialogue."""

from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import replace

from scriptneko.sdk import Document, FormatError, Unit

from .authored_source_roles import VARIANT as DIALOGUE_VARIANT, TokyoBabelAuthoredSourceRoles
from .msc import CONTROLS, MAX_FILE, MAX_TEXT, OPS, U32, bounded_text, fail, number


FORMAT = 'vn_propeller_plain:msc-authored-dialogue-and-chapter-titles'
VARIANT = 'tokyo-babel-en-authored-dialogue-and-chapter-titles-v1'
TITLE_COMMAND = 0x010d
NATIVE = TokyoBabelAuthoredSourceRoles()


def chapter_fields(raw, code):
    # The ordinary authored parser has already validated opcode layout and bounds.
    position = code
    keys, chapters = set(), []
    while position<len(raw):
        opcode = int.from_bytes(raw[position:position+2],'big')
        position += 2
        if opcode==TITLE_COMMAND:
            ordinal = number(raw,position+1)
            if raw[position] or not 1<=ordinal<=72 or ordinal in keys:
                fail('chapter_layout','Unexpected title record flags or ordinal')
            keys.add(ordinal)
        for width in OPS[opcode]:
            if width>=0:
                position += width
            else:
                start = position
                position += 4+number(raw,position)
                if opcode==TITLE_COMMAND:
                    first = raw[start+4:position]
                    second = position+4+number(raw,position)
                    if second!=position+4:
                        fail('chapter_layout','Unexpected nonempty second title operand')
                    if first:
                        try:
                            title = first.decode('cp932',errors='strict')
                        except UnicodeError as error:
                            raise FormatError('encoding','Chapter title must be ordinary CP932') from error
                        if not bounded_text(title):
                            fail('literal','Chapter title must be one bounded single line')
                        chapters.append((f'chapter-{ordinal:03d}',title,start,position))
                    position = second
                    break
    return tuple(chapters)


class TokyoBabelMscChapterTitles:
    api_version = 1
    version = '1.0.0'
    format_id = FORMAT

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or config.keys()!={'variant','member'} or config['variant']!=VARIANT:
            fail('config','Select one exact plain Tokyo Babel chapter-title scenario member')
        NATIVE.validate_config({'variant':DIALOGUE_VARIANT,'member':config['member']})

    def parse(self,raw,config):
        self.validate_config(config)
        authored = NATIVE.parse(raw,{'variant':DIALOGUE_VARIANT,'member':config['member']})
        chapters = chapter_fields(raw,authored.state[0].code)
        titles = tuple(Unit(key,title,order=len(authored.units)+index) for index,(key,title,_,_) in enumerate(chapters))
        return Document(self.format_id,raw,authored.units+titles,(authored.state,chapters))

    def render(self,document,replacements,config):
        if type(document) is not Document or not isinstance(replacements,Mapping):
            fail('contract','Chapter export needs one captured document and a target mapping')
        baseline = self.parse(document.raw,config)
        if document!=baseline or document.state!=baseline.state:
            fail('snapshot','Captured scenario differs from its native chapter projection')
        changes = dict(replacements)
        if changes.keys()-{unit.key for unit in baseline.units}:
            fail('key','Only reviewed scenario or chapter keys are writable')
        native_config = {'variant':DIALOGUE_VARIANT,'member':config['member']}
        native = NATIVE.parse(document.raw,native_config)
        revised = NATIVE.render(native,{key:target for key,target in changes.items() if not key.startswith('chapter-')},native_config)
        moved = self.parse(revised,config)
        layout = moved.state[0][0]
        cursor = layout.code
        parts,ends,shifts = [],[],[0]
        for key,source,start,end in moved.state[1]:
            target = changes.get(key,source)
            if target==source:
                continue
            if type(target) is not str or not bounded_text(target) or CONTROLS.findall(target)!=CONTROLS.findall(source):
                fail('literal','Chapter title must preserve its native controls and remain one line')
            try:
                encoded = target.encode('cp932',errors='strict')
            except UnicodeError as error:
                raise FormatError('encoding','Chapter title cannot be encoded as CP932') from error
            if len(encoded)>MAX_TEXT:
                fail('limit','Chapter title exceeds its native string bound')
            parts.extend((revised[cursor:start],U32.pack(len(encoded)),encoded))
            ends.append(end-layout.code)
            shifts.append(shifts[-1]+len(encoded)+4-(end-start))
            cursor = end
        if parts:
            if len(revised)+shifts[-1]>MAX_FILE:
                fail('limit','Chapter scenario exceeds its native byte bound')
            header = bytearray(revised[:layout.code])
            for position,target in layout.destinations:
                U32.pack_into(header,position,target+shifts[bisect_right(ends,target)])
            revised = b''.join((header,*parts,revised[cursor:]))
        fresh = self.parse(revised,config)
        expected = tuple(replace(unit,source=changes.get(unit.key,unit.source)) for unit in baseline.units)
        if fresh.units!=expected or fresh.state[0][1]!=baseline.state[0][1]:
            fail('verify','Chapter rebuild changed authored roles or another scenario field')
        return revised


# SPDX-License-Identifier: GPL-3.0-only
"""Prioritize explicit in-line labels, keeping deliberately anonymous roles anonymous."""

_SourceChapter=TokyoBabelMscChapterTitles
_ChapterVariant=VARIANT
from .msc import bounded_text, fail
from dataclasses import replace
from collections.abc import Mapping
from scriptneko.sdk import Document
import re

LABEL_VARIANT = "tokyo-babel-en-display-label-and-chapters-v1"
LABEL_FORMAT = "vn_propeller_plain:msc-visible-labels-and-chapters"
_ROLE = r"(?:\?{2,8}|[A-Za-z][A-Za-z0-9 .’'/]{0,31}\??)"
_LABEL = re.compile(rf"^\s*-({_ROLE})-(?:/-({_ROLE})-)?")


class TokyoBabelDisplayLabels:
    api_version = 1
    format_id = LABEL_FORMAT
    version = "1.0.0"

    @staticmethod
    def validate_config(config):
        if (
            not isinstance(config, Mapping)
            or config.keys() != {"variant", "member"}
            or config["variant"] != LABEL_VARIANT
        ):
            fail(
                "config", "Select the exact Tokyo Babel authored display labels profile"
            )
        _SourceChapter.validate_config(
            dict(variant=_ChapterVariant, member=config["member"])
        )

    def _project(self, raw, config):
        self.validate_config(config)
        cfg = dict(variant=_ChapterVariant, member=config["member"])
        src = _SourceChapter().parse(raw, cfg)
        units = []
        keep = []
        for i, u in enumerate(src.units):
            existing = src.state[0][1][i] if i < len(src.state[0][1]) else ""
            line = existing + u.source
            label = _LABEL.match(line) if not u.key.startswith("chapter-") else None
            if bool(label) != bool(u.speaker):
                fail(
                    "conflict",
                    "The native scenario display label no longer agrees with the voice marker",
                )
            if not label:
                keep.append("")
                units.append(u)
                continue
            text = line[label.end() :]
            if not bounded_text(text) or not label[0].startswith(existing):
                fail("literal", "Invalid display-label boundary")
            visible = tuple(x for x in label.groups() if x)
            name = " / ".join(visible) if any(x.strip("?") for x in visible) else None
            units.append(replace(u, source=text, speaker=name))
            keep.append(label[0][len(existing) :])
        return (
            cfg,
            src,
            Document(self.format_id, raw, tuple(units), (src.state, tuple(keep))),
        )

    def parse(self, raw, config):
        return self._project(raw, config)[2]

    def render(self, document, replacements, config):
        if type(document) is not Document or not isinstance(replacements, Mapping):
            fail(
                "contract",
                "Use a captured Tokyo Babel document and replacement dictionary",
            )
        cfg, native, before = self._project(document.raw, config)
        if before != document or before.state != document.state:
            fail("snapshot", "Tokyo Babel source metadata changed")
        targets = dict(replacements)
        saved = dict(zip((u.key for u in native.units), before.state[1], strict=True))
        if targets.keys() - saved.keys():
            fail("key", "Unknown Tokyo Babel entry")
        source_by_key = {u.key: u.source for u in before.units}
        for k, v in targets.items():
            if type(v) is not str or not bounded_text(v):
                fail("literal", "Invalid replacement")
            if (
                not k.startswith("chapter-")
                and v != source_by_key[k]
                and _LABEL.match(v)
            ):
                fail("conflict", "Do not duplicate a protected native display label")
        data = _SourceChapter().render(
            native, {k: saved[k] + v for k, v in targets.items()}, cfg
        )
        again = self.parse(data, config)
        expected = tuple(
            replace(u, source=targets.get(u.key, u.source)) for u in before.units
        )
        if (
            again.units != expected
            or again.state[1] != before.state[1]
            or again.state[0][0][1] != before.state[0][0][1]
        ):
            fail("verify", "Unexpected modified role, prefix or text")
        return data
