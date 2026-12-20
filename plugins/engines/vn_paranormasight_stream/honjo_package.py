"""Native Hazy locale table with read-only scene and name inputs.

SPDX-License-Identifier: GPL-3.0-only
"""
from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from io import BytesIO
from threading import Lock

from scriptneko.sdk import ArchiveIndex, ArchiveMember, FormatError, GameAssetError, NativePackageContext

from plugins.vn_unity_container.archive import _aliases, _size
from plugins.vn_unity_container.mermaid_archives import MermaidTextLeaf
from plugins.vn_unity_container.offset_archive import OffsetArchive
from plugins.vn_unity_container.mermaid_speakers import COMMAND, TEXT_KEY, fields, table
from collections import defaultdict
import re
from .honjo_text import MAX_TEXT, HonjoText, VARIANT as TEXT_VARIANT, parse, project, split
from plugins.vn_unity_container.simple_textasset import decode
from plugins.vn_unity_container.snapshot import same

ROOT = 'PARANORMASIGHT_Data/StreamingAssets/'
SCENE, LOCALE = ROOT + 'a024', ROOT + 'a036'
VARIANT = 'honjo-linked-v1'
LANGUAGES = {'en': 'EN', 'ja': 'JP', 'zh-Hans': 'CN', 'zh-Hant': 'TW'}
OFFSETS = {SCENE: 107, LOCALE: 134}


@dataclass(frozen=True)
class Snapshot:
    scene: ArchiveIndex
    locale: ArchiveIndex
    localized_key: str


class HonjoLeaf(MermaidTextLeaf):
    variant = 'honjo-native-textassets-v1'
    unity_version = '2021.3.8f1'


class HonjoArchive(OffsetArchive):
    codec_id = 'vn_paranormasight_stream:honjo-offset'
    variant = 'honjo-offset-v1'
    padding_alignment = 4

    def __init__(self, cancellation=None):
        super().__init__(HonjoLeaf(cancellation), {'variant': HonjoLeaf.variant}, cancellation)


def bindings(scripts, names):
    """Stop at control-flow boundaries, unrecognized operations and conflicting references."""
    result = defaultdict(set)
    for script in scripts:
        speaker = None
        for line in script.splitlines():
            cmd = COMMAND.fullmatch(line)
            if not cmd:
                speaker = None
                continue
            op, arguments = cmd.groups()
            if op == 'adv.tk':
                values = fields(arguments) or {}
                key = values.get('txtid', '')
                value = names.get(key, '') if key.startswith(('common_talker_', 'common_name_')) else ''
                value = re.sub(r'\[(?:c\d+|f[^\[\]]+)\]', '', value).strip()
                speaker = (value if value and value.isprintable() and len(value) <= 128
                           and not re.search(r'[\[\]?？]', value) and values.get('name') else None)
            elif op == 'ui.oat':
                for key in TEXT_KEY.findall(arguments):
                    result[key].add(speaker if arguments.startswith('WindowMessage:') else None)
            elif op != 'sys.wa' and not op.startswith(('cam.', 'chr.', 'snd.', 'spr.')):
                speaker = None
    return {key: next(iter(labels)) for key, labels in result.items()
            if len(labels) == 1 and None not in labels}


class HonjoDialoguePackage:
    api_version = 2
    codec_id = 'vn_paranormasight_stream:honjo-dialogue'
    version = '1.0.0'
    can_write = True
    batch_read_api_version = 1

    def __init__(self, cancellation=None):
        self.archive = HonjoArchive(cancellation)
        self.format = HonjoText()
        self.cache = None
        self.lock = Lock()

    @staticmethod
    def validate_config(config):
        if (not isinstance(config, Mapping) or set(config) != {'variant', 'language'}
                or config['variant'] != VARIANT or type(config['language']) is not str
                or config['language'] not in LANGUAGES):
            raise GameAssetError('config', 'Select the exact Honjo native localization language')

    def validate_context(self, config, *, context):
        self.validate_config(config)
        if type(context) is not NativePackageContext or context.source_locale != config['language']:
            raise GameAssetError('context', 'Project source language differs from the native Hazy locale')

    def inputs(self, sources, config, context):
        self.validate_context(config, context=context)
        if not isinstance(sources, Mapping) or set(sources) != set(OFFSETS) or _aliases(sources[SCENE], sources[LOCALE]):
            raise GameAssetError('sources', 'Select both independent Hazy scenario and localization sources')
        return dict(sources)

    def configuration(self, name):
        return {'variant': self.archive.variant, 'offset': OFFSETS[name]}

    def objects(self, source, index, config):
        rows = {}
        @contextmanager
        def opened(key):
            output = BytesIO()
            yield output
            raw = output.getvalue()
            native = decode(raw, max_script=MAX_TEXT)
            name_size = int.from_bytes(native.prefix[:4], 'little')
            name = native.prefix[4:4 + name_size].decode('utf8', 'strict')
            if name in rows:
                raise GameAssetError('metadata', 'Native Hazy TextAsset names are ambiguous')
            rows[name] = key, raw, native.text
        self.archive.read_members(source, index, tuple(m.key for m in index.members), opened, config)
        return rows

    @staticmethod
    def read_replacement(replacement, *, minimum, maximum):
        size = _size(replacement)
        if not minimum <= size <= maximum:
            raise GameAssetError('limit', 'Native Hazy text replacement exceeds its byte budget')
        replacement.seek(0)
        raw = replacement.read(size)
        if len(raw) != size:
            raise GameAssetError('stream', 'Native Hazy text replacement was truncated')
        return raw

    def snapshot(self, sources, config, context):
        sources = self.inputs(sources, config, context)
        scene, locale = (self.archive.inspect(sources[name], self.configuration(name)) for name in (SCENE, LOCALE))
        signature = config['language'], scene.state.digest, locale.state.digest
        with self.lock:
            if self.cache is None or self.cache[0] != signature:
                scenarios = self.objects(sources[SCENE], scene, self.configuration(SCENE))
                localizations = self.objects(sources[LOCALE], locale, self.configuration(LOCALE))
                suffix = LANGUAGES[config['language']]
                main_name, names_name = 'Hazy_Script_' + suffix, 'Hazy_Localization_' + suffix
                if main_name not in localizations or names_name not in localizations:
                    raise GameAssetError('metadata', 'Native Hazy localization tables are missing')
                key, raw, _ = localizations[main_name]
                names = table(localizations[main_name][2])
                editable = {u.key for u in parse(project(raw, {})).units}
                roles = bindings((record[2] for record in scenarios.values()), names)
                labels = {key: value for key, value in roles.items() if key in editable}
                story = project(raw, labels)
                story_member = ArchiveMember('dialogue', main_name + '.linked', len(story))
                self.cache = signature, key, (story_member,), {'dialogue': story}
            _, key, members, payloads = self.cache
        return ArchiveIndex(self.codec_id, members, Snapshot(scene, locale, key)), payloads

    def inspect(self, sources, config, *, context):
        return self.snapshot(sources, config, context)[0]

    def current(self, sources, index, config, context):
        fresh, payload = self.snapshot(sources, config, context)
        if (type(index) is not ArchiveIndex or not same(index, fresh)
                or any(index._members_by_key.get(m.key) is not m for m in index.members)):
            raise GameAssetError('conflict', 'Native Hazy scenario or localization changed')
        return fresh, payload

    def read_member(self, sources, index, key, output, config, *, context):
        fresh, payload = self.current(sources, index, config, context)
        fresh.member(key)
        content = payload[key]
        if any(_aliases(output, source) for source in sources.values()) or _size(output):
            raise GameAssetError('stream', 'Native Hazy projection needs an empty independent output')
        if output.write(content) != len(content):
            raise GameAssetError('stream', 'Native Hazy projection output was truncated')
        self.current(sources, index, config, context)

    def read_members(self, sources, index, keys, open_output, config, *, context):
        fresh, _ = self.current(sources, index, config, context)
        if type(keys) is not tuple or any(type(key) is not str for key in keys) or len(set(keys)) != len(keys):
            raise GameAssetError('key', 'Native Hazy package requires a tuple of unique localization members')
        for key in keys:
            fresh.member(key)
        for key in keys:
            with open_output(key) as output:
                self.read_member(sources, index, key, output, config, context=context)

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        fresh, payload = self.current(sources, index, config, context)
        if (not isinstance(replacements, Mapping) or set(replacements) - payload.keys()
                or not isinstance(outputs, Mapping) or set(outputs) != set(sources)):
            raise GameAssetError('sources', 'Native Hazy rebuild requires known text and both outputs')
        if (any(_size(out) or any(_aliases(out, source) for source in sources.values()) for out in outputs.values())
                or _aliases(outputs[SCENE], outputs[LOCALE])):
            raise GameAssetError('stream', 'Native Hazy outputs must be independent empty files')
        changes = {}
        if any(_aliases(replacement, stream) for replacement in replacements.values()
               for stream in (*sources.values(), *outputs.values())):
            raise GameAssetError('stream', 'Native Hazy replacement aliases a native input or output')
        if 'dialogue' in replacements:
            raw = self.read_replacement(replacements['dialogue'], minimum=21, maximum=6 * 1024**2)
            try:
                before = self.format.parse(payload['dialogue'], {'variant': TEXT_VARIANT})
                after = self.format.parse(raw, {'variant': TEXT_VARIANT})
                updates = {b.key: b.source for a, b in zip(before.units, after.units, strict=True) if a.source != b.source}
                if self.format.render(before, updates, {'variant': TEXT_VARIANT}) != raw:
                    raise FormatError('metadata', 'Changed native Hazy metadata')
                changes[fresh.state.localized_key] = BytesIO(split(raw)[0])
            except (FormatError, ValueError) as error:
                raise GameAssetError('metadata', 'Native Hazy replacement changed an immutable field') from error
        self.archive.rebuild(sources[SCENE], fresh.state.scene, {}, outputs[SCENE], self.configuration(SCENE))
        self.archive.rebuild(sources[LOCALE], fresh.state.locale, changes, outputs[LOCALE], self.configuration(LOCALE))
        self.current(sources, index, config, context)
