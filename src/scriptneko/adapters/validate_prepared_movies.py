# SPDX-License-Identifier: GPL-3.0-only
"""Admit exact routed Silver Case story and silent title Ogg MovieTextures."""

import json
from pathlib import Path

from scriptneko.game_assets.contracts import GameAssetError

from scriptneko.adapters.game_patch_everlasting_ogg import (
    THEORA, VORBIS, codecs, read_pages, streams, theora_headers_and_frames,
)
from scriptneko.adapters.game_patch_starnova_guard import capture
from scriptneko.game_patches.reader import hash_stream


MAX_OGG_BYTES = 256 * 1024**2
ASSETS_PIN = '259bba03121c9be5f2a01501edf4bca975533d70602d3d173ea1b8a800f0a875'


PREFIX = 'scriptneko-the-silver-case'
RESOURCE = 'TheSilverCase_Data/resources.assets'
PROFILE = ('profile_the_silver_case:windows-steam-managed-ui-prepared-english-movies', '2.2.0')
CLIPS = {
    'video/jisatu_en': (2078, 1526, 770, 123, '7a4b2acbcf95a73d09e74b97ea69d5bc0dca45d1ff59c3fc3a24c2dd9fffed6c'),
    'video/old/jisatu_en': (2080, 1530, 831, 123, '5262bd88e2d38033e6b01229688288ad77a6659c2f4ebfbf5a6fdf0791eb3a48'),
    'video/baian_en': (2141, 1784, 821, 128, '386dc0fdbc0379a2b86b7b44d0990a6ee399dddab47afb7384036a2f171e2348'),
    'video/old/baian_en': (2184, 1949, 822, 128, '77ee1d77a7f112425b397070fe8f6908fb11b6254e95d687a9d622e1a6a120a7'),
    'video/houdou_en': (2178, 1918, 4598, 1261, '066238c070f366fb2640b5cc2f06f13d17844be03fdb81a604458b8aeacee0bd'),
    'video/cut22a_en': (2164, 1873, 1411, 214, 'd454180bd3f5f9e6d2b2f128b80b23301cbc56ec91ab3608a84283fb8efe06fe'),
    'video/old/cut22a_en': (2189, 1973, 1410, 214, '325a5c6d07539fd9ee00775a566561daa0675ef1ed41199411df8f1b2c264e99'),
    'video/cut01_16_en': (2134, 1738, 3744, 544, '94505603228c3a59a910f95b2b44bc2b8f67535756c7c48e48ca94cfcc5a7430'),
}
UPLOADS = {f'{PREFIX}/{alias}.ogv': alias for alias in CLIPS}
NEXT = ('profile_the_silver_case:windows-steam-managed-ui-prepared-english-and-shared-moon', '2.3.0')
SHARED_ALIAS = 'video/moon01'
SHARED_MOON = (2073, 1516, 301, 46, '6dbb54de38a38d2d1fc94ffe5fe2d430cf0779929ce8f1919d815bfc1a5f1651')
SHARED_UPLOAD = f'{PREFIX}/{SHARED_ALIAS}.ogv'
TITLE_CLIPS = {'title/start': (2187, 0, 119, 0, 'ee67a96894a7d76817751f411f0858c126c723265af54d647e1f7c0f42d0a48e'), 'title/loop': (2111, 0, 297, 0, '0df90fa16020db268df59aa9eebcc36f07e0c16dac74129f91af9257ea92f0f7')}
TITLE_UPLOADS = {f'{PREFIX}/{alias}.ogv': alias for alias in TITLE_CLIPS}
JAPANESE_PROFILE = ('profile_the_silver_case:windows-steam-managed-ui-prepared-bilingual-and-title-movies', '2.6.0')
JAPANESE_CLIPS = {'video/jisatu': (2196, 1998, 770, 122, '073280d6bbd1e2f5c00ca5b233b32b092617837f6df7709fc32d3752604126d7'), 'video/old/jisatu': (2179, 1920, 771, 123, '1e87f6bff11abe84c14ad33c12fbbef03157ed3cec2d05d4b63f75f77febcb3a'), 'video/baian': (2063, 1469, 821, 128, 'c26742bbdfa5f7e5db6cd4ec0103f4d45f78cc18077ef15ea5444a97d13060be'), 'video/old/baian': (2096, 1601, 822, 129, 'ae8a6aa1a2071b51c0b97d53f53a2b3e620be0fb2a357c116ed6b3a950eb7cac'), 'video/houdou': (2160, 1857, 4597, 1260, 'a18571e62f65fe094e573bf971e5ac8ad51950c3e0c89c7d6107ee6f7695c962'), 'video/cut22a': (2128, 1722, 1411, 214, '9c82492a5ec70114bef2af5cd9350d3ce6d0092f0e39cd8303353a56b1be137c'), 'video/old/cut22a': (2129, 1723, 1410, 214, 'ab202e0983ec65bdb592a440b3ecaa4db955e80c114e9d9eb162c5a81e2bab77'), 'video/cut01_16': (2123, 1699, 3684, 552, '273b833f21b5de11b2ad42c40983a57bf2c85aaab3de482da958c0ef0454641c')}
JAPANESE_UPLOADS = {f'{PREFIX}/{alias}.ogv': alias for alias in JAPANESE_CLIPS}
EXTENDED_PROFILE = ('profile_the_silver_case:windows-steam-optional-crunch-and-direct-movies', '2.7.0')
DIRECT_CLIPS = {'video/akiba': (2144, 1795, 1171, 177, 'dde7923a566cc7b9a28ab1644c466e2c4d7a860a6b7a6595dd0725dc430d5fe7'), 'video/club': (2075, 1521, 1302, 203, '34ccb6b05b1bfffcd381c5337fc521e372034a81424392c74a71cc956c3e4105'), 'video/colt': (2059, 1454, 167, 11, '646388481c1e6e7c27f1b06072d738358b3458bd0a8437ca67d7e2f37e5546dd'), 'video/cut17': (2071, 1500, 543, 85, '678d6aa277fd4802eebbe04b723d048325343ce121ae0802219ffc4edf7d1206'), 'video/cut18_21': (2156, 1829, 1693, 250, 'f3fc69b0ff931d8b862676735824b1d3936196e1e935ac46f738f48f0be808a7'), 'video/cut22b': (2175, 1914, 105, 19, '20795e45c76e442faa055064d6246293f9bae7cb2f1d1f4317617ea6879f05da'), 'video/cut23': (2146, 1800, 165, 5, '0739b9b0ec282333b77341ceedda32ea2a2582e6648767762c82e856f4624228'), 'video/cut24': (2112, 1659, 181, 31, 'e6f4711e94e05b2a24f2be8b6db865d884e42a21a345f7afbe1e91b636e5a1b1'), 'video/cut25': (2148, 1808, 1020, 149, '79ec31d04b68a1f89ea950a67ad5ba62c5d381d7dcd8646cdbb5b756dca7e7cb'), 'video/cut26': (2090, 1583, 300, 41, 'c20c462adfe90b8e658d87eaec76da9cb208c6111f68697b9564391ca56f7d46'), 'video/cut27': (2052, 1439, 210, 27, 'f0945ae82eb110bcd5e1464e23920d38ad76b4c85b04e192235a5b7586dc6205'), 'video/cut28': (2190, 1974, 181, 28, '7ce8294317b7904af5e75bfc4f88173e0b8a09f0ac6d5b0b0e296ee9b2d2d3a4'), 'video/cut29': (2140, 1774, 541, 85, '5cda84d3a43eb00308b8cadba63f84f26572e9a808631610e18467050a7f58a4'), 'video/cut30': (2145, 1796, 181, 16, 'a221a0a1344e26f754705c93d1a55827f03ca95c5a5219e00b832cf663011662'), 'video/cut31_34': (2168, 1895, 768, 111, '5b8208459892ac5fcb345d21752050a3c778108f3ad1499dcd3db8e5fc9e1563'), 'video/cut35a_b': (2124, 1700, 360, 55, 'cde6fe7680bd5b77f2d8ca140ea2cd753b9b1e2ea72b2685ff7be132a0c76c12'), 'video/dachi02': (2085, 1562, 790, 115, '0236575c4d8c830dfe1fc1fe8005ff8ba1c6613ade39ca5a50d7887b68cf4f63'), 'video/dachi03': (2087, 1565, 232, 39, '958373de29319503c87dad11af847df81944e64cf0883a9bb4bd81672a292b7d'), 'video/dachi04': (2173, 1907, 680, 105, 'f48db7d5b64fcbd1cd0f614b164fb2585a4c92688532779d6abaaf70211af90f'), 'video/dvdman01': (2131, 1731, 206, 33, '1fafea477224dea7aab923a2c55ff2580398619bee29991ffd4310369c43dd26'), 'video/film2': (2070, 1490, 180, 59, '79222bb63315cb2a79ba6f4b4ba1a6f7b66df74b6aeb3f01619d8b94a4308bb4'), 'video/hikaru': (2154, 1827, 645, 98, 'ddba721c115656922e7e49e56b4f8454fdac67b13e75b16dec3d72d0db8a659c'), 'video/hikaru11': (2116, 1685, 272, 42, 'c002e4d59890fac5ebe11776b175d3a84c675d5b4a22d9dfddbc39957bf1bdff'), 'video/hikaru12': (2115, 1682, 595, 85, 'cedc98dd65ef1df505886acfadd4c54a369cf77bddfb12a48531330b2f69cdb8'), 'video/hikaru13': (2157, 1838, 275, 43, '089f05148052344af8ccba1ee10989a9d16b2f6d06f3f7dc37e403df0302c3c3'), 'video/hikaru15': (2195, 1994, 740, 225, 'bda6ea2c0848bdfde91832ed23c49ea60c7f1568eb497cc3ccee173c6e0af608'), 'video/hikaru_s02': (2101, 1620, 254, 28, 'd9259ea4e45b982d3e8fe79ddea4d1ea2b7935e1647c9478fb0e4036140c79a2'), 'video/hikaru_s06': (2126, 1719, 262, 44, '7b17369314b729adc2e3b6663dc82600ddab4af610f2de69271ff5dfc3214e3b'), 'video/hikaru_s08': (2162, 1863, 230, 31, '687dbaa393b055f410965fe330b917f2b4f6a75a00bf17ad0418e615ede57caf'), 'video/kamui': (2110, 1654, 360, 59, 'a1ad9aad3203dc198b07ea69651135d60a9ee75dec857bf315b769b60332e102'), 'video/kamui01': (2191, 1976, 958, 148, 'aab1a0abcdf7f24951e7b3773123cde12675369c97c6ef27f914b55201bad866'), 'video/kamui02': (2066, 1476, 841, 132, 'bf1cad235f3be4a45ae369ca2b86e9f6c223cfa36428bb247f9e37a507fbfdd6'), 'video/method': (2074, 1520, 360, 60, 'c30a30da55936ed7c6513e6664afac07924953c70f77d27b560eac99c4e959d4'), 'video/moon02': (2098, 1610, 346, 48, '2694273da41ee945c1e63993d77544ba6c825b8684fe8c906ee7a8b1da05eadb'), 'video/moon03': (2051, 1437, 210, 28, '6220d9ff790e1c63b9264ba5f5b273131f9b7c0a38435596a8d7791b4c404f81'), 'video/mori02': (2045, 1421, 678, 100, '2b0b3df2ab8d08c11909a1494854e83f76ec5c04bddc295222d7ba32e17fd3d9'), 'video/motiong': (2133, 1736, 531, 86, '7c92d92c41e12b3426179d17cc146bf4b57c9867caff16787876d969d2e4e176'), 'video/musen1': (2192, 1979, 61, 13, '030fd9dbbf3fb45ae1ad38b51fd867d76dd1370122ced0c32d4cfc4eb5cefcc1'), 'video/musen2': (2060, 1457, 61, 13, 'ed85ff549c29855dee7a7726b378e01de604d5d88f2aec1941c2aca71a9ac558'), 'video/nezuonly': (2166, 1880, 67, 14, 'dfc6a4865305ecc27689409b13877a76fccf47cf32780079285c5357c2fd084f'), 'video/nezuroom': (2057, 1450, 1091, 146, '91768b2532c06386c0fc666a3970a5a946f549faaabc5b19331eb12e83cf8bec'), 'video/obake01': (2076, 1523, 422, 60, '7d9cbf8ceb2ee106a6440a4ddc75acb79244819e36527f91f69edd6577cc0db0'), 'video/obake02': (2041, 1412, 659, 104, '3f5e67ed612d36ef7ad4b931886a7796e4f4a4a83608d30c296105b77045f91d'), 'video/old/colt': (2072, 1504, 166, 11, 'c00c9c28dd7f2778e494191f2e4489b3338873463b3b109e6a5f93cdea24ed6e'), 'video/old/cut17': (2132, 1734, 541, 86, '2db9ba3731b32335e82d769f49d01dd4f741a912ff053b4df45cfad34e438f66'), 'video/old/cut23': (2050, 1427, 105, 20, '2de93821d371b57511a0bb1467ff1f2dde1454b7157a219a32ca3d4023b44dd8'), 'video/old/cut29': (2102, 1626, 541, 83, '721462d14f11f0c075e606844cd172c43368ee85bafce50dbd7d540a2ff37198'), 'video/old/kamui01': (2062, 1460, 958, 148, '13f5a0e823014c8d986bdf2becf01ef16c950c6a221e10182eb44e06e060a58d'), 'video/old/kamui02': (2048, 1424, 841, 133, '700e8ce5b15564b03f648f38e13de4ebe992865afa004a9298708d9622a2fbe4'), 'video/old/nezuonly': (2136, 1759, 65, 14, '74c037de517a57453e9b78cbdc823845084d7d33e2a7a7da3ba65d7f07d4f2b3'), 'video/old/nezuroom': (2046, 1422, 1090, 146, '8516283a75ddcae63221540e77157d8524316b654cbf870d4076518e7a81cd74'), 'video/old/s_wpol': (2058, 1451, 61, 11, 'a726161e06a62c8e0f68e5c0f1ef46a63f95b44edd37499f9f12012a59ccca08'), 'video/old/satellit': (2067, 1483, 246, 41, '555fc200ba3cbed95c7b45ae5aa2aeb09e1dc6e5281ca5e6a7c059db2aae7211'), 'video/old/sayaka2': (2105, 1629, 510, 82, '903692538a2726ca5a012a3a06ec92abe158d6e3b1cdf217ee4d908b769c6dd5'), 'video/old/tousatu01': (2122, 1697, 1726, 261, '511ff6f98f55ca4a01c3822d30ab8a3e1e33b9f5ccc10ca9a5386b05b7e88301'), 'video/old/tousatu02': (2193, 1988, 1174, 172, '219db6602940ba061f14406f4ab77f5b23ac82d63caa61142a9bdb88c413a5e2'), 'video/old/yunomi': (2188, 1971, 120, 4, 'cdbb7c0732b3471718f6248005382d3add6de986962979ed2239c7f347465005'), 'video/s_wpol': (2155, 1828, 62, 11, '26994f875f8a7bfd1f44b67633588340d2c12ac829453840c88138027d05e6f4'), 'video/satellit': (2142, 1790, 247, 40, '0dfc5c50569d83d6f07a148712f9d2d43a00e80e8b4413e4a9221e249bb313cf'), 'video/sayaka2': (2040, 1409, 512, 82, '5f33dd3c31c2f8bc9bacf33a0444580befd7855487c0a350f2e101e3fd5800b8'), 'video/teiden2': (2151, 1818, 179, 30, 'aeb2e6622aac92f85f566addcab73dc3a8bce476f7b8c1e566a040e206403650'), 'video/tousatu': (2097, 1602, 3130, 473, '62d492c12607f07e5548e05f2d22829e7284dec68db3806ff25a8b8b14e41131'), 'video/whitetitle': (2159, 1850, 218, 37, '3c7e61530b0a989946d3b6b9ddbd47a5f652937fe18fdcfe3da697fee1dfb63a'), 'video/yunomi': (2049, 1426, 122, 4, 'b004ff46e7926605981a0a8e2e842229c819aac9dfa5e569a90d8205a20f6850'), 'video/yurikoneo': (2091, 1584, 709, 105, 'a7fdf87c4ba4e4c9442f7ba11af8dbb36076aa6e21bc8ea2eff753c968c451b7')}
DIRECT_UPLOADS = {f'{PREFIX}/{alias}.ogv': alias for alias in DIRECT_CLIPS}
ASYNC_PROFILE = ('profile_the_silver_case:windows-steam-optional-direct-and-typed-opening-movies', '2.8.0')
ASYNC_CLIPS = {'video/old/op': (2127, 1720, 4646, 719, '31865b54a55e61841dfc08510908b3ba1bf555426d31a7ef1e945a5e3b404937'), 'video/op': (2177, 1917, 3780, 956, '5244ebe7c6686f0f5dd48f6f64c9b38ec0351e06f8b0d140c69b002ac11784d1')}
ASYNC_UPLOADS = {f'{PREFIX}/{alias}.ogv': alias for alias in ASYNC_CLIPS}
FILM2_PROFILE = ('profile_the_silver_case:windows-steam-exact-film2-crunch-stock', '2.10.0')
FILM2_ALIAS = 'video/film2'


def movie_descriptor(alias):
    if alias == SHARED_ALIAS:
        return SHARED_MOON
    if alias in TITLE_CLIPS:
        return TITLE_CLIPS[alias]
    if alias in JAPANESE_CLIPS:
        return JAPANESE_CLIPS[alias]
    if alias in DIRECT_CLIPS:
        return DIRECT_CLIPS[alias]
    if alias in ASYNC_CLIPS:
        return ASYNC_CLIPS[alias]
    return CLIPS[alias]


def require(condition, explanation, code='invalid'):
    if not condition:
        raise GameAssetError(code, explanation)


def selection(originals, extras, *, profile_lookup=None):
    selected = [item for item in extras if item['path'].split('/', 1)[0].casefold() == PREFIX]
    if not selected:
        return {}
    names = {item['path'] for item in selected}
    paths = UPLOADS
    if profile_lookup is not None:
        selected_profile = profile_lookup()
        key = selected_profile['profile_id'], selected_profile['version']
        if key == FILM2_PROFILE:
            paths = {f'{PREFIX}/{FILM2_ALIAS}.ogv': FILM2_ALIAS}
        if key in (NEXT, JAPANESE_PROFILE, EXTENDED_PROFILE, ASYNC_PROFILE):
            paths = UPLOADS | {SHARED_UPLOAD: SHARED_ALIAS}
        if key in (JAPANESE_PROFILE, EXTENDED_PROFILE, ASYNC_PROFILE):
            paths.update(TITLE_UPLOADS)
            paths.update(JAPANESE_UPLOADS)
        if key in (EXTENDED_PROFILE, ASYNC_PROFILE):
            paths.update(DIRECT_UPLOADS)
        if key == ASYNC_PROFILE:
            paths.update(ASYNC_UPLOADS)
    require(len(names) == len(selected) and names <= paths.keys(),
            'Select distinct, directly routed Silver Case movies', 'conflict')
    source = [item['sha256'] for item in originals['files'] if item['name'] == item['path'] == RESOURCE]
    require(source == [ASSETS_PIN], 'Silver Case movies require the exact Steam resources.assets', 'lineage')
    require(all(0 < item['size'] <= MAX_OGG_BYTES for item in selected)
            and sum(item['size'] for item in selected) <= 768 * 1024**2,
            'Prepared Silver Case movies exceed their total input size', 'limit')
    return {paths[item['path']]: item for item in selected}


def probe(path, tool, room, check, *detail):
    data = capture(tool, ['-v', 'error', '-protocol_whitelist', 'file', '-f', 'ogg',
                          *detail, '-of', 'json', path], room, check, seconds=260, maximum=4*1024**2)
    return json.loads(data)


def decode_clocks(path, tool, room, check):
    result = probe(path, tool, room, check, '-select_streams', 'v:0', '-show_frames', '-show_entries',
                   'frame=pts,pkt_dts,duration,width,height,pix_fmt')
    return result['frames']


def describe(path, tool, room, check):
    streams = probe(path, tool, room, check, '-show_streams')['streams']
    fields = ('codec_name', 'width', 'height', 'pix_fmt', 'r_frame_rate', 'sample_aspect_ratio',
              'start_time', 'time_base', 'duration_ts', 'channels', 'sample_rate')
    return [{key: row[key] for key in fields if key in row} for row in streams]


def lanes(path, check, *, silent=False):
    records = streams(read_pages(path, limit=MAX_OGG_BYTES, check=check,
                                 page_limit=32768, sequence_limit=32768))
    kinds = codecs(records)
    expected = {THEORA} if silent else {THEORA, VORBIS}
    require(set(kinds) == expected, 'Silver Case movie must retain its exact declared track kinds')
    return {kind: records[serial] for kind, serial in kinds.items()}


def validate(stock, incoming, alias, room, check, ffprobe):
    require(alias in CLIPS or alias in TITLE_CLIPS or alias in JAPANESE_CLIPS or alias in DIRECT_CLIPS or alias in ASYNC_CLIPS or alias == SHARED_ALIAS, 'The selected MovieTexture has no qualified direct language route', 'conflict')
    stock, incoming = Path(stock), Path(incoming)
    movie_id, audio_id, frames, audio_pages, original = movie_descriptor(alias)
    with stock.open('rb') as source:
        stock_pin = hash_stream(source, MAX_OGG_BYTES, check)['sha256']
    require(stock_pin == original, 'The embedded stock Ogg differs from its qualified source', 'source_changed')
    try:
        silent = alias in TITLE_CLIPS
        baseline, edited = (lanes(path, check, silent=silent) for path in (stock, incoming))
        original_audio, prepared_audio = baseline.get(VORBIS, ()), edited.get(VORBIS, ())
        require(len(original_audio) == audio_pages
                and [page.raw for page in original_audio] == [page.raw for page in prepared_audio],
                'The prepared Silver Case movie must preserve the original Vorbis pages')
        old_headers, old_packets = theora_headers_and_frames(baseline[THEORA])
        headers, packets = theora_headers_and_frames(edited[THEORA])
        require(old_headers[0][:37] == headers[0][:37]
                and len(old_packets) == len(packets) == frames
                and [bool(packet) for packet in old_packets] == [bool(packet) for packet in packets],
                'Silver Case native picture layout, frame rate or empty positions changed')
        require(old_packets != packets, 'The prepared movie has no encoded frame changes')
        require(describe(stock, ffprobe, room, check) == describe(incoming, ffprobe, room, check)
                and decode_clocks(stock, ffprobe, room, check) == decode_clocks(incoming, ffprobe, room, check),
                'Silver Case decoded presentation or stream properties changed')
    except (AssertionError, OSError, ValueError) as error:
        if isinstance(error, GameAssetError):
            raise
        raise GameAssetError('invalid', 'Cannot read exact Silver Case native Ogg streams') from error
    return dict(movie_object=movie_id, audio_object=audio_id, video_frames=frames,
                identical_vorbis_pages=audio_pages, exact_decoded_clock=True)
