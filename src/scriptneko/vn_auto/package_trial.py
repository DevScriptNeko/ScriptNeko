"""Read a complete native group under the same locale intent as the import."""
from contextlib import ExitStack
from io import BytesIO
from shutil import disk_usage
from tempfile import TemporaryFile, gettempdir

from scriptneko.game_assets.contracts import CodecRef, GamePackage, NativeFile
from scriptneko.game_library.paths import file_identity
from . import scan as core


class PackageTrial:
    def __init__(self, path, spec, assets, context, identities, check, temp_dir):
        self.path, self.spec, self.assets = path, spec, assets
        self.context, self.identities = context, identities
        self.check, self.temp_dir = check, temp_dir

    def inspect(self, streams):
        return self.assets.inspect_package(self.spec.codec_id, streams, self.spec.config, context=self.context)

    def read(self, streams, index, keys, receive):
        self.assets.read_package_members(self.spec.codec_id, streams, index, keys, receive,
                                         self.spec.config, context=self.context)

    def finish(self, streams, index, rules, tests, totals, count, result, advance):
        spec = self.spec
        size = sum(item['size'] for item in self.identities.values())
        core._require(disk_usage(self.temp_dir or gettempdir()).free > size + 256 * core._CHUNK, 'limit')
        original = {key: core._digest(stream, self.check) for key, stream in streams.items()}
        ref = CodecRef(spec.codec_id, self.assets.get_package_codec(spec.codec_id).version, spec.config)
        source = GamePackage(self.path, ref, tuple(NativeFile(k, h) for k, h in original.items()), rules)
        advance(50)
        with ExitStack() as stack:
            outputs = {key: stack.enter_context(TemporaryFile(dir=self.temp_dir)) for key in streams}
            self.assets.rebuild_package(spec.codec_id, streams, index, {}, outputs,
                                        spec.config, context=self.context)
            for key, stream in outputs.items():
                core._require(core._digest(stream, self.check) == original[key])
                stream.seek(0)
                stream.truncate()
            advance(60)
            replacements = {key: BytesIO(test.modified) for key, test in tests.items()}
            self.assets.rebuild_package(spec.codec_id, streams, index, replacements, outputs,
                                        spec.config, context=self.context)
            rebuilt = self.inspect(outputs)
            core._verify_rebuild(streams, index, outputs, rebuilt, self.read, tests, self.check, advance)
            edited = {key: core._digest(stream, self.check) for key, stream in outputs.items()}
        for name, stream in streams.items():
            identity = self.identities[name]
            core._require(dict(file_identity(stream)) == identity, 'source_changed')
            result.witnesses.append(dict(name=name, relative_path=name, identity=identity,
                                         size=identity['size'], sha256=original[name]))
        result.evidence.append(dict(codec=spec.codec_id, bytes=size, members=len(index.members),
                                    editable=count, trials=len(tests), lines=totals[0], images=totals[2],
                                    original_sha256=original, noop_sha256=original, edited_sha256=edited))
        result.lines, result.speaker_lines, result.images = totals
        return source
