# SPDX-License-Identifier: GPL-3.0-only
"""Local Danganronpa 1 and 2 video and companion audio. Give the decoder only authenticated member windows."""

from hashlib import sha256
from pathlib import Path
import os
import subprocess
from tempfile import TemporaryDirectory
from scriptneko.game_library.paths import open_readonly
from .movie_preview import MovieSlice, encoder, LIMIT

# Keys identify verified video members. Values identify matching audio in
# the common WAD. Both offsets are absolute native archive offsets.
PAIRS = {
    (
        "Dr1/data/us/movie/movie_01.ivf",
        "dr1_data_us.wad",
        794028215,
        32577187,
        "1ff23b81d488910d952396ebdbdf8a725b789129c25bb8ea4b831fdfcc46952f",
    ): (
        1194992932,
        1476263,
        "a19caf53c216694091a6941e1185b69f8cee931730845981b1d1ee6de3ff70de",
    ),
    (
        "Dr1/data/us/movie/movie_02.ivf",
        "dr1_data.wad",
        1196469195,
        6643394,
        "8e6a3ab7f14174cc88b149b56fbdc5e7245ba7c675a748dcca7212d8e03c46e9",
    ): (
        1203112589,
        264489,
        "edf70996b8ab9e959219113f73c8f02a1c5c8d8d0471b571ac59814d018bfbb5",
    ),
    (
        "Dr1/data/us/movie/movie_03.ivf",
        "dr1_data_us.wad",
        826605402,
        40512141,
        "251595a0f0de3303ab6b287fd2fd1c164070b4169a5cabf3ebcea13367a46809",
    ): (
        1203377078,
        1855580,
        "554142cc7c88e337e884460039a32474d14c005d794c7736baa69005134ce080",
    ),
    (
        "Dr1/data/us/movie/movie_04.ivf",
        "dr1_data.wad",
        1205232658,
        6483900,
        "c7931d8799caa83266f5d866683544ab534756f00f694eaea5a20ba50615df76",
    ): (
        1211716558,
        264489,
        "acd486c9913af3ebfdb811075c4a62c315f38ca66949b0a90245f5747e2ff95f",
    ),
    (
        "Dr1/data/us/movie/movie_05.ivf",
        "dr1_data_us.wad",
        867117543,
        41732985,
        "eb073f5a03c4427af4ca39c06dc425bfb7c2f798eb4f8e9de7a77bb4b847261b",
    ): (
        1211981047,
        1783174,
        "b073100744459f0e1418d651b894cff31f48585571a2899e33f920978b78dbdf",
    ),
    (
        "Dr1/data/us/movie/movie_06.ivf",
        "dr1_data.wad",
        1213764221,
        6551807,
        "0d95d0b3619f7441376b751c24a930a274f10987c4a77a50e8fc23e1d7ada931",
    ): (
        1220316028,
        264489,
        "687fcae7b51bf4794ef5d5ce179d69d7bd9ff1c31b055e84ab1795cca7412466",
    ),
    (
        "Dr1/data/us/movie/movie_07.ivf",
        "dr1_data_us.wad",
        908850528,
        46784627,
        "84703cdda159926c85216bdd5a89fe9d96d8a706135dc4226d1e4c783042c66d",
    ): (
        1220580517,
        1970036,
        "69088524144e69fae2be2506a3301cbe211daee11dadf96f9941ac738fceae25",
    ),
    (
        "Dr1/data/us/movie/movie_08.ivf",
        "dr1_data.wad",
        1222550553,
        6548734,
        "33fd634264e4047dcf0b04c2084893744b549c458459d70aafa4e9968774ff30",
    ): (
        1229099287,
        264489,
        "80560df6464e858a448a01631b558bbc1cd9ad78b058efbdc4422cd28848ee63",
    ),
    (
        "Dr1/data/us/movie/movie_09.ivf",
        "dr1_data_us.wad",
        955635155,
        26833597,
        "8d817514e6e67c6372cfb65c96db1201a53d2193c5cae20dd8dcf0a969dc12ef",
    ): (
        1229363776,
        1024495,
        "89709e2538d1a677f8852200559aec03fef95ee7c7df42e27775f6e35daa7ab4",
    ),
    (
        "Dr1/data/us/movie/movie_10.ivf",
        "dr1_data.wad",
        1230388271,
        6548347,
        "9f2930868ef821b1072f0e81a64d15701a9e60133f7f8f8abbf39c47299b0e20",
    ): (
        1236936618,
        264489,
        "af7cfb57cfe77005c715602ebf5dc2a6ea38b4d0d4c5d8451a22d8c3555c2355",
    ),
    (
        "Dr1/data/us/movie/movie_11.ivf",
        "dr1_data_us.wad",
        982468752,
        47397936,
        "f0b01d771ffab0437968280c5509aa45f37b0e3ccbe9d169d5567be0457df54c",
    ): (
        1237201107,
        2088321,
        "7be726150017016eb7dcf7cbf6b1e1f4f563b5063842f5510c0ddd940be17b21",
    ),
    (
        "Dr1/data/us/movie/movie_12.ivf",
        "dr1_data.wad",
        1239289428,
        6556448,
        "5ea0e22b6b0ddb8dc828eb739b80c552b2dc8ce67b7f90acdd3901876812d298",
    ): (
        1245845876,
        264489,
        "d10a7653a014e7fb5fc75ea4b7854e303fbe23cb81a4be83809d4e3fc8fe7080",
    ),
    (
        "Dr1/data/us/movie/movie_13.ivf",
        "dr1_data_us.wad",
        1029866688,
        38558882,
        "11a0faeeb11dfe038eb34808ef4cca47d796c01be7362d26307d3fdc10497a20",
    ): (
        1246110365,
        1754309,
        "b4f233a13d6a2e426874e1f8aefc4b67d8220023013d3bedeab8477c9cf3b60a",
    ),
    (
        "Dr1/data/us/movie/movie_14.ivf",
        "dr1_data.wad",
        1247864674,
        6564380,
        "cc52b850c21ca7c3e4fdca078ff72d3d9a4336e7cc67720d7a54bd573c4bc7fa",
    ): (
        1254429054,
        264489,
        "79b8b69ae7cec8023e363d4b6f317355c2254cebea7ef24a8141e1236c719c7f",
    ),
    (
        "Dr1/data/us/movie/movie_15.ivf",
        "dr1_data_us.wad",
        1068425570,
        36909728,
        "efcd320f603ccad15fe510b244c3a444fa3380dfb4f4c65ea5390d3ba889f91d",
    ): (
        1254693543,
        1704884,
        "09214856b43f326db90cda37459c45c7dd593c8f856554723b0daeb3a5c84f5c",
    ),
    (
        "Dr1/data/us/movie/movie_16.ivf",
        "dr1_data.wad",
        1256398427,
        4868895,
        "be337d6baf32d1be30bc00b1263848cab99652056e2643652314d96fd66d9dfb",
    ): (
        1261267322,
        240549,
        "5bd6fa6f91ba8fa1a9579fe39a90be878310cfe2ef7c3ed7da895d772338bbfe",
    ),
    (
        "Dr1/data/us/movie/movie_17.ivf",
        "dr1_data.wad",
        1261507871,
        4914451,
        "c92c085bbefc83132d1b5382ee1a1f44327e3e20cbf7f77b7c4839450bb428e7",
    ): (
        1266422322,
        240549,
        "39f7d6e08499fa57bb23bbd6fb565529112fdbbb43f79cbbb593c5c974a94c64",
    ),
    (
        "Dr1/data/us/movie/movie_18.ivf",
        "dr1_data.wad",
        1266662871,
        4872859,
        "649570e9c8c67c47df7fbfa1f6ddc3cef9fb9b5a0cf0105e6868d6dbab9800fb",
    ): (
        1271535730,
        240549,
        "ae74cc069b2d195ef133edc0ef15ef16e39cf62c49e2ee0af9093566bae996a9",
    ),
    (
        "Dr1/data/us/movie/movie_19.ivf",
        "dr1_data.wad",
        1271776279,
        4863591,
        "efab427367300dc5d7763073c61bd30722d3710d1af997a162ee3c6dbc9a143b",
    ): (
        1276639870,
        240549,
        "a11899fa27ad60fa8a14929bbcf2feec9eeaeaa67447ccca131df83c2bc95091",
    ),
    (
        "Dr1/data/us/movie/movie_20.ivf",
        "dr1_data.wad",
        1276880419,
        5179830,
        "1e2c2ebb60ca481a3bd76f6c781f7f9d3cf63147c6e2c663a4691d8857e28933",
    ): (
        1282060249,
        240549,
        "75bf033b1961e2986e6d3054645183ea747179d28f94f58c038c57720b4289c8",
    ),
    (
        "Dr1/data/us/movie/movie_21.ivf",
        "dr1_data.wad",
        1282300798,
        3081455,
        "f4dabbad154cd217256a9d2ee414810de72880f65ac72d96d719f147a13d4199",
    ): (
        1285382253,
        151583,
        "5ce902f92ad435f0a5a993d9f0ec3752b349af138a12d90f2255235a9d54952b",
    ),
    (
        "Dr1/data/us/movie/movie_22.ivf",
        "dr1_data_us.wad",
        1105335298,
        1852863,
        "646023ebf2b63ada0f3b369f86c4ae0f889ae7c99a1174dbcf6d8b444de666c6",
    ): (
        1285533836,
        107974,
        "f94118c7478eea480326968777b20a693063a79ec749c7586052decc7ddcc128",
    ),
    (
        "Dr1/data/us/movie/movie_23.ivf",
        "dr1_data.wad",
        1285641810,
        2626917,
        "cc9f24da59929999eadd8e1f60492c7b4a52437d5323f72b331cb53bbceacd4a",
    ): (
        1288268727,
        125484,
        "0656b3a4be0556e19c16fa2bdc5e1ff9bfe9a0e8c6ca9ca811a4ffd4b8eab213",
    ),
    (
        "Dr1/data/us/movie/movie_24.ivf",
        "dr1_data.wad",
        1288394211,
        1292986,
        "2471d463328de6577e98b49e4fe507354969abc21d9950f0456fb66da89cad54",
    ): (
        1289687197,
        71714,
        "a31fd59842119fe7e6e1b264d8ff43a3d302de2e188805900c36a2e9ae146901",
    ),
    (
        "Dr1/data/us/movie/movie_25.ivf",
        "dr1_data.wad",
        1289758911,
        1722053,
        "619e151c7423031e561b79a2cab06f067adf8872e9ae254d2316b533b6845812",
    ): (
        1291480964,
        97166,
        "59914588852c94cc86ddca41fa3618f289b97d83380f257d61976c094075f9db",
    ),
    (
        "Dr1/data/us/movie/movie_26.ivf",
        "dr1_data.wad",
        1291578130,
        3109999,
        "15a19618dc3dca02c2b13c33a441b88ffafe1467cec3f06b0ae0b37b1bdd50d7",
    ): (
        1294688129,
        159838,
        "03a526bce7a32fc82a993888cff73c6bae86e5350d4e37e3affec981e5288d76",
    ),
    (
        "Dr1/data/us/movie/movie_27.ivf",
        "dr1_data.wad",
        1294847967,
        1765088,
        "3d39d06acb8a3a70fccb9d8e6a3a2e15a5f372bb6e18414bef577764324be9c2",
    ): (
        1296613055,
        93176,
        "5e6cda3717eac2e8c9057d9f0e5b26bb5d79873dfb784398c10e73824656ba50",
    ),
    (
        "Dr1/data/us/movie/movie_28.ivf",
        "dr1_data.wad",
        1296706231,
        3091098,
        "97140a393288d1cfbae952a09ce08ae2e6275b35a38d75c14a787104140fe819",
    ): (
        1299797329,
        151583,
        "dd16dbb66aa3d145f4a143151b4bc00859b81a2d891c44d244ee74aacbe48143",
    ),
    (
        "Dr1/data/us/movie/movie_29.ivf",
        "dr1_data.wad",
        1299948912,
        10378637,
        "ceec22bc6ee516e7b4c4146f575103998ca95034d5473be7edb4ae3dbbbba13d",
    ): (
        1310327549,
        519199,
        "2a12a4094b41df2005648ca7425b7ed50a6e4b3ec46ccc82626db02fb6f77436",
    ),
    (
        "Dr1/data/us/movie/movie_30.ivf",
        "dr1_data.wad",
        1310846748,
        11002565,
        "10307d9a17523a6bbdcb44f276bca912a56165818060b99399e8922fc22a4a92",
    ): (
        1321849313,
        519199,
        "50c11fd9f3f899bfde9637f49d6fcf15b5d0a2d10506c99da41fae174ca160a9",
    ),
    (
        "Dr1/data/us/movie/movie_31.ivf",
        "dr1_data_us.wad",
        1107188161,
        17647723,
        "46582d80278654a616b443fae529089ef166b336abac54b286e6dc9be1615314",
    ): (
        1322368512,
        727584,
        "f07a816405f91050cf6d78b3b1fe6fbe6c3970f28cf10ee465d2efdca1d0eb61",
    ),
    (
        "Dr1/data/us/movie/movie_33.ivf",
        "dr1_data_us.wad",
        1124835884,
        128410255,
        "f231ce4181309ff4520bcf8b238ead45bf88beedada6f566d4c85299e3e43894",
    ): (
        1323096096,
        5385688,
        "d231a4b440cb4f89071d7fa668488e59d84723393dc3012d6a372849759fdada",
    ),
    (
        "DrCommon/data/us/movie/movie_00.ivf",
        "dr1_data_us.wad",
        1264879240,
        41330815,
        "8d83834fc9e4aef46d3b1b9ffac225db197b476196da14701af58388d68ea987",
    ): (
        1791107310,
        1919169,
        "cc0fa20d41d25f83095230da0a0e56166570b486e13968b8b3bbd9b0831cc749",
    ),
}


# DR2 is a separate installation. Select the bank solely by the full pinned
# member tuple. The common opening movie has the same virtual name in DR1.
DR2_PAIRS = {
    (
        "Dr2/data/us/movie/movie_01.ivf",
        "dr2_data_us.wad",
        1045902487,
        30741388,
        "494ee17ff3ebd04ec8c078f57930b62ee5df66b24bb7ae14c1fcf21af6bb4a25",
    ): (
        2337852090,
        1296567,
        "8f8b39508e3fe192f10a037253ca116e8bba34a2e66123929298d23612abbf7e",
    ),
    (
        "Dr2/data/us/movie/movie_02.ivf",
        "dr2_data.wad",
        2339148657,
        6810586,
        "cca1918e1d4cf4d4f3e62c2481da459852f44db36a0b67ea0afa957bbf99d6c4",
    ): (
        2345959243,
        294867,
        "12259d2cccc7ac5826cf737647e35f37cc393da6f262ab0b407d37643d58a238",
    ),
    (
        "Dr2/data/us/movie/movie_03.ivf",
        "dr2_data.wad",
        2346254110,
        7749711,
        "f128a14b8ac1db7f967060721b887b352daadda5c58fa16e379934d9cb68df37",
    ): (
        2354003821,
        349239,
        "c118e1199f4dde0763db6f06c4c2733db77d7facb6ebe9b8f98dd8e784cedb3f",
    ),
    (
        "Dr2/data/us/movie/movie_04.ivf",
        "dr2_data.wad",
        2354353060,
        5087337,
        "d80dddd337f56d780e8082ff2bed30ea13e9cd509f042aad351fd00e36a8f82f",
    ): (
        2359440397,
        177077,
        "ee07b43188b29856743a8f709a3026be2c5c6f6e6da8e2cd0851178d3f23984d",
    ),
    (
        "Dr2/data/us/movie/movie_05.ivf",
        "dr2_data.wad",
        2359617474,
        15742038,
        "660d53e8e8f21b38ffd187781c084119007bb02a261f7540389c297497cd8652",
    ): (
        2375359512,
        687587,
        "10e4fe4da0b7eb647dd721c32df9c1f87033db8df1b0d01600301311771ce827",
    ),
    (
        "Dr2/data/us/movie/movie_06.ivf",
        "dr2_data_us.wad",
        1076643875,
        13873427,
        "47d9bedb722c877a43248e07f6a5a637b37c3927a38338f469aa23fb824d0109",
    ): (
        2376047099,
        676190,
        "9b84838aba77475dc85e2c91b8d69e57b30e04bda81c90730705021f43155345",
    ),
    (
        "Dr2/data/us/movie/movie_07.ivf",
        "dr2_data.wad",
        2376723289,
        15000765,
        "1706edbd21eda48045ed4eb3f9acde2d7214bd4d19bc2544ec74c0d4f6c51e6f",
    ): (
        2391724054,
        581138,
        "fff1271fd160217426e0a883555e5eb9012082f0eaf34ea21e94b75ea432e3e6",
    ),
    (
        "Dr2/data/us/movie/movie_08.ivf",
        "dr2_data_us.wad",
        1090517302,
        145933177,
        "9ee2898a09f43d756be303229eb0805c7d6112f4e71dfd2656672901347b10fb",
    ): (
        2392305192,
        6274560,
        "06dd1ca522c97487dfe56f6a8e8e6a7cc576701ce53b48785588df0ced821f6f",
    ),
    (
        "Dr2/data/us/movie/movie_10.ivf",
        "dr2_data.wad",
        2398579752,
        4373430,
        "7946923917955f9142328395c957a89d25adb4a12bfbcb79d180eef26afe1589",
    ): (
        2402953182,
        191625,
        "25cc255e1de4df9fdc162b9f84808c2c76857e797977a2294eef29ec8cbad53a",
    ),
    (
        "Dr2/data/us/movie/movie_11.ivf",
        "dr2_data.wad",
        2403144807,
        6139550,
        "a137678cb2422b0e919d8b7e617177b7c54ef849592ff5cfb9e7a3f5d985b58b",
    ): (
        2409284357,
        242473,
        "aeb6dedf31f326ad9cd4b129622c3a7547539097dd1d407c4a73877d725084c0",
    ),
    (
        "Dr2/data/us/movie/movie_12.ivf",
        "dr2_data.wad",
        2409526830,
        4224297,
        "c3bc727d87af2cbd3908128ca949e87b2e0248b7e2530389a87288ba16b7361a",
    ): (
        2413751127,
        209348,
        "cf55cc1b96d612eb151fda7303092e2cc92b96ce668e0a79f5002444cd2716ab",
    ),
    (
        "Dr2/data/us/movie/movie_13.ivf",
        "dr2_data.wad",
        2413960475,
        5428852,
        "10be3d6800991c32aa707879195a7be3500d6569753db77c8588e7c1addc2a70",
    ): (
        2419389327,
        213531,
        "c7e23ed02af5df7106e12de10f2413d13c82cdf9a3646eb1917b4ad1637446f5",
    ),
    (
        "Dr2/data/us/movie/movie_14.ivf",
        "dr2_data.wad",
        2419602858,
        5198408,
        "1c74a279f834c1502dc27306b2da1139ce5b07c9ee7e78d5d7f11aab26190332",
    ): (
        2424801266,
        237722,
        "d3d12ee325ca9b5ecf4c64ae3e173ad585380c257597a7d1b06d916aabf91fd2",
    ),
    (
        "Dr2/data/us/movie/movie_15.ivf",
        "dr2_data.wad",
        2425038988,
        10026756,
        "7416e3f49281e261db02148720796afeb26159993e680165babd6132ef7ddde5",
    ): (
        2435065744,
        409113,
        "654cbb56ec25ba27f025548c5610ceb88b0e80b213ca81d86b43beccfc27c357",
    ),
    (
        "Dr2/data/us/movie/movie_17.ivf",
        "dr2_data.wad",
        2435474857,
        6507137,
        "650e522fe02fce1bc2153eea3b75dcdb19fd5315dddc67d182caa7d351c0bdfa",
    ): (
        2441981994,
        262306,
        "a50a9c4a7b355dcf13c064249bb7f19db025f2085d31edbd0c9e32a5130c2d6e",
    ),
    (
        "Dr2/data/us/movie/movie_18.ivf",
        "dr2_data.wad",
        2442244300,
        6504114,
        "dd8b60fddf58384aa1fd5646a601574c9d277744a964535d7a70c673b68677c9",
    ): (
        2448748414,
        262306,
        "7943479dc750bdc4281c4648bdfbe369a075dad312c546a34ca9989902297f45",
    ),
    (
        "Dr2/data/us/movie/movie_19.ivf",
        "dr2_data.wad",
        2449010720,
        6520098,
        "1faae38d2e9b75afe023924a0536cee98cc9ea01eb03eb33d34a0f4e106a8635",
    ): (
        2455530818,
        262306,
        "1b3c32de14d43ebc7e37bc46155a511f82c1908f7a4aa1635310e01714f13a61",
    ),
    (
        "Dr2/data/us/movie/movie_20.ivf",
        "dr2_data.wad",
        2455793124,
        6574926,
        "186afa92b73c751a0db7420f1587edba65f0f1ebf6039d0aa8f5afe42036664a",
    ): (
        2462368050,
        262306,
        "4d21073d793d29bdc3c84403076dcb0e6884da4e169a3e96fe3f7e7535d2cbb2",
    ),
    (
        "Dr2/data/us/movie/movie_21.ivf",
        "dr2_data.wad",
        2462630356,
        6583890,
        "72c31fdbd507e8b2d2f27a4da5cb8b24617a2792f3806e7eff1daedaf5ba8f61",
    ): (
        2469214246,
        262306,
        "e34a480bc339e8d70f3774888dfacb087e4428ef23804b6076411475d42b4cee",
    ),
    (
        "Dr2/data/us/movie/movie_23.ivf",
        "dr2_data_us.wad",
        1236450479,
        43545070,
        "435ec391d4bf6e08e78bb8258c05d50bd519705b3acc479280b20cd20a1bcec1",
    ): (
        2469476552,
        1846308,
        "1b404879361abd66626ebc4dd1fe15f6a6ce43403963a074ca295db3af58b74b",
    ),
    (
        "Dr2/data/us/movie/movie_24.ivf",
        "dr2_data_us.wad",
        1279995549,
        35702944,
        "15acc428d3663011b6967b57f1dca9567d7a133f57df0f5c3312de7a46334467",
    ): (
        2471322860,
        1518264,
        "8843524c2c7c769c1abe7aa44ee7bf13e3483058527d76459ccdadd12a65dfad",
    ),
    (
        "Dr2/data/us/movie/movie_25.ivf",
        "dr2_data_us.wad",
        1315698493,
        25625448,
        "ccb4e0efc50a3e14e66837af90b2c91a1a583ba7968bc87c3177c955fe8fb38c",
    ): (
        2472841124,
        1133671,
        "31bd3717df6ab9f7970a1d4b1cac00d449aa617db30972fa60dddf2c5890d60b",
    ),
    (
        "Dr2/data/us/movie/movie_26.ivf",
        "dr2_data_us.wad",
        1341323941,
        39654047,
        "ce809332e0ac5f4a7b9e4f99aa02eede167fdcde35e0e7701864e20e7b7708c8",
    ): (
        2473974795,
        1643470,
        "73178d3b55a563502f01aebcf11bcc8bee583f694f214b00171c1db6352bb103",
    ),
    (
        "Dr2/data/us/movie/movie_27.ivf",
        "dr2_data_us.wad",
        1380977988,
        52239383,
        "3295b5d7b486bbcff6df7409f70c761d114af33929dce6f1b14b2249df19dedd",
    ): (
        2475618265,
        2254956,
        "f9c06a7e4b9384616a3849f8bc93333aff7847315a389586d956462606d9ab4b",
    ),
    (
        "Dr2/data/us/movie/movie_28.ivf",
        "dr2_data_us.wad",
        1433217371,
        29909935,
        "2f46d14708fadbfe700810b52fc05feb87cde17a0ac9b12695bc71225faba679",
    ): (
        2477873221,
        1291298,
        "2f7373b553ec5258442b9e6c3a79372bf1305c76fab140f318c1c81773a69619",
    ),
    (
        "Dr2/data/us/movie/movie_29.ivf",
        "dr2_data.wad",
        2479164519,
        4683577,
        "9b35918e571410f24571c32c51656e8430ed9270aaebce6d402307899984531b",
    ): (
        2483848096,
        224751,
        "8592d5f92465016e50626f0328a1759a814bd66e724da4df53b40d4dc2a0e7ff",
    ),
    (
        "Dr2/data/us/movie/movie_36.ivf",
        "dr2_data.wad",
        2484072847,
        10993198,
        "fbae69d467195ec7e944ebced5d110aba8adeea3a09952db94e29f2934063aa9",
    ): (
        2495066045,
        519195,
        "b610e0e464120c35169f73995a46525bf5361dd176990a1f2a2f3b3ce3da01dd",
    ),
    (
        "DrCommon/data/us/movie/movie_00.ivf",
        "dr2_data_us.wad",
        1486926067,
        41506341,
        "15dac7df925e6956814673a72f442f892dcd3e9acfb132bb22d3f1a2a8509891",
    ): (
        3145098642,
        1840511,
        "634d1a5b72c56714a32a50b7cc00763797fe17f0a5a47d041325f1e808f56096",
    ),
}


def bind(root, src, window):
    if not isinstance(window, MovieSlice):
        raise ValueError("Missing video window")
    key = (
        src["name"],
        src["original_path"].casefold(),
        window.offset,
        window.size,
        src["sha256"],
    )
    if key in PAIRS:
        bank, bank_size = "dr1_data.wad", 1793876965
        offset, size, digest = PAIRS[key]
    elif key in DR2_PAIRS:
        bank, bank_size = "dr2_data.wad", 3147789639
        offset, size, digest = DR2_PAIRS[key]
    else:
        raise ValueError("Unregistered IVF member")
    with open_readonly(root, bank, prevent_changes=True) as common:
        if os.fstat(common.fileno()).st_size != bank_size:
            raise ValueError("Wrong audio bank")
        companion = MovieSlice(common, offset, size).read()
    if len(companion) != size or sha256(companion).hexdigest() != digest:
        raise ValueError("Unverified audio companion")
    return window, companion, src["sha256"]


def convert(pair, target):
    # Every audited Ogg stream contains two signal channels followed by
    # two silent channels. Preserve the full picture when audio ends first.
    video, sound, checksum = pair
    exe = encoder()
    if not exe:
        raise OSError("Missing FFmpeg")
    with TemporaryDirectory(prefix="sn-ivf-") as work:
        clip = Path(work) / "clip.ivf"
        side = Path(work) / "pair.ogg"
        video.seek(0)
        verified = sha256()
        with clip.open("xb") as out:
            for block in iter(lambda: video.read(1024**2), b""):
                verified.update(block)
                out.write(block)
        if verified.hexdigest() != checksum:
            raise ValueError("Video bytes changed")
        side.write_bytes(sound)
        args = [
            exe,
            "-nostdin",
            "-v",
            "error",
            "-xerror",
            "-n",
            "-threads",
            "2",
            "-protocol_whitelist",
            "file",
            "-f",
            "ivf",
            "-i",
            str(clip),
            "-protocol_whitelist",
            "file",
            "-f",
            "ogg",
            "-i",
            str(side),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-map_metadata",
            "-1",
            "-map_chapters",
            "-1",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-threads",
            "4",
            "-crf",
            "22",
            "-pix_fmt",
            "yuv420p",
            "-fps_mode",
            "passthrough",
            "-af",
            "pan=stereo|c0=c0|c1=c1",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-movflags",
            "+faststart",
            "-fs",
            str(LIMIT),
            str(target),
        ]
        try:
            subprocess.run(
                args,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=180,
                check=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.SubprocessError as exc:
            raise OSError("IVF preview conversion failed") from exc
    if not 0 < target.stat().st_size < LIMIT:
        raise OSError("Invalid or truncated preview")
