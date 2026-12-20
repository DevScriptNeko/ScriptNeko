"""Offline author harness; importing it creates no server or application state.

Exercise only synthetic cases. This blocks Python socket connections during the
exercise, not arbitrary trusted code, subprocesses or an OS-level sandbox.
"""
from contextlib import ExitStack
import io
from unittest.mock import patch
from . import TranslationResponse
from .contracts import _invoke
from scriptneko.formats import FormatRegistry

_FIXTURE_LIMIT = 64 * 1024**2


class _PackageOutput(io.BytesIO):
    """Admit the aggregate fixture output before BytesIO allocates it."""
    def __init__(self, budget):
        super().__init__()
        self.budget, self.extent = budget, 0

    def _admit(self, size):
        if self.budget[0] - self.extent + size > _FIXTURE_LIMIT:
            raise AssertionError('Use native package fixtures up to 64 MiB')
        self.budget[0] += size - self.extent
        self.extent = size

    def write(self, raw):
        self._admit(max(self.extent, self.tell() + len(raw)))
        return super().write(raw)

    def truncate(self, size=None):
        size = self.tell() if size is None else size
        self._admit(size)
        return super().truncate(size)


def exercise(context, *, request=None, settings=None, formats=(), archives=(), packages=(), images=()):
    """Validate a provider response and format round trips with caller fixtures.

formats contains (format_id, raw_bytes, config, translations) tuples.
archives contains (codec_id, raw_bytes, config, member_replacements) tuples.
packages contains (codec_id, physical_bytes_mapping, config, NativePackageContext,
                   member_replacements) tuples. Context is always explicit.
images contains (codec_id, raw_bytes, config, frame_replacements) tuples.
Native fixtures must fit within 64 MiB; use streaming integration tests for games.
No provider is called unless request is supplied explicitly.
"""
    results = []
    with ExitStack() as stack:
        for target in ('socket.create_connection', 'socket.socket.connect', 'socket.socket.connect_ex'):
            stack.enter_context(patch(target, side_effect=AssertionError('Network disabled in SDK harness')))
        if request is not None:
            response = _invoke(context.provider, request, dict(settings or {}))
            if (not isinstance(response, TranslationResponse) or not isinstance(response.text, str)
                    or not response.text.strip() or type(response.tokens) is not int or response.tokens < 0):
                raise AssertionError('Invalid provider response')
            results.append(response)
        registry = FormatRegistry()
        for adapter in context.formats.values():
            registry.register(adapter)
        for identity, raw, config, translations in formats:
            document = registry.parse(identity, raw, config)
            if registry.render(document, {}, config) != raw:
                raise AssertionError('Empty projection changed original bytes')
            output = registry.render(document, translations, config)
            parsed = registry.parse(identity, output, config)
            parsed_keys = {unit.key for unit in parsed.units}
            missing = {unit.key for unit in document.units if unit.key not in parsed_keys}
            if any(translations.get(key) != '' for key in missing):
                raise AssertionError('Format removed a unit without an explicit empty translation')
            retained = [unit for unit in document.units if unit.key not in missing]
            if [(unit.key, unit.speaker, unit.gender) for unit in parsed.units] != [
                    (unit.key, unit.speaker, unit.gender) for unit in retained]:
                raise AssertionError('Format changed unit identities or context')
            for before, after in zip(retained, parsed.units):
                # Blank native messages may disappear only from extraction;
                # record bytes and controls are the codec's lossless contract.
                # An extractor can then compact order; relative order above
                # remains mandatory. Without removals numerical order is fixed.
                if not missing and before.order != after.order:
                    raise AssertionError('Format changed unit order')
                if before.key not in translations:
                    if (before.source, before.target) != (after.source, after.target):
                        raise AssertionError('Format changed an unselected unit')
                    continue
                # A native single-text format reparses its translated text as
                # source. A source/target document instead retains source and
                # populates target. Both are public Format API 1 projections.
                projected = after.target if after.target is not None else after.source
                if projected != translations[before.key]:
                    raise AssertionError('Format did not preserve translated values')
                if (before.target is not None and after.target is None
                        or after.target is not None and after.source != before.source):
                    raise AssertionError('Format changed the source/target representation')
            results.append(output)
        from scriptneko.game_assets import GameAssetRegistry
        assets = GameAssetRegistry()
        for codec in context.archive_codecs.values():
            assets.register_archive_codec(codec)
        for codec in context.image_codecs.values():
            assets.register_image_codec(codec)
        for codec in context.package_codecs.values():
            assets.register_package_codec(codec)
        for identity, raw, config, replacements in archives:
            if type(raw) is not bytes or len(raw) > 64 * 1024**2:
                raise AssertionError('Use native archive fixtures up to 64 MiB')
            source = io.BytesIO(raw)
            index = assets.inspect(identity, source, config)
            unchanged = io.BytesIO()
            assets.rebuild(identity, source, index, {}, unchanged, config)
            if unchanged.getvalue() != raw:
                raise AssertionError('No-op archive rebuild changed original bytes')
            output = io.BytesIO()
            streams = {key: io.BytesIO(value) for key, value in replacements.items()}
            assets.rebuild(identity, source, index, streams, output, config)
            output.seek(0)
            rebuilt = assets.inspect(identity, output, config)
            if [(m.key, m.name) for m in index.members] != [(m.key, m.name) for m in rebuilt.members]:
                raise AssertionError('Archive rebuild changed member identities')
            for member in index.members:
                expected, actual = io.BytesIO(), io.BytesIO()
                assets.read_member(identity, source, index, member.key, expected, config)
                assets.read_member(identity, output, rebuilt, member.key, actual, config)
                if actual.getvalue() != replacements.get(member.key, expected.getvalue()):
                    raise AssertionError('Archive rebuild changed an unexpected member')
            results.append(output.getvalue())
        for identity, raw, config, native_context, replacements in packages:
            if (type(raw) is not dict or any(type(value) is not bytes for value in raw.values())
                    or sum(len(value) for value in raw.values()) > _FIXTURE_LIMIT
                    or type(replacements) is not dict
                    or any(type(value) is not bytes for value in replacements.values())
                    or sum(len(value) for value in replacements.values()) > _FIXTURE_LIMIT):
                raise AssertionError('Use native package byte fixtures up to 64 MiB')
            assets.validate_package_context(identity, config, context=native_context)
            sources = {name: io.BytesIO(value) for name, value in raw.items()}
            index = assets.inspect_package(identity, sources, config, context=native_context)
            if sum(member.size for member in index.members) > _FIXTURE_LIMIT:
                raise AssertionError('Expanded native package fixture exceeds 64 MiB')
            def outputs():
                budget = [0]
                return {name: _PackageOutput(budget) for name in raw}
            unchanged = outputs()
            assets.rebuild_package(identity, sources, index, {}, unchanged, config, context=native_context)
            if {name: stream.getvalue() for name, stream in unchanged.items()} != raw:
                raise AssertionError('No-op package rebuild changed original bytes')
            output = outputs()
            streams = {key: io.BytesIO(value) for key, value in replacements.items()}
            assets.rebuild_package(identity, sources, index, streams, output, config, context=native_context)
            rebuilt = assets.inspect_package(identity, output, config, context=native_context)
            if [(m.key, m.name) for m in index.members] != [(m.key, m.name) for m in rebuilt.members]:
                raise AssertionError('Package rebuild changed member identities')
            if sum(member.size for member in rebuilt.members) > _FIXTURE_LIMIT:
                raise AssertionError('Expanded rebuilt package fixture exceeds 64 MiB')
            for member in index.members:
                expected, actual = io.BytesIO(), io.BytesIO()
                assets.read_package_member(identity, sources, index, member.key, expected, config, context=native_context)
                assets.read_package_member(identity, output, rebuilt, member.key, actual, config, context=native_context)
                if actual.getvalue() != replacements.get(member.key, expected.getvalue()):
                    raise AssertionError('Package rebuild changed an unexpected member')
            results.append({name: stream.getvalue() for name, stream in output.items()})
        for identity, raw, config, replacements in images:
            document = assets.decode(identity, raw, config)
            if assets.encode(document, {}, config) != raw:
                raise AssertionError('No-op native image encoding changed original bytes')
            output = assets.encode(document, replacements, config)
            rebuilt = assets.decode(identity, output, config)
            if [(f.frame_id, f.width, f.height) for f in document.frames] != [(f.frame_id, f.width, f.height) for f in rebuilt.frames]:
                raise AssertionError('Native image encoding changed frame identities')
            def pixels(png):
                from PIL import Image
                with Image.open(io.BytesIO(png)) as image:
                    image.load()
                    return image.convert('RGBA').tobytes()
            for before, after in zip(document.frames, rebuilt.frames):
                if pixels(after.png) != pixels(replacements.get(before.frame_id, before.png)):
                    raise AssertionError('Native image encoding changed unexpected frame pixels')
            results.append(output)
    return results
