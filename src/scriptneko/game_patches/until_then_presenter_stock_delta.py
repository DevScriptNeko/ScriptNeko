# SPDX-License-Identifier: GPL-3.0-only
"""Exact stock-only transport for the staged Until Then 1.8 Windows profiles."""

from hashlib import md5, sha256
import json

from plugins.vn_godot_container.archive import CHUNK, MAX_MEMBER
from plugins.vn_godot_container.batch_archive import GodotBatchArchiveCodec
from scriptneko.adapters.game_patch_until_then_media import ARCHIVE, ARCHIVE_SHA256, ARCHIVE_SIZE, HDR_MEMBERS, MEMBERS
from scriptneko.game_assets.contracts import profile_from_dict
from scriptneko.game_assets.workspace import _binding
from scriptneko.game_patches import delta, delta_shifted_xor
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import Cancellation, GameAssetError


VERSION = '1.8.0'
PREFIX = 'profile_until_then_localization:windows-steam-1574820-pck-'
PREPARED_FIELD = 'until_then_validated_prepared_members_sha256'
PREPARED = MEMBERS | HDR_MEMBERS.keys()
PINS = {
    'en': '1cb0de8c29ac3d88c669a05157174a617cf965e5e937bfacd48e840fb4bbd1f2',
    'de': 'c72e50624f308bfa1394c2ede30126b18236bd0eabce821681309881025b8a02',
    'es': '44e64db4cec73bf75d0c2e269804a807abfac654a890c3d55b331621bdefe147',
    'fil': 'c831ba33a4b4799e1d781830b0df8d0e72c7a41c718dd9dfd2381e002cd877cd',
    'fr': '6a0918a2fc5de5e691fbe81b64e527fe09d7ab13e306ae9d51126532fed5b4f4',
    'it': '69789d8339f97f2f875a044d3afee4d495a3a7bfe3e3f901b736cbfc7a3eea29',
    'ja': '211cdf472583d47545d8027709ca6855293ddd1bd83037361701cc6e1761ea60',
    'zh-cn': '886a8df2267036d6e4597036762426813a32271759a5e74e8d9bd33ce35d0c04',
}
DISPLAY_PINS = {
    'en': '3b43abfb0250355870a0248d61b0b80dbbb223dd43ceaa0e31b021ea52e3a6da',
    'de': 'dc3593cf564b93231687862c4070e140defad086aa4a15ce8cbd46859212f394',
    'es': 'f81250803b78399b2e2ea6dcc9fef32587437e95cb6cd9c6b27dcba9cd0a1283',
    'fil': 'be45a423ed87f0d27332bd2bcec192c02dabfc5e6fce464943b4d4db108870a1',
    'fr': 'cbdfd98810193247dcb07d74a1ea24ee4337979bd1fc8a1715ca11903a706594',
    'it': '152b4451d0101268014630e754bf010c7d5e97b3797aba134294e0706a9ef0b4',
    'ja': 'a6afc2e42f04d814983b10ced71046b7e259a3f51e66b90e9140aee6440799b7',
    'zh-cn': '24f1c91dd5306723ac70fa9d54b7f8c89dfb5db4d011101abdcd5678c298594f',
}
SOCIAL_NAME_PINS = {'en': '0a81146044b488cdef89ba564d9fbfffca1ed746f064079668f4cd10c6c450b0', 'de': '82ea56b81af8402c16600af617a60a05e1834dafea37f61745ba338487aed5f4', 'es': 'c194703a55d1cdf7719f6840db467762eda19789291780703f672583fa2ec812', 'fil': 'a5f93fea6f241bd7a545f9ac02ddd52cf051c6410e189ada111cfb4f0668936a', 'fr': '0ce9845b689915b5106bade56ae984e60bbf87c18a22f18d00e04c8d0deaf6b8', 'it': '9055aaf2a9bd6beda41d45b8d69b2a19e3e5a19640cf46b13a585ff500bc00ac', 'ja': '51d8e512d893258a596330122c99a899bff4149c6bb4213d16ab4afe6ad92dc9', 'zh-cn': 'ffdc891da09755b61239468dbbd80b5018db9eaa87319fe22fc7b9a58ac1dc0a'}
INK_ACTOR_PINS = {'en': 'e65875468b7442677d88809aee651b6c2d0d801d5c8b2f2cedd13357c8dcd66a', 'de': '8919e9205d693218ebd8f19449d4bfe8f0abe6014258e3790501bb5bdf4ed44d', 'es': 'c8602aed93698d434c599c8747af201c402e0f57621768684baaad0c4769fddb', 'fil': 'c626244d67e8096706e6839d420c1c31a35fccd8923cdec41ec9900221f0159d', 'fr': 'a9fb3d6cefc42c5b87f8555e020a6c9c3d60429a296a871c6f6e27053cb877fc', 'it': '63f287a407222569b5f8bd2fe0f5c2ce9353444abe95389eb82a1e7fba28ea7e', 'ja': '50b54a26f610b1db90854b0ac435b526d0d21747a2baaefad16099ef7f4315d5', 'zh-cn': 'ab54c1ee43b8d95b376b6f2328cc7ff4d32afa47fe3b9f080fa1831a9a963b65'}
INK_SCENE_PINS = {'en': '9c90b509953f82590533d5d68cca09576b50cc3b00465e1e40f544f4a1499f91', 'de': '9ed2f3f811ad67e756a49314039e1b70fd009401a8d95b42438b6ef7f5deee4f', 'es': '182d0ba2caa6f73d6ad5f49dca23d34ed69494155a29a4e055f85d30a5e35e25', 'fil': 'aa11fb2ef37c0fd1f16a781635db41d2e08590ed979f0aadc14bf88024ea2ef2', 'fr': 'c5304453cd9cbc99c4e2530e9c114fee6307f849be5dd5388de0530ccbd740b5', 'it': 'd22eaca7e6b1197db445d50cbcdd0267147330836a00c28075b889553d69825c', 'ja': 'a488c15384d85cb5929dc1e1c5c03f5daa87a747dd675244d4d8086dc686093f', 'zh-cn': '155b8cb9a14e62d56d7aef6182ce98b9c561cd9364c926dca40c6b2ea32c2517'}
INK_TYPING_PINS = {'en': '9fe889d87e31e5dbe431fed45d6ba01c925fefd7ea5ed3ec6fcdbc551cd2c67d', 'de': '6fd2eb6f8ece2b105bcf07fde1af11980843e9f0b0cd96b404e69f2b08cc40e1', 'es': 'ea14a3575054b1307d75f1d8082504904b21d08fd9829c3d018b30ef1c4c7255', 'fil': '978cde92bce88f1ac7574d64062a556cf3003d950300ae9eade7805443cfc7dd', 'fr': '7edf451e4937b1eb150a00618bd1b1ffd740f6ddcb3018d159a7f4fc505b3502', 'it': '96ea34f845c8a213a4a1943537f808f62887f9287c983209b6efe88b67f7bc86', 'ja': '9bbcd2945f795064fce998c1d81b6644c061ee66c6b8511cde5596fe1f95f517', 'zh-cn': 'ae825a3b55e07bb15b9d5437a8438b5288db29cc8cbfbe53e19b2857fc890f46'}
INK_SELECTOR_PINS = {'en': '77aa63345dce741382e29225b2aa9e39d1862b4e9e7a3f4a2972785327dbcb3b', 'de': 'c33fa6fc2c62cfdea7f50a60255f9244bd0233ab42105cde1cca1da500cd6a66', 'es': '8a7ab89acab13ea0b6295e7443593523cc9459f7aab08272721cacfddf719ef6', 'fil': 'ef31bd43cd929469808541b353534b353533684a6448c47c35a1b6c32358ef01', 'fr': 'b6641407cc075181c27a023770750c7e07183bcfa03d8b56cbf2d3434b8b30a5', 'it': 'f86cf76472bf306d20997929782b0ded67e6754607a71719d13cb30fedc67a0b', 'ja': 'ae010fc9b7dff391219d113cd62c0635bfba8ddafd0c865a4464fddcf1bec64c', 'zh-cn': 'cb499ee7d359e6fe14e31582457855e2cd3fffe356071e278097b2a5e1986821'}
INK_CONTEXT_PINS = {'en': 'd8ca113639c944c8be365863742d48f20120b91fa54fc3edeca82d6f5e996151', 'de': '56abfea87fa84339acc622e6e6bb2edc5d80b03eadd3cae24c7d7c8acc890037', 'es': 'b4447b2fae6052f10fb8736706ef81707a1f625eb7bfa7281502caf80870d7ab', 'fil': '0e4d50735222a76e19bf547fb6318f6eb3f61063f3729c84741297b0e000e1a6', 'fr': '1b75f26c90b264de7a4016f6998191e0b954022007f3719407c8833be041bad0', 'it': 'fb0a9c5e57a909a15a5a6b095da02fdec5c836ff97ae183cddcf52a5ac825ea9', 'ja': '94ec8b0a24bcff82346391c08759116ac3b918c5b04153ca1e1a5d22bab06bfd', 'zh-cn': '07e92d144ff7033044120f9268238329d5a869fdea12d8f9e7d09a2678063ff9'}
ADMISSION = {VERSION: ('-v9', PINS), '1.9.0': ('-v10', DISPLAY_PINS),
             '1.10.0': ('-v11', SOCIAL_NAME_PINS),
             '1.11.0': ('-v12', INK_ACTOR_PINS),
             '1.15.0': ('-v16', INK_SCENE_PINS),
             '1.16.0': ('-v17', INK_TYPING_PINS),
             '1.17.0': ('-v18', INK_SELECTOR_PINS),
             '1.18.0': ('-v19', INK_CONTEXT_PINS)}


def require(condition, code='invalid_outputs'):
    if not condition:
        raise PatchError(code)


def profile_pin(profile):
    raw = json.dumps(profile, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
    return sha256(raw).hexdigest()


def selected_source(profile, plan):
    identity = profile.get('profile_id', '')
    selection = ADMISSION.get(profile.get('version'))
    if selection is None or not identity.startswith(PREFIX):
        return None
    generation, pins = selection
    locale = identity.removeprefix(PREFIX).removesuffix(generation)
    require(locale in pins and identity == f'{PREFIX}{locale}{generation}' and profile_pin(profile) == pins[locale])
    source, = profile_from_dict(profile).sources
    files = plan['files']
    require(len(files) == 1 and files[0]['name'] == files[0]['path'] == ARCHIVE
            and (files[0]['size'], files[0]['sha256']) == (ARCHIVE_SIZE, ARCHIVE_SHA256), 'source_changed')
    return source


def state(member):
    captured = member.state
    return captured.ordinal, captured.patch_offset, captured.absolute_offset, member.size, captured.md5


def extents(before, after, original_size, output_size, scope, prepared, check, *, shifted=None, embedded=None):
    # The immutable profile witnesses must match role and suffix admission.
    # Only prepared members that already passed the separate native adapter
    # may be considered in addition to the ordinary SDK export projection.
    require(type(prepared) is dict and prepared.keys() <= PREPARED)
    require(all(type(sha) is str and len(sha) == 64 and set(sha) <= set('0123456789abcdef') for sha in prepared.values()))
    require(before.seek(0, 2) == original_size, 'source_changed')
    require(after.seek(0, 2) == output_size and original_size <= output_size <= delta.MAX_BYTES, 'output_changed')
    config = dict(scope.archive.config)
    if prepared:
        suffixes = set(config['projection_suffixes'])
        suffixes.update('.' + name.rsplit('.', 1)[1] for name in prepared)
        config['projection_suffixes'] = sorted(suffixes)
    codec = GodotBatchArchiveCodec(Cancellation(check))
    old, new = (codec.inspect(stream, config) for stream in (before, after))
    base = old.state.payload_base
    require(base == new.state.payload_base and len(old.members) == len(new.members), 'output_changed')
    changes = []
    for baseline, changed in zip(old.members, new.members, strict=True):
        check()
        a, b = state(baseline), state(changed)
        require(baseline.name == changed.name and a[:2] == b[:2], 'output_changed')
        if a == b:
            continue
        if baseline.name in HDR_MEMBERS:
            require(baseline.name in prepared, 'output_changed')
        if shifted is not None and baseline.name in HDR_MEMBERS:
            size, pin = HDR_MEMBERS[baseline.name]
            require(a[3] == b[3] == size and a[2] >= base and a[2]+size <= original_size, 'source_changed')
            stock = sha256()
            for at in range(a[2], a[2]+size, CHUNK):
                check()
                stock.update(delta_shifted_xor.exact(before, at, min(CHUNK, a[2]+size-at)))
            require(stock.hexdigest() == pin, 'source_changed')
            shifted.append((a[2], b[2], size))
        if baseline.name not in prepared:
            rule = _binding(baseline, scope.rules)
            require(rule is not None and rule.kind in {'dialogue', 'image'}, 'output_changed')
            if embedded is not None and rule.kind=='image' and rule.codec.codec_id=='vn_godot_container:until-then-embedded-rgba':
                width = min(a[3], b[3])
                # Keep one full block available for the codec's short alignment tail.
                if width >= delta.BLOCK and base <= a[2] <= original_size-width-delta.BLOCK:
                    embedded.append((a[2], b[2], width))
        changes.append((baseline.name, *b[1:]))
    require(changes and prepared.keys() <= {row[0] for row in changes}, 'output_changed')

    cursor = original_size
    for name, _, position, size, checksum in sorted(changes, key=lambda row: (row[2], row[3])):
        aligned = (cursor+15)//16*16
        require(position == aligned and 0 <= size <= MAX_MEMBER and position+size <= output_size, 'output_changed')
        require(delta_shifted_xor.exact(after, cursor, aligned-cursor) == bytes(aligned-cursor), 'output_changed')
        check()
        weak = md5(usedforsecurity=False)
        strong = sha256() if name in prepared else None
        for offset in range(position, position+size, CHUNK):
            check()
            chunk = delta_shifted_xor.exact(after, offset, min(CHUNK, position+size-offset))
            weak.update(chunk)
            if strong is not None:
                strong.update(chunk)
        require(weak.digest() == checksum and (strong is None or strong.hexdigest() == prepared[name]), 'output_changed')
        cursor = position+size
    require(cursor == output_size, 'output_changed')

    retained, cursor = [], 0
    for _, offset, _, _, _ in sorted(changes, key=lambda row: row[1]):
        require(cursor < offset and offset+32 <= base, 'output_changed')
        retained.append((cursor, cursor, offset-cursor))
        cursor = offset+32
    retained.append((cursor, cursor, original_size-cursor))
    return tuple(retained), tuple(sorted(row[0] for row in changes))


def write(item, original, target, output, scope, prepared, checkpoint, report):
    source, revised = item['original'], item['output']
    require(item['name'] == item['path'] == ARCHIVE and source == {'size': ARCHIVE_SIZE, 'sha256': ARCHIVE_SHA256}
            and item['payload']['algorithm'] == delta.ALGORITHM)
    shifted = []
    embedded = []
    try:
        copies, _ = extents(original, target, source['size'], revised['size'], scope, prepared, checkpoint, shifted=shifted, embedded=embedded)
    except GameAssetError as error:
        if error.code in {'cancelled', 'shutdown'}:
            raise
        raise PatchError('output_changed') from error
    require(len(shifted) == len(prepared.keys() & HDR_MEMBERS.keys()), 'output_changed')
    shifted.extend(embedded)
    shifted.sort(key=lambda row: row[1])
    facts = delta_shifted_xor.encode(original, target, output, source['size'], revised['size'], copies, checkpoint,
                                    shifted=shifted)
    require(facts['original_sha256'] == source['sha256'], 'source_changed')
    require(facts['output_sha256'] == revised['sha256'] and facts['literal_bytes'] == 0, 'output_changed')
    report(revised['size'])
    return facts
