# SPDX-License-Identifier: GPL-3.0-only
"""Exact local Root Letter ASF stock and qualified native editing ranges."""

ROOT = "RootLetter_Data/StreamingAssets/MOVIE/Windows/en/"

# Size, SHA-256, frame count, audio packets, half-open ranges, populated ASF extension.
STOCK = {
    ROOT + "001_chapter.wmv": (
        8_909_531, "a1b2e0deafa3b7fe04d3c2e764b416b9158a1549b708c9df2d3047efd5ca29ff",
        241, 0, ((40, 241),), False),
    ROOT + "002_chapter.wmv": (
        8_458_329, "07b1d5ad354147a933c0e171b87e0b665940e5394b4f5166d72e3905344d9245",
        241, 0, ((41, 241),), False),
    ROOT + "003_chapter.wmv": (
        8_471_129, "89b57a40c2c932e07201490c84beebcb2c2033004ec128dc72c2758f570d1b2f",
        241, 0, ((41, 241),), False),
    ROOT + "004_chapter.wmv": (
        8_794_331, "d10a57f9dec24781372839e05507bf9424a455e543e70aa89b73747ea998ad28",
        241, 0, ((40, 241),), False),
    ROOT + "005_chapter.wmv": (
        8_624_729, "626e195c27c8e3dcb4f27e3880a9a41128a4aa1e9f4715afa1e2a654859210f7",
        241, 0, ((41, 241),), False),
    ROOT + "006_chapter.wmv": (
        8_163_931, "6e2daf682bfbb5035a0d49cd65088494553741e603033066217f94e2c59ccbc3",
        241, 0, ((41, 241),), False),
    ROOT + "007_chapter.wmv": (
        8_688_731, "7e2347f0342fed0ed5795a520f0911832359c2358bd2ec7f812d988f72dd7927",
        241, 0, ((40, 241),), False),
    ROOT + "008_chapter.wmv": (
        8_077_531, "dc409ab13ae090c41d1204947340692dc3b33998db4017e91ea9911bd1f5d4a0",
        241, 0, ((40, 241),), False),
    ROOT + "009_chapter.wmv": (
        8_128_731, "b38a937d41abb1ab6e799eaa8f4d149f34354271f08c4d0fcbf6399b60cfb1f8",
        241, 0, ((40, 241),), False),
    ROOT + "010_chapter.wmv": (
        8_381_531, "a83210b2cb07464bd92e3c83a4b3d43a72345847945a7872155e946f615927b6",
        241, 0, ((40, 241),), False),
    ROOT + "011_chapter.wmv": (
        8_282_331, "7b7709a94804542247a876ec8c15e43528701738810ccd465798b59145682c42",
        241, 0, ((40, 241),), False),
    ROOT + "012_chapter.wmv": (
        7_242_331, "02d5f791424458cb88c4de3a29dccaa37f0ad233bdee5124aa615eafe1b6918b",
        241, 0, ((40, 241),), False),
    ROOT + "013_chapter.wmv": (
        7_107_931, "8af1a11a9d699a3ceeb81f49b385c48624801f20c88c58581897d48df98fca38",
        241, 0, ((40, 241),), False),
    ROOT + "014_chapter.wmv": (
        7_891_931, "a90bb9f1ae0bafb0c6f1147538b22b6baa2beabb81c8df41e36e617d52fc4679",
        241, 0, ((40, 241),), False),
    ROOT + "015_chapter.wmv": (
        6_935_131, "dcca40df5bff7b8fa5308363b267afced41f0d84f35f4ba539607655472486d0",
        241, 0, ((41, 241),), False),
    ROOT + "016_chapter.wmv": (
        7_184_731, "84b7910984099da7cb119869d1f0e38798157e14aa3fa14f9dbc481d96c0242c",
        241, 0, ((41, 241),), False),
    ROOT + "017_chapter.wmv": (
        6_807_131, "1ca094891c71ef09bcca0657fc6e6872173828168f38d435ea3a9d5f2f6b04f2",
        241, 0, ((41, 241),), False),
    ROOT + "018_chapter.wmv": (
        6_832_731, "dd7eb1611a8c3c02ad6f1bcd3f8bd53dfbff4c9c21ea54e79d76a2def642d270",
        241, 0, ((41, 241),), False),
    ROOT + "019_chapter.wmv": (
        6_717_531, "aa6e6af02fefb742c641a63286b9d8cd55c68bbe1a75f5de2a45479adefd1fac",
        241, 0, ((41, 241),), False),
    ROOT + "020_chapter.wmv": (
        7_434_331, "12ac89dabee9f288ffcefe56a39c152f0aa5c0002f644d551a0b5666a9086485",
        241, 0, ((40, 241),), False),
    ROOT + "021_chapter.wmv": (
        8_941_531, "fd57c5bb837c9b976b51b13237ae82341c145a5ede6a1b3d617f92e7a0e3e975",
        241, 0, ((40, 241),), False),
    ROOT + "OP_MOVIE_1.wmv": (
        97_076_920, "bce7f4f4be563f4178e26e0a51ccaf577ffa12c2387f45de32edef6cea8118c6",
        2184, 2199, ((108, 120),), True),
    ROOT + "RT_MV_scene_001.wmv": (
        32_542_104, "61ab26c49eed74fd2d8604c5a521726fe3f7e80fce9ad985d6d6aedf8c8837eb",
        1571, 0, ((774, 786),), True),
    ROOT + "RT_MV_scene_002.wmv": (
        21_076_420, "404329761b54c058c427809c7bae5ef9c47282fe31ec14fb94e9b51bbe8976dd",
        1155, 0, ((230, 242), (890, 902)), True),
    ROOT + "RT_MV_scene_003.wmv": (
        38_570_904, "009148c332c0dc1e5ccf85881a6d4c5f018131758f09e47925b626b6a18eb060",
        1571, 0, ((64, 76),), True),
    ROOT + "RT_MV_scene_004.wmv": (
        31_099_000, "f8d3a3881e98b0ce6c937fb206e28ea5c3d518ae45141390905518fa01f60c57",
        2058, 0, ((419, 431),), True),
    ROOT + "RT_MV_scene_005.wmv": (
        53_524_852, "abd07017c2306287c1724ccd0e54f33112aafa682173e7b28603c9e0e44299cd",
        3313, 0, ((159, 171),), True),
    ROOT + "RT_MV_scene_006.wmv": (
        33_758_224, "f68cdd3cbf78ca65b8839ba26eefbcacd68fcf8381a19e0a19a076501558f13e",
        2177, 0, ((1980, 1992),), True),
    ROOT + "RT_MV_scene_007.wmv": (
        31_246_116, "a922bb34905b9877d0a5b21fabc4be38d68b3972cabe79ed8f61c2c297485df5",
        1640, 0, ((1069, 1081),), True),
    ROOT + "ed_normal.wmv": (
        104_168_210, "fe869eebec117e1e1c51f63fa636726109d75199357bf4433adc39ae2a9e9672",
        3251, 2543, ((2874, 2886),), True),
    ROOT + "ed_true.wmv": (
        117_163_488, "1c31db22f6598cc5c337e6f2e43be9e4d114ba211fb208e04fa0eda6841c65b2",
        3625, 2377, ((404, 416),), True),
    ROOT + "result_003.wmv": (
        7_901_669, "0b653e7972772247c0446264dadd0d64575f05b14dd4e4694d45219364111d6c",
        437, 343, ((216, 228),), False),
    ROOT + "result_004.wmv": (
        11_700_117, "c71aff43e9d20136cac60df9fc5ccceeeea16d72d8320a98e7cac3199b268de3",
        659, 517, ((180, 192),), False),
    ROOT + "result_005.wmv": (
        14_583_323, "c7414a666ee6aec52ff7b04503702012eac8904c4864ee7aaf803935281890bc",
        696, 546, ((180, 192),), False),
    ROOT + "result_006.wmv": (
        16_199_335, "07104212d9a0bc3704dd3f9a10c4455a55e55149b797e8c1e9067d0df98fbfcd",
        764, 599, ((180, 192),), False),
    ROOT + "result_007.wmv": (
        17_776_929, "a37c47f6076e24b2001a9ec983f05adb6c3dd4581bf82b885c9bef467f1a6fcd",
        736, 577, ((180, 192),), False),
    ROOT + "result_008.wmv": (
        33_066_601, "617c5094c89bc5a18d9bfa95f7957f3e0e5e818e567e461bb594f4797e676c8d",
        1083, 848, ((180, 192),), False),
}
