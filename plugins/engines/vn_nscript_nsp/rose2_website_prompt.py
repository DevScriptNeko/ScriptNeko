# SPDX-License-Identifier: GPL-3.0-only
"""One Rose2 website prompt backed by both authored source and native code."""

from collections.abc import Mapping
from contextlib import contextmanager
from hashlib import sha256

from scriptneko.sdk import ArchiveIndex, ArchiveMember, Document, FormatError, GameAssetError, NativePackageContext, Unit

from . import rose2_shared_text as shared
from .package import alias, read, write


FORMAT = 'vn_nscript_nsp:rose2-website-prompt'
PACKAGE = 'vn_nscript_nsp:rose2-paired-website-prompt'
CONFIG = {'variant': 'rose2-paired-website-en-v1'}
COMPILED = 'RGD/script/compiled/title.nsp'
LOOSE = 'RGD/script/title.txt'
COMPILED_SHA = 'dd30612757f059e2c79b3a1fb59bb74bbfd2b669842b8888a50c7085a6741901'
LOOSE_SHA = '4c26b994454eadcfc107ef99bedd4abd35950b9d25284c97b13d55fa1600cc31'
KEY = 'website-prompt-0005041'
SLOT = shared.Slot(KEY, 5038, 5041, 93, 'shared-print')
MEMBER = shared.Member('title', 302, COMPILED_SHA, (SLOT,))
LINE = 361
MAX_PROMPT_BYTES = 1024
MAX_SCRIPT_BYTES = 32 * 1024


def value(text):
    shared.validate(SLOT, text)
    try:
        raw = text.encode('utf-8')
    except UnicodeError as error:
        raise FormatError('literal', 'Expected a well-formed UTF-8 website prompt') from error
    if len(raw) > MAX_PROMPT_BYTES:
        raise FormatError('limit', 'The website prompt exceeds its native byte budget')
    return raw


def loose_parts(raw, baseline, current):
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_SCRIPT_BYTES:
        raise FormatError('limit', 'The paired website script exceeds its byte bound')
    lines = raw.split(b'\r\n')
    if len(lines) <= LINE or lines[LINE] != b'`' + value(current) + b'`':
        raise FormatError('conflict', 'Compiled and loose website prompts do not match')
    head, tail = b'\r\n'.join(lines[:LINE]) + b'\r\n`', b'`\r\n' + b'\r\n'.join(lines[LINE + 1:])
    if sha256(head + value(baseline) + tail).hexdigest() != LOOSE_SHA:
        raise FormatError('integrity', 'The loose title script changed outside the exact website prompt')
    return head, tail


def inspect_pair(compiled, loose):
    if type(compiled) is not bytes or not 1 <= len(compiled) <= MAX_SCRIPT_BYTES:
        raise FormatError('limit', 'The compiled title script exceeds its byte bound')
    _, _, slots = shared.inspect(compiled, MEMBER)
    original, current = slots[KEY]
    loose_parts(loose, original, current)
    return current


class WebsitePromptText:
    api_version = 1
    format_id = FORMAT
    version = '1.0.0'

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise FormatError('config', 'Select the exact Rose2 English website prompt')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1 <= len(raw) <= MAX_SCRIPT_BYTES:
            raise FormatError('limit', 'The compiled title script exceeds its byte bound')
        _, _, slots = shared.inspect(raw, MEMBER)
        _, current = slots[KEY]
        value(current)
        return Document(FORMAT, raw, (Unit(KEY, current, order=0),), ())

    def render(self, document, translations, config):
        if not isinstance(document, Document) or not isinstance(translations, Mapping) or self.parse(document.raw, config) != document:
            raise FormatError('snapshot', 'Expected the inspected website prompt')
        if translations.keys() - {KEY}:
            raise FormatError('literal', 'Only the website prompt may change')
        base, stock_end, slots = shared.inspect(document.raw, MEMBER)
        original, current = slots[KEY]
        target = translations.get(KEY, current)
        value(target)
        changes = {KEY: target} if target != original else {}
        output = shared.assemble(base, stock_end, MEMBER, changes)
        if self.parse(output, config).units[0].source != target:
            raise FormatError('projection', 'Rebuilt website prompt did not match the edit')
        return output


class WebsitePromptPackage:
    api_version = 2
    codec_id = PACKAGE
    version = '1.0.0'
    can_write = True

    def validate_config(self, config):
        if not isinstance(config, Mapping) or dict(config) != CONFIG:
            raise GameAssetError('config', 'Select the exact paired Rose2 title scripts')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale != 'en':
            raise GameAssetError('context', 'The paired website prompt requires English source')

    def snapshot(self, sources, config, context):
        self.validate_context(config, context=context)
        if not isinstance(sources, Mapping) or sources.keys() != {COMPILED, LOOSE} or alias(sources[COMPILED], sources[LOOSE]):
            raise GameAssetError('sources', 'Supply both distinct exact title scripts')
        compiled, loose = (read(sources[name], MAX_SCRIPT_BYTES) for name in (COMPILED, LOOSE))
        try:
            inspect_pair(compiled, loose)
        except FormatError as error:
            raise GameAssetError('integrity', str(error)) from error
        index = ArchiveIndex(PACKAGE, (ArchiveMember(KEY, COMPILED, len(compiled)),), (sha256(compiled).digest(), sha256(loose).digest()))
        return index, compiled, loose

    def inspect(self, sources, config, *, context):
        return self.snapshot(sources, config, context)[0]

    def checked(self, sources, index, config, context):
        current, compiled, loose = self.snapshot(sources, config, context)
        if type(index) is not ArchiveIndex or current != index or current.state != index.state:
            raise GameAssetError('conflict', 'The paired title scripts changed after inspection')
        return compiled, loose

    def read_member(self, sources, index, key, output, config, *, context):
        compiled, _ = self.checked(sources, index, config, context)
        if key != KEY or any(alias(output, source) for source in sources.values()):
            raise GameAssetError('members', 'Expected the one known title member and a distinct output')
        write(output, compiled)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        compiled, loose = self.checked(sources, index, config, context)
        if (not isinstance(replacements, Mapping) or replacements.keys() - {KEY}
                or not isinstance(outputs, Mapping) or outputs.keys() != sources.keys()):
            raise GameAssetError('sources', 'Rebuild requires both title outputs and the one editable prompt')
        all_streams = [*sources.values(), *outputs.values(), *replacements.values()]
        if any(alias(left, right) for i, left in enumerate(all_streams) for right in all_streams[i + 1:]):
            raise GameAssetError('stream', 'Title sources, replacement and outputs must be distinct')
        if KEY in replacements:
            revised = read(replacements[KEY], MAX_SCRIPT_BYTES)
            try:
                codec = WebsitePromptText()
                before, after = (codec.parse(raw, config) for raw in (compiled, revised))
                text = after.units[0].source
                if codec.render(before, {KEY: text}, config) != revised:
                    raise FormatError('integrity', 'Compiled website prompt changed outside the qualified field')
                _, _, slots = shared.inspect(compiled, MEMBER)
                head, tail = loose_parts(loose, *slots[KEY])
                loose = head + value(text) + tail
                if inspect_pair(revised, loose) != text:
                    raise FormatError('projection', 'Compiled and loose output differed')
            except FormatError as error:
                raise GameAssetError('integrity', str(error)) from error
            compiled = revised
        if any(stream.seek(0, 2) for stream in outputs.values()):
            raise GameAssetError('stream', 'Both paired title outputs must be empty')
        write(outputs[COMPILED], compiled)
        write(outputs[LOOSE], loose)
