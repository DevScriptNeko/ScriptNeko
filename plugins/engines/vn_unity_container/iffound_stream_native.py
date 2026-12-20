"""Private streamed texture preservation experiment; GPL-3.0-only.
Rebuild adapted from this project's mixed_package.py; no game assets included.
"""
from io import BytesIO
from contextlib import ExitStack
import tempfile
from hashlib import sha256
import struct
from pathlib import PurePosixPath
from .texture import describe
from .texture_package import SerializedTexturePackageCodec
from .mixed_package import MAX_SOURCE, MAX_GROUP, fail, MixedSerializedTexturePackageCodec
from .archive import _size, _aliases, _write
from .freeze import mapping as capture_mapping, configuration as capture_configuration
from scriptneko.sdk import GameAssetError

OPAQUE_OBJECTS = {49: (148, '27c91350cd8fdfa359cd660cdf9bd2fce907979b95df108d0de2d05cad6d62f5', (15016, 524288)), 55: (140, 'f7ce87ab9e39ae247c771b8078990b1426c359417b48d802601bc0107789788b', (555688, 524288)), 59: (136, 'ce859f0f7be8517763256b9b67d6b51754ef1b343c54a826860b4dcbfc5723a7', (1092264, 524288)), 60: (136, '8357fbb194467c8079193f9f654bea3fb2b4bd75291827ce560419abfdc83ac8', (1616552, 4096)), 61: (136, '8e6e4680730991f3ac7d226c537f081787537348dd3488c952ebefa650900f93', (1620648, 4096)), 63: (140, '138ed334e0f4f72375f3e4978a5247dddd06efd48c2be7616d07d5a08c803fae', (1628840, 4096)), 64: (132, '0a0976a6576b7b03323e20890fdd54c2bec4e854cebb672c2aea26ab4ce4122f', (1632936, 699088)), 66: (140, 'fe8cb4f93e05b2b6cd155a30020ac89e1de2520fc788083d52836109005a70d9', (2336120, 4096)), 67: (140, 'd6ee500f6f757291174f27bc2b0edeed3a05e2f31a5f44f5b398eafc93efa76b', (2340216, 524288)), 68: (140, '6743ba0c61f1b2c55edb77fea0c0d508ccab30a97bb5813533be5aa4f8f96517', (2864504, 4096)), 70: (144, '30a148ab14a7881cbf91fc0cc5dbb8fc826e03492b503ccaeb56e56d9b0148b7', (2868600, 4096)), 71: (148, '7b7d7acb88ccc0b616810a44da39d5f9fe8a6be4abd4ede40dfe8fbd9067cb2a', (2872696, 524288)), 72: (140, 'fe17f1cf15cda50f052e8ff7c6b86cbde7b2e533b29fd6f565023fe3249b27d7', (3396984, 5488)), 74: (108, '7de19e0284befe0922584c0f6aeaf2a3499f918f68e0be7439259b30e1a00527', None), 77: (148, '22a95e97278fe7fff2e3210359a3fd30e7f9f3e20a2b26fa18384266f36ada3e', (3414760, 524288)), 78: (108, '7de19e0284befe0922584c0f6aeaf2a3499f918f68e0be7439259b30e1a00527', None), 80: (136, '32e98914fbbf5d29560ffd8c27acbb76c989ac29aa9ee995d1d7da027ea2f095', (3943144, 32768)), 81: (140, '86dae9d86382a96dcf3c7ba77c36bcbf24e79abac7a30a11eb5aebdf3540601f', (3975912, 4096)), 83: (108, '7de19e0284befe0922584c0f6aeaf2a3499f918f68e0be7439259b30e1a00527', None), 89: (132, '164defab78544ee59c9a8299a5310ce49ab939cc37c0b5844e8f6002c5d371b7', (4153272, 4096)), 91: (148, '50a86d94c320aedd1758f2fd35048f73a94bbc39fcc162c268878b920467417b', (4169656, 524288)), 92: (140, '2a44920f49e4fde21bba8fa1d5770f9e6e2e3f1b97886b2f5bc1ff8a6a76283f', (4693944, 4096)), 93: (140, '398fd4a2a2d936998727df8f3252b93935c1e8c8f10454b3d875530e6c9f1666', (4698040, 5488)), 95: (140, '45351ede11fd5ba40716c5b2b27e45bb3721ac1ea012c467c4cf93f175431384', (4707624, 4096)), 97: (144, '1ee31f552c215289a5bcec7403b452af04f510ea0e447030e49d9f40513acc34', (4715816, 4096)), 98: (136, 'b54a5caee3c01442b59ae7814c745ef80e9118aef6fd96b16f90e9e0a8ba7a8e', (4719912, 4096)), 100: (136, '8cb33fae1d5642638be84bd77b088ba43354db9682342ca80927dc57de8e0df2', (4728104, 32768)), 103: (108, '7de19e0284befe0922584c0f6aeaf2a3499f918f68e0be7439259b30e1a00527', None), 104: (140, '03b5592891212389f545c5764fea3a05b2e5ffcda56861a8cdac7839b8582804', (4764968, 524288)), 109: (136, '640017ec2a5ca62d5fe3e6a13fdf8cba8219f2206a1e52faab7536281c1caa57', (5454328, 32768)), 115: (128, '83722f8bd87a15f11f4caac0731f7ddf1b47cee5711e7006ad551a30a4a09204', (5507576, 32768)), 116: (136, '8b2af18cde19ffac80a6ac06047a577d3ee2b3a1d0e02a6fc2197fde275b6709', (5540344, 4096)), 119: (136, '5c3b484bdc3bb8d72e4867cac24da2c91a91820193fb6475e86fbd9cb00519fb', (5552632, 4096)), 120: (132, 'e3df3d1a0d2edec02e0ecaddbc32a69eda4694ecfbec80fb71e2e54beb41b72f', (5556728, 2048)), 121: (108, '7de19e0284befe0922584c0f6aeaf2a3499f918f68e0be7439259b30e1a00527', None), 125: (108, '7de19e0284befe0922584c0f6aeaf2a3499f918f68e0be7439259b30e1a00527', None), 126: (148, '9de38827a0474b75952767c72fca9586c94b204bc4976b8f438e0027803ff6da', (5703280, 524288)), 127: (132, '40dae4b98f2cac6e6bf381a83b53b07bcab73002e61c81202867b60b349538c6', (6227568, 2048)), 130: (144, '5f0a10bf218d1f3a2eee2533f8b74249c3541dc51d4f409d922cbc8107e8f7db', (6237808, 5488)), 131: (148, 'f8df5f970c23aed65d8b6c7b492a64894345ff37c7b93e9cb31e7201e1a94e1a', (6243296, 524288)), 132: (148, 'e84e2f3ae8662c15a07501b053b4214268784f53b79b27fbe2a97b14f17f38ce', (6767584, 524288)), 133: (108, '7de19e0284befe0922584c0f6aeaf2a3499f918f68e0be7439259b30e1a00527', None), 134: (132, '2a352117de20445ac697464d85457616ac4db53e742ec4daabc43e33406d16a0', (7291872, 4096)), 136: (132, '89f0b3e6b5f3c508ff4c5ba507a67c6e38e5d8812ac13a483933f3282d5d4b0d', (7300064, 1048576)), 142: (132, '902fc3ba8b29a7f12a44a0d5cb199aa849ebfe53ebedbe0731ba4411986673de', (8640232, 2048)), 143: (136, '83ffc15a30e7d9d8f623379ef719b12dfb90c623a1ad35c5e65789b946c30148', (8642280, 524288)), 144: (140, '202f8c704d91e440e7d1d218625fb7dbf482162a5f3990a251362b2da5966121', (9166568, 524288)), 147: (136, '6f8cc23c931f262b43542a41ee922c496d44d8b9ef3a7935d7147c7dcd996f72', (9699048, 4096)), 148: (108, '7de19e0284befe0922584c0f6aeaf2a3499f918f68e0be7439259b30e1a00527', None), 150: (128, '3b8020b7923ceb2b68d3aa4cff15f87798de71a1b7417bd59e0831475208a222', (9707240, 4096)), 154: (140, '6e3e8998eaf1b25d8f88783fb97fb369f397d4cf5aeed04eac8099952b782e18', (10501864, 4096)), 158: (108, '7de19e0284befe0922584c0f6aeaf2a3499f918f68e0be7439259b30e1a00527', None), 160: (136, '1d03187b2fa7ef9fcb2965dd095cffcc9f8dbd44dd2c71c4b81ac13bd59c676a', (10518248, 4096)), 163: (136, '1e781024ad5f2dea4b612091968207449157166789a50e56a51b54b9eb7568d9', (10538728, 4096)), 166: (140, '573b3d85d333029b6ea4cc77c19b917898c094795e554047c3a1c0613f594374', (10551016, 4096)), 167: (148, 'af42fb3543dd27b56715f7edbb907cf8f5a6f991f58cd5275c3a5deb32c12e0f', (10555112, 524288)), 168: (108, '7de19e0284befe0922584c0f6aeaf2a3499f918f68e0be7439259b30e1a00527', None), 172: (140, 'bc03ffd742b6ad4c863a7c53c477c576d7b82b90f0271f9651c135580e51f97b', (11339496, 4096)), 175: (132, 'c0318b492ec1ec0112a31a9299fa597df75109d3f066f092e1c5ea4d847e733c', (11347688, 5488)), 176: (140, 'aaaa1a13ee9c0917451eca524f824067b02928f0e131b9563ec87978efaafa7a', (11353176, 4096)), 178: (136, 'f2eac536e52208ca81ca686f77f587af973ad8af037a5b68dd501730ac8d9f2e', (11361368, 262144)), 180: (148, '5aeecddd03b4bb0622ddd059cbaf87ce368dc9b47f5f1fbf996eff58f7f968f7', (11627608, 524288)), 181: (136, '5f67c5c884ff9ea91e1669d60e11b0dcb5f280ea6904e8f0ec8f6c437a2dc5a2', (12151896, 4096)), 183: (140, '4236ee9359c80ea0b15a537d62e8b4e9d00163aeba33ab5c6563eb4943e1fea2', (12160088, 4096)), 188: (136, '965f846a5ffd061d85f76d69771db64e15db54d570bd0ba1467f7aba151a2fb3', (12180568, 262144)), 190: (128, 'e69acb84e79df2f4b07e0b17c750894274717563455118c828387de40e479cdc', (12446808, 262144)), 191: (132, 'c52195f738e15248fbe78824abc05b83c768593a38df52be11a153094bce444e', (12708952, 2048)), 194: (108, '7de19e0284befe0922584c0f6aeaf2a3499f918f68e0be7439259b30e1a00527', None), 195: (148, 'a4c253784e23302fd8555fe1f6a67e90a05f04936ee934e17deed1d918762a5c', (12727384, 524288)), 196: (140, '2a903b22b344de01d05769461ab7005e6d3c6773642e035c836068614ff0eefb', (13251672, 131072)), 197: (136, '01ae382685c800a01c358a9b39cd58ce5943a2a8ebbee46d578153bc49ad2db9', (13382744, 4096)), 199: (136, '72154f247e8017873d30e6d0463e8083cfa34e85e8d07a36601f3314fe0ae9aa', (14537044, 4096)), 200: (148, 'aaca266acd7bc2b626177cc7084c695d1bfc032bf2505cc5ecb5e227d3132211', (14541140, 524288)), 201: (136, '4638b08d814247d190664485fe97e6e0697f5dc682e84ee7e3b20331c018158e', (15065428, 4096)), 204: (136, '5fbe32ca578e9a7ee446c21ed3dbae71ae18fe3efb559226050bbc93193c5c01', (15077716, 4096)), 205: (108, '7de19e0284befe0922584c0f6aeaf2a3499f918f68e0be7439259b30e1a00527', None), 206: (108, '7de19e0284befe0922584c0f6aeaf2a3499f918f68e0be7439259b30e1a00527', None), 207: (144, '634519886cfb83ecc75ed3c2f04fdd12aafe22e7209ee7b60f0da4f7621d1d20', (15081812, 4096))}

class IfFoundStreamNative(SerializedTexturePackageCodec):
    codec_id='vn_unity_container:iffound-stream-native'
    witness=MixedSerializedTexturePackageCodec.witness
    def inspect(self,sources,config,*,context):
        try: config=capture_configuration(config)
        except ValueError as error: raise GameAssetError('config','Unstable configuration') from error
        if config.get('unity_version')!='2019.3.13f1': fail('config','Requires qualified Unity 2019 version')
        try:
            streams = capture_mapping(sources, 17)
        except ValueError as error:
            raise GameAssetError('mapping', 'Unstable source mapping') from error
        index = super().inspect(streams,config,context=context)
        ranges = {}
        asset = config['asset_file']
        aliases = config.get('resource_aliases', {})
        resources = {PurePosixPath(name).name: name for name in config['resource_files']}
        source = streams[asset]
        if asset != 'iffound_Data/resources.assets' or tuple(config['resource_files']) != ('iffound_Data/resources.assets.resS',):
            fail('config', 'Requires the exact If Found asset pair')
        seen_opaque = set()
        for member in index.state.asset_index.members:
            if member.state.class_id != 28:
                continue
            start = index.state.asset_index.state.data_offset + member.state.relative_offset
            raw = self.serialized.read(source, start, min(member.size, 65536 + 8192))
            try:
                layout = describe(raw, config['unity_version'], member.size)
            except GameAssetError as error:
                expected = OPAQUE_OBJECTS.get(member.state.path_id)
                if expected is None or member.size != expected[0] or member.size > 148:
                    raise GameAssetError('variant', 'Unclassified texture differs from the pinned opaque census') from error
                complete = self.serialized.read(source, start, member.size)
                if sha256(complete).hexdigest() != expected[1]:
                    raise GameAssetError('variant', 'Opaque texture metadata changed') from error
                seen_opaque.add(member.state.path_id)
                if expected[2] is not None:
                    resource = config['resource_files'][0]
                    offset, count = expected[2]
                    if offset < 0 or count <= 0 or offset + count > _size(streams[resource]):
                        fail('bounds', 'Pinned opaque stream exceeds its resource')
                    ranges.setdefault(resource, []).append((offset, offset + count))
                continue
            if not layout.stream_path:
                continue
            path = PurePosixPath(layout.stream_path)
            if layout.stream_path in aliases:
                resource = aliases[layout.stream_path]
            elif (not path.is_absolute() and '..' not in path.parts and ':' not in layout.stream_path
                  and '\\' not in layout.stream_path and path.name in resources):
                resource = resources[path.name]
            else:
                fail('sources', 'A texture references an unresolved resource stream')
            stop = layout.stream_offset + layout.byte_count
            if stop > _size(streams[resource]):
                fail('bounds', 'A texture stream exceeds its resource')
            ranges.setdefault(resource, []).append((layout.stream_offset, stop))
        if seen_opaque != set(OPAQUE_OBJECTS):
            fail('variant', 'Pinned opaque texture set changed')
        for intervals in ranges.values():
            end = 0
            for start, stop in sorted(intervals):
                if start < end:
                    fail('overlap', 'Streamed texture ranges overlap')
                end = max(end, stop)
        if (set(sources) != set(streams) or any(sources[name] is not stream for name, stream in streams.items())
                or any(self.witness(streams[name]) != (size, digest) for name, size, digest in index.state.files)):
            fail('conflict', 'Native sources changed during complete range validation')
        return index
    def rebuild(self, sources, index, replacements, outputs, config, *, context):
        from io import BytesIO
        try:
            config = capture_configuration(config)
            sources, outputs = capture_mapping(sources, 17), capture_mapping(outputs, 17)
            replacements = capture_mapping(replacements)
        except ValueError as error:
            raise GameAssetError('mapping', 'Mixed native stream rebuild inputs cannot be captured') from error
        fresh = self.checked(sources, index, config, context)
        if set(outputs) != set(sources) or len(replacements) > len(fresh.members):
            fail('sources', 'Mixed rebuild requires the exact complete output group')
        output_values = list(outputs.values())
        if (any(_aliases(source, output) for source in sources.values() for output in output_values)
                or any(_aliases(a, b) for i, a in enumerate(output_values) for b in output_values[i + 1:])):
            fail('stream', 'Mixed native outputs must differ from every input and each other')
        for output in output_values:
            try:
                output.seek(0, 2)
                if output.tell() != 0:
                    fail('stream', 'Mixed native output streams must be empty')
            except AttributeError:
                pass
        asset = config['asset_file']
        object_changes, resource_parts = {}, {name: [] for name in config['resource_files']}
        resource_sizes = {name: _size(sources[name]) for name in config['resource_files']}
        captured_amount = 0
        for key, incoming in replacements.items():
            member = fresh.member(key)
            if any(_aliases(incoming, stream) for stream in [*sources.values(), *output_values]):
                fail('stream', 'A mixed native replacement cannot alias an input or output')
            if _size(incoming) != member.size:
                fail('geometry', 'Mixed normalized replacement retains its complete exact geometry')
            captured_amount += member.size
            if captured_amount > 256 * 1024**2:
                fail('limit', 'Mixed native replacement batch exceeds256MiB')
            raw = self.serialized.read(incoming, 0, member.size)
            repeated = self.serialized.read(incoming, 0, member.size)
            if raw != repeated or _size(incoming) != member.size:
                fail('conflict', 'Mixed normalized replacement changed during capture')
            entry = member.state
            if not raw.startswith(entry.prefix) or not raw.endswith(entry.tail):
                fail('metadata', 'Mixed normalized replacement changed its native metadata or suffix')
            baseline = BytesIO()
            self.project(sources, member, baseline)
            unchanged = raw == baseline.getvalue()
            del repeated, baseline
            if unchanged:
                continue
            if not entry.layout.stream_path:
                object_changes[entry.object_key] = BytesIO(raw)
                continue
            # Keep native StreamingInfo and every opaque descriptor field.
            # Only its known uint32 resource offset changes. The normalized
            # inline wrapper is never copied into a streamed game object.
            resource = entry.pixel_file
            if resource not in resource_parts:
                fail('sources', 'Streamed texture must select a declared resource sidecar')
            count, cursor = entry.layout.byte_count, resource_sizes[resource]
            padding = (-cursor) % 4
            offset = cursor + padding
            if offset > 0xFFFFFFFF or offset + count > MAX_SOURCE:
                fail('limit', 'Appended texture payload exceeds its uint32 or source byte bound')
            pixels = raw[len(entry.prefix):len(raw) - len(entry.tail) if entry.tail else len(raw)]
            if len(pixels) != count:
                fail('geometry', 'Normalized mip payload differs from the native stream size')
            original = fresh.state.asset_index.member(entry.object_key)
            native = bytearray(self.serialized.read(sources[asset], fresh.state.asset_index.state.data_offset
                + original.state.relative_offset, original.size))
            if native[:entry.layout.pixel_offset] != entry.layout.prefix:
                fail('conflict', 'Streamed native descriptor prefix changed')
            if struct.unpack_from('<II', native, entry.layout.pixel_offset) != (entry.layout.stream_offset, count):
                fail('metadata', 'Streamed native descriptor no longer has the expected uint32 range')
            struct.pack_into('<I', native, entry.layout.pixel_offset, offset)
            resource_parts[resource].append((padding, pixels))
            resource_sizes[resource] = offset + count
            object_changes[entry.object_key] = BytesIO(bytes(native))
        # Bound every future file/group before the first output byte is written.
        asset_size = _size(sources[asset])
        asset_cursor = asset_size - fresh.state.asset_index.state.data_offset
        for member in fresh.state.asset_index.members:
            if member.key in object_changes:
                asset_cursor += (-asset_cursor) % 8 + _size(object_changes[member.key])
        asset_output_size = fresh.state.asset_index.state.data_offset + asset_cursor
        if asset_output_size > MAX_SOURCE or asset_output_size + sum(resource_sizes.values()) > MAX_GROUP:
            fail('limit', 'Complete appended mixed native output exceeds source/group limits')
        self.checked(sources, index, config, context)
        self.serialized.rebuild(sources[asset], fresh.state.asset_index, object_changes,
            outputs[asset], self.serialized_config(config))
        expected_files = {name: (size, digest) for name, size, digest in fresh.state.files}
        for name in config['resource_files']:
            prefix_hash, prefix_size = sha256(), 0
            expected_size, expected_hash = expected_files[name]
            for body in self.serialized.blocks(sources[name], 0, expected_size):
                # Hash the immutable bytes actually submitted to the sink, not
                # a later source reread that could miss a temporary ABA change.
                prefix_hash.update(body)
                prefix_size += len(body)
                _write(outputs[name], body)
            if (prefix_size, prefix_hash.digest()) != (expected_size, expected_hash):
                fail('conflict', 'Copied native resource prefix differs from its private source witness')
            for padding, pixels in resource_parts[name]:
                if padding:
                    _write(outputs[name], bytes(padding))
                for offset in range(0, len(pixels), 65536):
                    self.serialized.check()
                    _write(outputs[name], pixels[offset:offset + 65536])
        self.checked(sources, index, config, context)
