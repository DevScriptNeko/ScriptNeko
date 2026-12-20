# SPDX-License-Identifier: GPL-3.0-only
"""Exact Root Double PC text extension with rare pointers and guarded inline text."""
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
import re
from struct import pack_into, unpack_from

from plugins.vn_yeti_regista_complete_text import combined_sn_sdk as old, sn_compact, sn_repack_policy, sn_text
from plugins.vn_yeti_regista_complete_text.sdk_candidate import ArchiveSnapshot, read, size, write
from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, Unit


ENGINE = 'vn_yeti_regista_inline_text'
ARCHIVE = f'{ENGINE}:root-double-inline-sn'
TEXT = f'{ENGINE}:root-double-inline-scene'
VERSION = '1.0.0'
SETTINGS = {'variant': 'root-double-1035581-inline-and-rare-v1'}
PROFILE = ('profile_root_double_native:windows-steam-438130-en-full-scenario-static-art-and-inline', '1.3.0')
DOCUMENTS = old.DOCUMENTS
TOTAL = old.DIALOGUE_COUNT + sum(old.extra.FIELD_COUNTS.values()) + 9
NAMED = old.NAMED_COUNT + 1
CENSUS = old.extra.FIELD_COUNTS | {'command': old.DIALOGUE_COUNT, 'rare': 9}
DELIMITERS = {'{': '}', '<': '>', '[': ']'}
CONTROLS = re.compile(r'%%|%[A-Za-z]|%[-0-9]+[A-Za-z]?|[%{}<>\[\]]')
RARE = {
    9189: 'b86cede0ecc96121e3e196c975cf9335d6e871ed7a679616df357cb0e03d7195',
    24098: '0dad3fed65486eb35faa8ed78006744c34c6dd64ddd5f27e75526631de4558d8',
    10155: '310d039decc78ea64ff202c004da0330e91061f2722e63fd9dea25020cea9d84',
    10217: '74c1ad1e8b3f0df250ad6b910a027e92f35b86498b6ebc025b6dfa9d298421d9',
    10313: 'f46c509178581ea83bfd4567729aed2f7d756ebcf2a1c0af3b927265951388fe',
    3739: 'f555ca8b8402132a15b493f2fc5705c982dedb98ba984af3493deb2abf6874d7',
    8978: '1b863393fc38f05a5f646cf19291d9170c3ef820231be09db8f9c6da50c2a5fb',
    12596: '9c5978e11d79d31284dc7799aee81ee0a1ac190bcea14bcdb49812b9522377fb',
    6567: 'b71b312a230d474e03bb42e67674b2c27bd7f607b2c44eae7ff3d8dd43fbe0c5',
}


def config(value, error):
    if not isinstance(value, Mapping) or value != SETTINGS:
        raise error('config', 'Select exact Root Double Windows Steam build 1035581')


@dataclass(frozen=True)
class TextField:
    key: str
    reference: int
    text: str
    speaker: str | None
    encoding: str = 'ascii'
    editable_inline: bool = False


def rare_fields(scene, dialogue):
    if not dialogue:
        return
    start, = unpack_from('<I', scene)
    boundary = min(item.start for item in dialogue)
    roles = {match.end(): match for match in sn_text.RAW_ROLE.finditer(scene, start, boundary)}
    for match in sn_text.RAW_MESSAGE.finditer(scene, start, boundary):
        command = match.start()
        if command not in RARE:
            continue
        context = scene[command:match.start(2)] + scene[match.end():match.end() + 18]
        if sn_text.digest(context) != RARE[command]:
            continue
        pointer = int.from_bytes(match[2], 'little')
        stop = sn_text.string_boundary(scene, pointer, match.end())
        text = scene[pointer:stop].decode('ascii')
        sn_text.require(text.isprintable() and not sn_text.protected(text), 'Changed rare Root Double text control envelope')
        role = roles.get(command)
        voice = roles.get(command - 6) if scene.startswith(sn_text.NAME_VOICE, command - 6) else None
        sn_text.require(not (role and voice), 'Ambiguous rare Root Double source speaker')
        marker = role or voice
        speaker = None
        if marker:
            target = int.from_bytes(marker[1], 'little')
            end = sn_text.string_boundary(scene, target, marker.end())
            speaker = scene[target:end].decode('ascii')
            sn_text.require(speaker.isprintable() and bool(speaker.strip()) and len(speaker) <= 120,
                            'Invalid rare Root Double source speaker')
        yield TextField(f'rare-{command:08x}', match.start(2), text, speaker)


def fields(scene):
    dialogue, _ = sn_text.analysis(scene)
    yield from (TextField(old.key(item), item.reference, item.text, item.speaker, editable_inline=True) for item in dialogue)
    yield from (TextField(item.key, item.reference, item.text, None, item.encoding) for item in old.extra.fields(scene))
    yield from rare_fields(scene, dialogue)


def word_group(token):
    return len(token) >= 3 and DELIMITERS.get(token[0]) == token[-1] and any(char.isalpha() for char in token)


def permitted_inline(source, target):
    old_tokens, new_tokens = sn_text.protected(source), sn_text.protected(target)
    if len(old_tokens) != len(new_tokens) or CONTROLS.findall(source) != CONTROLS.findall(target):
        return False
    return all(first == new or (word_group(first) and len(new) >= 3 and new[0] == first[0] and new[-1] == first[-1])
               for first, new in zip(old_tokens, new_tokens, strict=True))


def patch(scene, translations):
    stock = tuple(fields(scene))
    sn_text.require(translations.keys() <= {item.key for item in stock}, 'Unknown Root Double text key')
    changed = {}
    for item in stock:
        target = translations.get(item.key, item.text)
        if target == item.text:
            continue
        sn_text.require(type(target) is str and target.isprintable() and bool(target.strip()) and len(target) <= 2000,
                        'Enter nonempty printable text inside native bounds')
        sn_text.require(old.extra.punctuation(target) == old.extra.punctuation(item.text), 'Keep stock glyph coverage')
        if item.editable_inline:
            allowed = permitted_inline(item.text, target)
        else:
            allowed = sn_text.protected(item.text) == sn_text.protected(target) and CONTROLS.findall(item.text) == CONTROLS.findall(target)
        sn_text.require(allowed, 'Keep native delimiters, opaque groups and control tokens')
        changed[item.reference] = target.encode(item.encoding) + b'\0'
    if not changed:
        return scene
    result = bytearray(scene)
    for reference, target in sorted(changed.items()):
        pack_into('<I', result, reference, len(result))
        result.extend(target)
    result.extend(bytes((len(scene) - len(result)) % sn_compact.WINDOW))
    native = bytes(result)
    expected = [(item.key, translations.get(item.key, item.text), item.speaker) for item in stock]
    realized = [(item.key, item.text, item.speaker) for item in fields(native)]
    sn_text.require(realized == expected, 'Localized Root Double stock parsed to an unexpected unit or speaker')
    return native


class RootDoubleInlineScene:
    api_version = 1
    format_id = TEXT
    version = VERSION

    def validate_config(self, value):
        config(value, FormatError)

    def parse(self, raw, value):
        self.validate_config(value)
        try:
            units = tuple(Unit(item.key, item.text, speaker=item.speaker, order=index)
                          for index, item in enumerate(fields(raw)))
        except ValueError as error:
            raise FormatError('scene', 'Invalid exact Root Double text scene') from error
        return Document(TEXT, raw, units, sn_text.digest(raw))

    def render(self, document, translations, value):
        self.validate_config(value)
        if type(document) is not Document or not isinstance(translations, Mapping):
            raise FormatError('snapshot', 'Expected the original scene and a translation map')
        fresh = self.parse(document.raw, value)
        if document != fresh or document.state != fresh.state:
            raise FormatError('snapshot', 'Root Double source scene changed after opening')
        try:
            return patch(document.raw, translations)
        except ValueError as error:
            raise FormatError('text', str(error)) from error


class RootDoubleInlineArchive(old.RootDoubleCombinedArchive):
    codec_id = ARCHIVE
    version = VERSION

    def validate_config(self, value):
        config(value, GameAssetError)

    def inspect(self, source, value):
        self.validate_config(value)
        raw = self.read_stock(source)
        totals = Counter()
        named = 0
        members = []
        try:
            group = sn_text.scenes(sn_text.lzss.unpack(raw))
            for index, scene in enumerate(group[:-1]):
                self.cancellation.check()
                units = tuple(fields(scene))
                if units:
                    totals.update(item.key.split('-', 1)[0] for item in units)
                    named += sum(bool(item.speaker) for item in units)
                    members.append(ArchiveMember(f'{index:03d}', f'scenario/{index:03d}.rds', len(scene)))
        except ValueError as error:
            raise GameAssetError('scene', 'Invalid exact Root Double text archive') from error
        if len(members) != DOCUMENTS or totals != CENSUS or named != NAMED:
            raise GameAssetError('stock', 'Unexpected Root Double Windows scenario layout')
        return ArchiveIndex(ARCHIVE, tuple(members), ArchiveSnapshot(group, sn_text.digest(raw)))

    def snapshot(self, source, index, value):
        self.validate_config(value)
        if type(index) is not ArchiveIndex or index.codec_id != ARCHIVE or type(index.state) is not ArchiveSnapshot:
            raise GameAssetError('snapshot', 'Expected the indexed Root Double scenario archive')
        raw = self.read_stock(source)
        if sn_text.digest(raw) != index.state.packed_digest:
            raise GameAssetError('snapshot', 'Root Double stock changed after indexing')
        return raw, index.state.group

    def rebuild(self, source, index, replacements, output, value):
        raw, original = self.snapshot(source, index, value)
        if not isinstance(replacements, Mapping) or replacements.keys() - {member.key for member in index.members}:
            raise GameAssetError('member', 'Unknown Root Double replacement member')
        revised = list(original)
        try:
            for member, stream in replacements.items():
                self.cancellation.check()
                extent = size(stream)
                sn_text.require(0 < extent <= sn_text.MAX_MEMBER, 'Unexpected Root Double localized scene extent')
                target = read(stream, 0, extent)
                number = int(member)
                before = {item.key: item.speaker for item in fields(original[number])}
                after = tuple(fields(target))
                sn_text.require(before == {item.key: item.speaker for item in after}, 'Root Double units or speaker links changed')
                sn_text.require(patch(original[number], {item.key: item.text for item in after}) == target,
                                'Root Double replacement changed bytes outside its text pointers')
                revised[number] = target
            result = sn_repack_policy.build(raw, original, revised)[0] if revised != list(original) else raw
        except ValueError as error:
            raise GameAssetError('scene', 'Invalid exact Root Double rebuilt scene') from error
        write(output, result)
