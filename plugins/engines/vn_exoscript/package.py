# SPDX-License-Identifier: GPL-3.0-only
"""Atomic native pair representing one raw story and its compiled cache."""
from collections.abc import Mapping
from hashlib import sha256
from scriptneko.sdk import ArchiveIndex, ArchiveMember, GameAssetError, NativePackageContext, FormatError
from .story import MAGIC, PREFIX, Story, story_config, pair, split, MAX


def require(ok, message):
    if not ok:
        raise GameAssetError('exoscript', message)


def read(stream, size_limit=MAX):
    stream.seek(0, 2)
    size = stream.tell()
    stream.seek(0)
    require(0 < size <= size_limit, 'Unexpected file size')
    data = b''.join(stream.read(min(size - i, 1048576)) for i in range(0, size, 1048576))
    require(len(data) == size, 'Short read')
    return data


def write(target, data):
    require(target.seek(0, 2) == 0, 'Expected empty output')
    for start in range(0, len(data), 1048576):
        part = data[start:start+1048576]
        require(target.write(part) == len(part), 'Short write')


class ScriptPair:
    api_version = 2
    version = '1.0.0'
    codec_id = 'vn_exoscript:pair'
    can_write = True

    def validate_config(self, config):
        try:
            story_config(config)
        except FormatError as exc:
            raise GameAssetError('exoscript', 'Choose a supported story') from exc

    def validate_context(self, config, *, context):
        self.validate_config(config)
        require(type(context) is NativePackageContext and context.source_locale == 'en', 'Select English')

    def snapshot(self, sources, config, context):
        self.validate_context(config, context=context)
        story = config['script'] + '.exo'
        filename = PREFIX + 'Stories/' + story
        require(isinstance(sources, Mapping) and set(sources) == {filename, filename + 'c'}
                and sources[filename] is not sources[filename + 'c'], 'Supply both EXO and EXOC')
        raw = pair(read(sources[filename]), read(sources[filename + 'c']))
        member = ArchiveMember('story', story, len(raw))
        return raw, ArchiveIndex(self.codec_id, (member,), sha256(raw).digest())

    def inspect(self, sources, config, *, context):
        return self.snapshot(sources, config, context)[1]

    def checked(self, sources, index, config, context):
        raw, current = self.snapshot(sources, config, context)
        require(type(index) is ArchiveIndex and index == current and index.state == current.state, 'Changed source')
        return raw

    def read_member(self, sources, index, key, output, config, *, context):
        require(key == 'story' and all(output is not s for s in sources.values()), 'Invalid read')
        write(output, self.checked(sources, index, config, context))

    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        original = self.checked(sources, index, config, context)
        require(isinstance(replacements, Mapping) and set(replacements) <= {'story'}
                and isinstance(outputs, Mapping) and set(outputs) == set(sources), 'Invalid pair outputs')
        streams = [*sources.values(), *outputs.values(), *replacements.values()]
        require(len(set(map(id, streams))) == len(streams), 'Aliased stream')
        try:
            data = original
            if replacements:
                fmt = Story()
                before = fmt.parse(original, config)
                edited = fmt.parse(read(replacements['story'], 2 * MAX + len(MAGIC) + 4), config)
                changes = {u.key: u.source for u in edited.units}
                data = fmt.render(before, changes, config)
                require(data == edited.raw, 'Changed story controls or cache')
            source, compiled = split(data)
        except FormatError as exc:
            raise GameAssetError('exoscript', 'Invalid text replacement') from exc
        name = PREFIX + 'Stories/' + config['script'] + '.exo'
        write(outputs[name], source)
        write(outputs[name + 'c'], compiled)
