# SPDX-License-Identifier: GPL-3.0-only
"""Stock-dependent installer transport for the optional No Sleep 1.10 recipe."""

from hashlib import sha256

from scriptneko.game_patches import nosleep_hdr_stock, nosleep_fixed_stock
from scriptneko.game_patches import delta, delta_shifted_xor, short_stock_delta
from scriptneko.game_patches.errors import PatchError


PROFILE = ('profile_nosleep_native_assets:en-native-paired-talk-v10', '1.10.0')
UI_PROFILE = ('profile_nosleep_english_ui:english-native-ui-and-paired-dialogue', '1.13.0')
TEXT = 'NoSleepForKanameDate_Data/StreamingAssets/Text/en/'
BUNDLES = 'NoSleepForKanameDate_Data/StreamingAssets/aa/StandaloneWindows64/'
SMALL_GRAPHIC = BUNDLES + '88a4d3a821574417ed273faf46e3a4aa.bundle'
LARGE_GRAPHIC = BUNDLES + '1563222f013fb2d5a0c33916a4344a53.bundle'
LARGE_MEMBER = 'class-28/path-p2525470050580838226.bc3.texture2d'
RESIZE_ALGORITHM = 'sn-short-resize-stock-xor-gzip-v1'
MAX_SHORT_TARGET = 4 * delta.BLOCK
MAX_LARGE_TARGET = 36 * 1024**2

TEXT_STOCK = {
    'A3_030_DatesCar': (3887, '30987cc24f16716ee680a8518263c9d46dff6ce30506214fbd151b13519a53ba'),
    'A3_080_SaitoAgt': (1445, '5d416a1ced1472c666bd64294b0eb78a7add83d937755e19564fe04dd2ffae35'),
    'A3_130_DatesCar': (3366, '8af49ac450ab0b2ee7c7733421d10935644d66de5847023adb72c3f4741944f5'),
    'A5_010_AStation': (8423, 'cd1a7ae332244f561d3d514a01521871495f6709995be13def40a717de7e6098'),
    'A5_080_DatesCar': (5639, 'ded860a3a52a1de38d1b34a41fa997a1b52ffcd7ce70d810b5aecbb5b32b9c84'),
    'A5_090_Bloom_Pk': (10237, 'f1782b08d6eba528cef25a29a05e46ead0008faa4750524e56fac0c30b5bd3b5'),
    'A6_030_BrahmanD': (5435, '7da34d4a402b5c55007edb053e643224f1024576c21e76d5fc24206c22473230'),
    'A6_040_MarbleBr': (5252, '494479ce371e412e2566982d7f743d716fbf7286f2210219a06de8a34c94bb69'),
    'A6_050_MaidCafe': (5014, '733d53cd12b3fa1ba02d144eed0122b856d1dd3a41a791766ebff3680cce84cc'),
    'E1_escape': (33062, '48acd2be0c277f913cc64cbdfc9a9cf135238ae592b6321cc77b71c06b21c777'),
    'E2_escape': (48205, 'f137427de43966ba9f77a00725e70faddd0ab0a42e82197692d639f62911ea51'),
    'E3_escape': (55304, '377361bd115650a91442b4296b0f83704715e0442030ee0eacf64242de778574'),
    'E4_escape': (37461, '1568a2383ddb9936d333eeed8886f634e1acd9f86ae20f223308423106fe1984'),
    'S1_somnium': (24737, 'd116eaa1efb62308d4d2e9a3a323985b9c3bd90930fa8cd41361b181e188100f'),
}
STOCK = {TEXT + name: evidence for name, evidence in TEXT_STOCK.items()} | {
    SMALL_GRAPHIC: (5640, '79f33eccd6a07d046d78b23f3cde23e5a4179a25d14041ec33fa574692fcc131'),
    LARGE_GRAPHIC: (33687165, 'c6a154024f5ca2fa115f108146c24aa0f92fe78f4e42eedf300b75f23bcdcbbc'),
}


UI_STOCK = STOCK | {TEXT + 'A1_010_AStation': (1477, '315c602119babbda2173b9bca7244562f08e17ac725e5ffcb803d718f4b044aa')}


LOCK_PROFILE = ('profile_nosleep_english_ui:english-mental-locks', '1.14.0')
LOCK_STOCK = UI_STOCK | {
    TEXT + 'A1_010_AStation': (1477, '315c602119babbda2173b9bca7244562f08e17ac725e5ffcb803d718f4b044aa'),
    TEXT + 'A1_010_AStation_Hanyou': (1293, '5eea01266a497460a59faf90b0ca0847932a532905bb1d5de62a2b25df10555e'),
    TEXT + 'A1_020_KoganeSt': (441, '2fbddd9f168e57c7dcda4bcd970de758f330ba137112f15ad4b127ead03c01fa'),
    TEXT + 'A1_031_EscapeE1': (1980, 'cad02b9280f8513a1f255fb2962295b568269c40e224616360f37c411c0df066'),
    TEXT + 'A1_032_EscapeE1': (1304, '71b2072f10eff1c760dbb27edc55e3d48d16dfe235431a877a994cf786d479f3'),
    TEXT + 'A2_010_DatesCar': (2810, 'c75cb6ea268ddb670fc7873f71f8c6c1bbb7c5f6071993ed231708038921aacd'),
    TEXT + 'A2_010_DatesCar_Hanyou': (1369, 'd60e8ce853ef4e61bd4f37acb8446b1096d33e2570305bf7a60eaf0bd07abf15'),
    TEXT + 'A2_020_KoganeSt': (1337, '88e0fa9b10694aa52264675668580e7fc122e6b7e8617a72440529cba849d2fa'),
    TEXT + 'A2_030_SaganLDK': (5549, '9b3b652f723b5506a95ddd3f25c2c30fab1fc5f3f67294f0200debe499736b4d'),
    TEXT + 'A2_030_SaganLDK_Hanyou': (2049, 'fc82bf648842db51a910a1b9b9bc0b1a4d8b321863b5b8da526772fa70cf0504'),
    TEXT + 'A2_040_LemLobby': (4620, '667f2cf7c86aeadeaf687c56b9581ce6bf671e224cd54e5b74827a972d8a3a78'),
    TEXT + 'A2_040_LemLobby_Hanyou': (2204, '7409eefb740496d978a1480e4e3075abf9cfad7cab0c5f48b40f944e95ac2491'),
    TEXT + 'A2_050_MaidCafe': (4645, 'a7df6cfd9421ceadc1a3c825d2816f97a69c5fb1da65b10857b8f9536bb14b25'),
    TEXT + 'A2_050_MaidCafe_Hanyou': (2212, '5e9361e0b57e749b5223b953c6d640a0ae72a2bb8b90c09973546358965d5d4c'),
    TEXT + 'A2_060_Syokudou': (3063, 'e6810a6b1c6a554bf96a06ca33a6974e6a4e69c3b21d55f14795ebad48d41e4a'),
    TEXT + 'A2_060_Syokudou_Hanyou': (2697, '2437c511fbe50d6e9529446938fea766eadb1846d4d305fe0b40aad498c5045c'),
    TEXT + 'A2_070_DatesCar': (2684, '06c89b153f2b8c6fc2901f424f87377bce329775dad9cdab1fd9fa527b05563c'),
    TEXT + 'A2_070_DatesCar_Hanyou': (553, 'c8c64ad574362b6c97dbe182a077d86c303325917895368f4b639f1b910cda29'),
    TEXT + 'A2_080_SoukoGai': (3330, '0b56b6724e33b7f59043a839f9850dfefde8c973394c4119a93601c4ea2a4ca6'),
    TEXT + 'A2_080_SoukoGai_Hanyou': (1358, 'c6ea2ae79d2f80051350677e3233a300facf646879922a3bf234f6a26c8d2fdf'),
    TEXT + 'A2_090_FreezeWH': (3135, 'fbcf40836a67c64b576e158843e81da50f514a4c15d8d17c6a7d1ab2963e6c8a'),
    TEXT + 'A2_090_FreezeWH_Hanyou': (822, 'd41c9897d122d611a614f032a26542826c5f658f969ccc484283c8488fa07255'),
    TEXT + 'A2_100_Psync_Rm': (4347, '6ba44d25c9f85329ee90afaa31618f7f65bfcc433bdf230c46b257d7c1b8f20c'),
    TEXT + 'A2_100_Psync_Rm_Hanyou': (1159, '4a082949464d2e30dd0f8257e0bbc6931f96e1f4bdccfbe36dd45d8612bea651'),
    TEXT + 'A2_110_Psync_Rm': (443, '7dc50f3c919f88c313fae835977a8f20dba25cbbc30e39cff4f1b4000b4d70f9'),
    TEXT + 'A2_130_Psync_Rm': (7501, 'a2281802cf35543411339e6877b381c381ab58e3cb9bc2a1fb1d6019de2d5f19'),
    TEXT + 'A2_130_Psync_Rm_Hanyou': (348, '3487e3b9db0b481ca216eebfd8ee4f324671638991f7f8fec253055c1a011a0b'),
    TEXT + 'A3_010_Psync_Rm': (4896, '4d63578aab58b622464ec4505d490fc951263e2fc574e6cedabacd3346f82622'),
    TEXT + 'A3_010_Psync_Rm_Hanyou': (348, '3487e3b9db0b481ca216eebfd8ee4f324671638991f7f8fec253055c1a011a0b'),
    TEXT + 'A3_020_Kumakura': (4100, '9ab5a7c9e2d329f0eea17033183a2763d5d15ab684f9f03fbb45675e16e50d14'),
    TEXT + 'A3_020_Kumakura_Hanyou': (2143, 'e858705701b5f955054523f0892f326365d21fd51b12cedc40d40c6c03e280f4'),
    TEXT + 'A3_030_DatesCar': (3887, '30987cc24f16716ee680a8518263c9d46dff6ce30506214fbd151b13519a53ba'),
    TEXT + 'A3_030_DatesCar_Hanyou': (341, 'acc0b070023833f1f01303ba8295b97ad92dc3f2d1870253c62c1d24e4e6b92f'),
    TEXT + 'A3_040_YoyagiPk': (4233, '06b5c0b39d2458023cb2b3974ae9779529a219c5b788f833e6dbd51a023a9113'),
    TEXT + 'A3_040_YoyagiPk_Hanyou': (675, '3e2bc7e9f2f3c836d05aeb6d7c2cfe9e56d80f3698d3fe53db35be920dc71e1d'),
    TEXT + 'A3_050_MarbleBr': (7389, 'ce9e45134cb19763ed3149002af4d4dcc9c2bd97633088fa324610f20625d864'),
    TEXT + 'A3_050_MarbleBr_Hanyou': (1796, 'df92702434ab6489cb4d5be3d8c937a08c248a5df70fe5f2d182a5a56a51796f'),
    TEXT + 'A3_060_Bloom_Pk': (3401, 'a244f65f46079bd6a885eb593ae62da656fd64d7308b14625272e76fe94f85e9'),
    TEXT + 'A3_060_Bloom_Pk_Hanyou': (1341, '79e7806b4b5c1fc10f55d0b9d194de4577a9b4a09b39e08de094cfc879309329'),
    TEXT + 'A3_070_HaiPlant': (1355, 'ec91896e4f440c26449dddc3592a3005d363736bb88b7bc48a418c2983f2d7ac'),
    TEXT + 'A3_070_HaiPlant_Hanyou': (510, '37a51e1d53fa80b3e2e4a81d2c2fb47c2f02eaec52e854ad823626f51323504d'),
    TEXT + 'A3_080_SaitoAgt': (1445, '5d416a1ced1472c666bd64294b0eb78a7add83d937755e19564fe04dd2ffae35'),
    TEXT + 'A3_080_SaitoAgt_Hanyou': (1274, 'bcb50c104ba7ca69406afccc4d4de8436e253991f2e4e9610483f462190c458f'),
    TEXT + 'A3_090_BossRoom': (3212, '4ec05c97e07ee0721d57b5209feb6e8c538897090d71fa49e1a2a483e6951ba2'),
    TEXT + 'A3_090_BossRoom_Hanyou': (7062, '808b2034487ea1de3c8a7243c5e9c5319d82466897813f1a3ff6c987c795ea96'),
    TEXT + 'A3_100_LemLobby': (3920, 'c7f176624b4f59fc64f653d1bb8544f59474cea294e1deaa400f2ed039ec7a7e'),
    TEXT + 'A3_100_LemLobby_Hanyou': (843, 'ced7d83229aa5e3b853e1948724ff57e3be2fd0ded9922d984e12462577807ad'),
    TEXT + 'A3_110_BrahmanD': (3719, 'ca437fef02c444ef899c07083a71750b66092f66836e828dfde942aede03faf3'),
    TEXT + 'A3_110_BrahmanD_Hanyou': (1391, '3770069aca710720c566a37f74e7755942b73d63d39f7b6dc87debb44e02abb5'),
    TEXT + 'A3_120_RfAmusPk': (2902, '96a5cb93244ca479a5accb787171aa75e549a6edd0bded114c512249abdb8626'),
    TEXT + 'A3_120_RfAmusPk_Hanyou': (1045, '941a16a4d6441f76b6c752fd5f230cfa349a12f0e8f1d47f4686fbc5ff129027'),
    TEXT + 'A3_130_DatesCar': (3366, '8af49ac450ab0b2ee7c7733421d10935644d66de5847023adb72c3f4741944f5'),
    TEXT + 'A3_130_DatesCar_Hanyou': (314, '2f3029cd9095cf85161e502555a333e1b17ae31f5eb62314db73d0764a129187'),
    TEXT + 'A3_140_Psync_Rm': (1680, 'd644b73cf00df5bbea3c42a755af7fc24b89c4cd5e191561c180465feb2daf68'),
    TEXT + 'A3_140_Psync_Rm_Hanyou': (329, 'ed4cd77dce98defa79f9671fdf62b03cd68afa72c309ce3b4c624cae400f4858'),
    TEXT + 'A3_150_Psync_Rm': (274, '2e8b1b4a321aa846474e241d70986a59c925d33863a94e50db0b99a546258a03'),
    TEXT + 'A3_170_Psync_Rm': (112, '4e1c9d7b95a76a31e52d56c406f74e703bf18f89a5051479509dfe50a0da2351'),
    TEXT + 'A3_180_Torisira': (6123, '9988ea52a1795f5a27c606ce54a4d71db0beed4510054b1ef5b2fdc3cab2dec3'),
    TEXT + 'A3_180_Torisira_Hanyou': (359, '545b12f0054b435e8b026264da64a051ccacc7d26a7abac6763c42f75526ff8e'),
    TEXT + 'A3_190_Psync_Rm': (1825, '24b8992632dfaa580d135dd112f72dcd1ae0682d31591afcfb21fef036833c33'),
    TEXT + 'A3_190_Psync_Rm_Hanyou': (329, 'ed4cd77dce98defa79f9671fdf62b03cd68afa72c309ce3b4c624cae400f4858'),
    TEXT + 'A3_200_DatesCar': (2020, '68d390fa1fc41cdbefee1120678be8d5102870bf24200bbfeff9034e946b1e8d'),
    TEXT + 'A3_200_DatesCar_Hanyou': (352, 'a4f9ba662eddfd063ed189afea3454c78bdee3f15659f72be3005f444a451547'),
    TEXT + 'A3_210_Date_LDK': (237, '478130bff72c177544aaed4c398a9048c2485bd453cba1657e97df36bffa230b'),
    TEXT + 'A4_010_Date_LDK': (5186, '06e7a710c3c3a5d2f4a9f51adcee2dc0df87ff1cb80632b158fac7cb21777e12'),
    TEXT + 'A4_010_Date_LDK_Hanyou': (1949, '97efcc6fb54a518ce77c33ec48b663ea7a51efa389073eaec0226d0d9ea4f114'),
    TEXT + 'A4_020_AStation': (2059, '4c01f98b1792642731ced94a041aca18531bccbcbe4472a92a708e597caaad26'),
    TEXT + 'A5_010_AStation': (8423, 'cd1a7ae332244f561d3d514a01521871495f6709995be13def40a717de7e6098'),
    TEXT + 'A5_010_AStation_Hanyou': (2223, '8c93cc0e0bcef773cdd6475f2a27722f4be88a9ad643471b3200b4157722445c'),
    TEXT + 'A5_020_JinjaMae': (2616, '69ee7e7aae2f439713d92ba700e24b27d708e87a5fd20d1a26ab7feedc1f7cb1'),
    TEXT + 'A5_030_Torisira': (2475, 'da11c1e01424ad44b28525cd7b3ae031f89dc0fa79c58b12d659bd380365d382'),
    TEXT + 'A5_030_Torisira_Hanyou': (177, 'd374e6d56ba5b531cb1bab910071eb4586cc56d32bf8773ad97f4865aaf1640f'),
    TEXT + 'A5_040_Psync_Rm': (2538, '895b7c1d0c15ef10ae011b908790bbbd5b873c03b0747b5123e56cd70adff783'),
    TEXT + 'A5_040_Psync_Rm_Hanyou': (110, '44b91d0f7c552cbff3942f36a3bd72f8a8e653ead5d0e70e3e334f8b2173a5b2'),
    TEXT + 'A5_050_Psync_Rm': (403, '48ca208c9d5ba32765337b3781c3648532be1c5b48d70642803533e0ad312cc6'),
    TEXT + 'A5_070_Psync_Rm': (7351, '67fafc948890ddf9b0f461e29093a8695457bf73451be9f15995362b4c8fe7b0'),
    TEXT + 'A5_070_Psync_Rm_Hanyou': (329, 'ed4cd77dce98defa79f9671fdf62b03cd68afa72c309ce3b4c624cae400f4858'),
    TEXT + 'A5_080_DatesCar': (5639, 'ded860a3a52a1de38d1b34a41fa997a1b52ffcd7ce70d810b5aecbb5b32b9c84'),
    TEXT + 'A5_080_DatesCar_Hanyou': (221, '027ec1dc17e2b9db02497a0ae8395e50623713748da15da2ee22ddd2fb238d92'),
    TEXT + 'A5_090_Bloom_Pk': (10237, 'f1782b08d6eba528cef25a29a05e46ead0008faa4750524e56fac0c30b5bd3b5'),
    TEXT + 'A5_090_Bloom_Pk_Hanyou': (570, '15e53021e550e80bddaef9e826e5bea4a8390aaf677efe2f6e61f79988deaf98'),
    TEXT + 'A6_010_BossRoom': (12772, '1b47e4d8995dcddb594124c4409dec9e35dd680d3ae9027c6426ea10b114342a'),
    TEXT + 'A6_010_BossRoom_Hanyou': (7017, 'b2b03d0fe9c7f9847198e40ec40c02d7cf93e3984f41b2515cee61089452711e'),
    TEXT + 'A6_020_Psync_Rm': (2366, '36848474804fc7fc72a74ee9b5207d5c7b7a16e9a675ee69d8af8ef6461927f3'),
    TEXT + 'A6_020_Psync_Rm_Hanyou': (977, 'af7c9b944e52b3370efd7d371d5e6b2d9f2a6344e3b2592e2e054cb16201ae4f'),
    TEXT + 'A6_030_BrahmanD': (5435, '7da34d4a402b5c55007edb053e643224f1024576c21e76d5fc24206c22473230'),
    TEXT + 'A6_030_BrahmanD_Hanyou': (1396, '8408c938935e10ff35f64c6d8ed453582323658a301389d9d0487d1c094cc7ac'),
    TEXT + 'A6_040_MarbleBr': (5252, '494479ce371e412e2566982d7f743d716fbf7286f2210219a06de8a34c94bb69'),
    TEXT + 'A6_040_MarbleBr_Hanyou': (1829, '4bf50b4c6cedf5854af311c61078ff27c6f2e9e50d329ce062abadc12f35ccc3'),
    TEXT + 'A6_050_MaidCafe': (5014, '733d53cd12b3fa1ba02d144eed0122b856d1dd3a41a791766ebff3680cce84cc'),
    TEXT + 'A6_050_MaidCafe_Hanyou': (2746, '611ea621a2e42c71bd30785abba65991c9ee4e8043d3023eeb986c99be9658e6'),
    TEXT + 'A6_060_LemLobby': (4333, '40fe2479a93970ed64d0b28c3c231829038658fb384d747773ba44da7c4fc0fe'),
    TEXT + 'A6_060_LemLobby_Hanyou': (1618, 'de17895f5c5ffcd5e218face54003ff86003bcdc5ac5fd51c86c85bf9ddaaae2'),
    TEXT + 'A6_070_Kumakura': (5029, '3a6a6510b2af887ed0e1ac3a045950fec406098f68b7d02811d67d7c7b5f17da'),
    TEXT + 'A6_070_Kumakura_Hanyou': (2073, '70e77d45044818d1d66cc5eb3731f326b8430fcf29aefd977651a00eb15260d4'),
    TEXT + 'A6_080_SaganLDK': (2226, '307e4f25eba9ce4cbd2e5f0a474466325dd178b7c5e0eac806f3cff293a68556'),
    TEXT + 'A6_080_SaganLDK_Hanyou': (2192, 'a28ce907efc96faf6a8c716aebf88f85e1b38ac536305c478e40154d373cdb4d'),
    TEXT + 'A6_090_DatesCar': (2599, '40cf65ed87d0e52660252a00452f90e745bcc4f417013d9598fc2f82e0c08376'),
    TEXT + 'A6_090_DatesCar_Hanyou': (960, '619625f245ce7b29ad393850fbae058e59697b35b11acf6d4adf4642af76fe26'),
    TEXT + 'A6_100_StudioDV': (2041, '0c8a82f7f85e89a668c9ae2c6848778b1158b713822556250dbf70b9502186f2'),
    TEXT + 'A6_100_StudioDV_Hanyou': (451, 'a779afaa509e2402b25216108c36cd38eedb826124252bcc41a1166f36b6a602'),
    TEXT + 'AAend_01': (2415, '3c777a543f53de9b732ed81d3b03588b54b2fb89f3e36c6482e2d94dafb54559'),
    TEXT + 'AAend_02': (3093, 'f1b765c2fde798aaf8ff2044994bbe5a6fee37463f657e8b0c18dbc0f3b69ec5'),
    TEXT + 'AAend_03': (2778, '9115c25fb68a9141c5f04ebdd0907f9a7d6ae23c9e254fad08792243db9e7fb4'),
    TEXT + 'AAend_04': (2628, '7492e4896f5a14482d0ce89052f44d1822a45cb0ce491623b542a1a3a2ef5366'),
    TEXT + 'AAend_05': (2997, '974d093c5e6713491d5ac7a2cdea3fff6ea16ecb077a8d72646dbd9c35575506'),
    TEXT + 'AAend_06': (3007, '350c897b6c4a3218158fdb9ca764ac8694905263fb9279c8a35cc67c1f3d78fb'),
    TEXT + 'AAend_06_B': (1809, '5db6ae31274940c7e1f3d9c35e32aed1ca165b28b8055b6996b7c439f4c7d658'),
    TEXT + 'AAend_07': (2607, 'ef0d512c904a5d805d3b1ff8e9c493c0fb346e704acdafc57afb6e017ba69e20'),
    TEXT + 'AAend_08': (2198, '45a28e397c22627a4c41be9f2855ad348231cfea7bbc2dbc115e197da74b9aa8'),
    TEXT + 'AAend_08_B': (1524, '3b8afab81b941a0ebac460d24cbb09db1cbb9c39920e45e98a868e61d192c704'),
    TEXT + 'AAend_09': (3519, 'f529993604136999a414ab2e879724ffd9339c341cc011e25b88604a5db825c2'),
    TEXT + 'AAend_10': (2300, '2bf60960030b63c7e5778ca069c563ed797c1a4551fbac0b804e4cb9dfbf37fe'),
    TEXT + 'E1_escape': (33062, '48acd2be0c277f913cc64cbdfc9a9cf135238ae592b6321cc77b71c06b21c777'),
    TEXT + 'E2_escape': (48205, 'f137427de43966ba9f77a00725e70faddd0ab0a42e82197692d639f62911ea51'),
    TEXT + 'E3_escape': (55304, '377361bd115650a91442b4296b0f83704715e0442030ee0eacf64242de778574'),
    TEXT + 'E4_escape': (37461, '1568a2383ddb9936d333eeed8886f634e1acd9f86ae20f223308423106fe1984'),
    TEXT + 'E4_escape_outa': (429, '428b8604b54ef7fa05f09d57a98807015d9c7d6ec9814242c503235e77eed643'),
    TEXT + 'PsyncA_Common': (110, 'dea7d697f6fed0ccd687622cf09ebb78cbef766cac36f3eaf5dfbd3ed614d877'),
    TEXT + 'S1_somnium': (24737, 'd116eaa1efb62308d4d2e9a3a323985b9c3bd90930fa8cd41361b181e188100f'),
    TEXT + 'S2_somnium': (27895, '48f0910aa8c7b8cb2aa43a1b4405d58d3d486a86ce1cc6739548e3da5347b588'),
    TEXT + 'S3_somnium': (31831, '7fff67caa0b8303ae992dc747cfed5630692ddc35f47c125ed4695ad39f620fb'),
    TEXT + 'novel_01': (10527, 'b057f58d1ffa8933eefce0d732ee77e1552d13e7787d50acbb0994530a39d219'),
    TEXT + 'novel_02': (10943, '740677d2de42fbe80324aefa108718545681f68770ed4fb9ce85da8f41c74edc'),
    TEXT + 'novel_03': (9394, '4e3674e2285aa2acae9260168cca4f0b1846e4de3c454acdb0d73b2ab3b3357a'),
    TEXT + 'novel_04': (10116, '67ff72554431f18927dac778c5214fd531344374b434ffaf01eb19c3f4133412'),
    TEXT + 'novel_05': (11390, '32071270319f857720f985595a25e6cc67134ad3c99a4eb756fa653816b89249'),
}


AUX_PROFILE = ('profile_nosleep_english_ui:english-auxiliary-labels', '1.15.0')
AUX_STOCK = LOCK_STOCK | {
    TEXT + 'ChapterId': (408, '01eab9d0b6d7c7eee01a342c30b2801411e6ede2e140ec236e11e0b208d0e9fc'),
    TEXT + 'CharacterId': (1055, '0e5ea06e312a16b78cf2de3d94eb609ef17c80f6a463f0ccd2e2e7f20555839c'),
    TEXT + 'DateId': (1337, '0192f0236b9de867ced98b9906476c893947b481ec16c90ee54e0138b7ded48d'),
    TEXT + 'LocationId': (560, 'f06f1943423a076ceebb2bc419507a20a465eb27a5848a114f0809b44abfc6a9'),
    TEXT + 'PsyncA_Announcement': (918, 'a39b7e38d016b05e7b8f886ba6c527c462ee463a995e5e96ec202734e4e762fd'),
    TEXT + 'PsyncA_ItemDetailId': (1726, 'aee02e6418fa6e177a1c5d2220945b5cdc14907dc58d220b7b79ad68879132b2'),
    TEXT + 'PsyncA_ItemId': (1109, 'e1da65300dc37287ef0a2a895b313184f15ced5978fbebcaa89cb3fa66f45fa3'),
    TEXT + 'PsyncA_NodeTable_1': (2939, 'ae786a39b59bdde39cad8a3905eef428201dd5f6135fa1847a066466bae83de9'),
    TEXT + 'PsyncA_NodeTable_2': (1545, 'ca612ccb2b58ef9dda00a965d2c0d5e4f459f1d1d61931185bd322d9ba7de21c'),
    TEXT + 'PsyncA_NodeTable_E4': (1824, '58a5e6778b341a53796bb80a3d76df71d96f89108c7a01b876bdc8dc2217b8f9'),
    TEXT + 'PsyncA_NodeTable_S1': (601, '3b45f8ed8c2a5718a5bd6ff302bdfd0be7940365674a2cce6366f235650b09ac'),
    TEXT + 'PsyncA_NodeTable_S2': (481, 'd77d9add49ce38cabca2b81a90280f13783dbcefa2b0f724d3643c5aa77551e7'),
    TEXT + 'PsyncA_NodeTable_S3': (314, 'a99770ceda39bb0c0ec84ea7c7ac7a13cc71b63b61e19a30f7c05b9fdacbd7eb'),
    TEXT + 'PsyncA_NodeTable_inv': (8026, '99c418e3a21421f45db38586d5cf9c17264cb770aaa7952b9e9f3ca8c7e7c0f1'),
    TEXT + 'PsyncA_QTEId': (526, '4827593b48f11e3f9ee279c4f3a4ba00b12daef5363d99312b2f185cae6fd3ab'),
    TEXT + 'PsyncA_TutorialId': (9608, '94f23000dce2db68e91467d2cab21aa15e2d8acbf20fbded8bf8138f44045ab9'),
    TEXT + 'PsyncA_mapID': (704, 'fb53e4e51b3671572b8eebd880666384169ebf01a5c0d17a6457ffe001dd2647'),
    TEXT + 'StaffrollText': (2452, 'bbd409905b565d21cda14548ed00118997f3f7fc1d89fdce8fda875010029019'),
    TEXT + 'SwitchVoice': (3087, 'd750a2517357248ea8040cde0a494dcf885ab8be21a433d009317e286bc528a9'),
    TEXT + 'SystemMessage': (7741, 'e621976979aea16b41e716867bddfabc804dfd52d8d4f3e96fa4a1e9b9548ed0'),
    TEXT + 'TitleId': (5631, '44a843f693b0c22890a9472b27b0bd11865db93fcf141b01c2960e9a06179f5a'),
    TEXT + 'Trivia': (8480, '7c9cdeee88044eee697e32942a72dc602f772c5202c03ef2c2abf091aa05aee0'),
    TEXT + 'bonusmenu_album_ID': (218, '151fd99a1df2e71268f6050a61a415a1ab39ff7b7fb00a3b9cd7105b65389871'),
    TEXT + 'bonusmenu_another_end_ID': (351, 'd287dcf8508f5db96a05a102b64d98248ec492e21b5bb7502eb369566825dfaf'),
    TEXT + 'bonusmenu_dance_ID': (50, '8ed322a7a0b8cd31b18b2f39dd6304bed6f2e94aaafaa8b05975d29223fdd767'),
    TEXT + 'bonusmenu_nobel_ID': (205, 'b78f27e8c2df083dc83fc6059782acc891e938cee6dd543486b92e6e405db20f'),
    TEXT + 'bonusmenu_top_ID': (554, '40c12c4463a9dca3f049d000ef9108af66f9132be29c0061ec41d81362e44167'),
    TEXT + 'evaluation_ID': (4709, '0d02b92f87d0fec05645f7535272da661494c7ab958708d6f6cd7b23c30e3682'),
    TEXT + 'file_common_ID': (477, 'cc0b278a112df3a2e50b4e74925da157ee4339e1a3b0fd4321217cff1f66e6ba'),
    TEXT + 'file_guide_ID': (6764, 'f5e2c2f3aaeb1fd29393f6e806f5df805c1039c50ce0414e19023fd862fbfe29'),
    TEXT + 'file_info_ID': (35590, '4db59af7aadb77d13d5a9555f2713ca325860b90142f544822733d6312d6c944'),
    TEXT + 'file_profile_ID': (8379, 'eabadc716c97fc7cb0ca134f8c24dbafd555dbb6a3f17723b105cbdf4d5f08da'),
    TEXT + 'file_trivia_ID': (8873, 'd2a2e9cfec3ffcca125e234b0c7ceba45a9c833f693fc03ea5c52577e01f9d0b'),
    TEXT + 'flowchart_ID': (8142, '52c0d035bb99ad94d238d20b3cb4756248b3484cd337f2663ae2573a0acf8ae8'),
    TEXT + 'optionmenu_options_ID': (2320, 'd7cec5009748d7a3df56a9f0925ab91b5c37e8e37b57024b6c5e581aa7da0bd2'),
    TEXT + 'optionmenu_top_ID': (698, '5be353e47e986ac05184e5bd995be71e70757b133c21ba44b8a71e1b9a453496'),
    TEXT + 'saveload_ID': (907, '6290f1eba6e4cf684c38693ffbb22df8fdbc66d3ed77fa87d50172e468b48f8c'),
}


LOCAL_STOCK = {
    ('profile_nosleep_english_ui:ja-auxiliary-labels', '1.16.0'): {
        SMALL_GRAPHIC: STOCK[SMALL_GRAPHIC],
        LARGE_GRAPHIC: STOCK[LARGE_GRAPHIC],
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A1_010_AStation': (1608, '200d04a89e6a36a274a793fa26e395b931c17b68af0046c87b68362177c0bcec'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A1_010_AStation_Hanyou': (1097, 'afa423fa688b8951ed2068bf854b19881e92a194ac3bd8f81164c230b615a551'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A1_020_KoganeSt': (536, '08681abd5cafc26dd5adb0aca95aba69587b2d8f82231bef153047f340644127'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A1_031_EscapeE1': (2172, '2e5879ef65fe775d4a3a04cdbc8ac72d514d7437884b61ac184e433fc3b6543d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A1_032_EscapeE1': (1515, '7826fcd0dee7b49f1eaa6a0c8f85dc6ddcdd48fed6fdc01bf8cae1ca92044466'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_010_DatesCar': (3168, '1d46c8ce4b2acb70fee8a2ebdff514df8a97d3302d355667ab2d6d422ec225fb'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_010_DatesCar_Hanyou': (1337, '9d0b2e17f430f16f4e4c728f0bb47596681d5ba1b4d979ff1e2e24fd85469ddb'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_020_KoganeSt': (1415, 'f77dbc619d4a0a516ae81c94c2a50ee1c740e5a46b678b075e718ab681b6726d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_030_SaganLDK': (6378, '82a8ae7421bf7c6d6a8470c69496af669438b52aa912be274c74435c3ccf4076'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_030_SaganLDK_Hanyou': (2189, '7d59e2689cd0fda1a4d9f01c1d7cb7cb0cf0e824ce347bf4bdc001c9b0522627'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_040_LemLobby': (5289, 'a21e369d86cc920a7f385e97353b01c86fc377a893bbc1180f11a1abf540c2dc'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_040_LemLobby_Hanyou': (2109, '0e29aac77d56aade1568d72531de76321fbeeea2dc06ffda28260e8732251f8d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_050_MaidCafe': (5308, '7ecafc4af247c03a436376f56559a78388fe1add93285fe563e7098f7a66bcc2'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_050_MaidCafe_Hanyou': (2318, '3a458a544204c63ffcccd4fa930abcd413a609ad49460fa0627ef3b7587e5ecf'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_060_Syokudou': (3333, '651ad9878f5ff2a84a6311d2abe327f9785623366aeea70026d448ad3b7554b3'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_060_Syokudou_Hanyou': (3044, 'd27e6f8a7b7970f336e912ec705a0749fafc874aa42d879350cbf5391bea1a9f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_070_DatesCar': (2857, '72d205bd3594894fedaad509cb54d5a6ad7fb946ac83680b37bd5307ba4c1c4f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_070_DatesCar_Hanyou': (521, '5d3c7bfd9e74aca05b5ee35caf1a5cf72b7bfd9d7221a3f27b4560cc37d7c061'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_080_SoukoGai': (3754, '17eb6f84c17aae8a6bfc17cae210dd7c9992167e3118b730ac3d7b981eb578e7'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_080_SoukoGai_Hanyou': (1591, '03dc52ba66cadcb109263d3b4e683f4632eab06ae017a378f0e8872307729104'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_090_FreezeWH': (3405, '58a32cae2f4b7421d910c86dfd4cfef119f1d4ade49726f1efdd89e544893700'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_090_FreezeWH_Hanyou': (870, '8f07affa93c47c8af3bc7cb0262ef2bb113400826347269a01d333acd27189f7'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_100_Psync_Rm': (5097, 'b2e72a3c631db8191d22361323542083b5e4f7a57c7c36673ce131f947f273c2'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_100_Psync_Rm_Hanyou': (1281, 'a4940ffe9fa9e90a391131cfe3f727a5e869011f46956d4c958694f405eb65b3'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_110_Psync_Rm': (560, '1844d35f84e8c92316f8c25f3af7aaf70780793c9999d0aaa486dc9b60995c3b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_130_Psync_Rm': (8707, 'a3b45da7d9c16e271f1ae10caf93d2c29616eb9c0d974611ec96fbc7f5abe04d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A2_130_Psync_Rm_Hanyou': (363, 'b748fbd8f6a8901cbfaefebf8383699362e76c3796750d832b77e63c9a80fe4a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_010_Psync_Rm': (5788, '9631b03ebfd27e481c11fbac64b8a25013759ec8cd8d81869ddc02848aa746e3'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_010_Psync_Rm_Hanyou': (363, 'b748fbd8f6a8901cbfaefebf8383699362e76c3796750d832b77e63c9a80fe4a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_020_Kumakura': (4570, '5a3b767d5c034a1e51392c54ffd75df305bdc4855d87a2aa8da31f1e6b8bd21a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_020_Kumakura_Hanyou': (2265, '5d3e292b9cc0a6f2758f810a151e5077ef5d4fd95e909744896921d6db5de2ad'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_030_DatesCar': (4179, 'd33a4010affe3216510ed0ddd27f83713014d232ad789d67f0ee96c946060996'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_030_DatesCar_Hanyou': (386, '10568e514ecd6ce67cb33288db587e72bb3785ac4e2307d26b19c18d5145f981'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_040_YoyagiPk': (5019, '9c175b8cc17c7952fca26c7fb63fd1822f5fccb79ef1709c3f7dc97bce34a377'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_040_YoyagiPk_Hanyou': (708, '1d729908d82380c4bc70cf0d8376f224a0f5c7833cd065bba7a161df97291860'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_050_MarbleBr': (8562, 'eb14610805cf54ded75c06f1e0df71282520ff84bab6f57b3956464378f35988'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_050_MarbleBr_Hanyou': (2044, '5eba721ee30b36918451d01d314e1cf04efd1d94d20dbfe3c9d8a84a42ecdca7'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_060_Bloom_Pk': (4091, '281a7f91f2acdeb2fcefe68d82c1cd53e4464b7753ac26ef399c5d955b598c86'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_060_Bloom_Pk_Hanyou': (1360, 'f518df893b45f78b7f0411f05b72e8d8d607af27fce4515fe2f4f6458a37743a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_070_HaiPlant': (1560, '712f4997fd41b46f8902f68e3078f2f2276f5c00d9e976308baed933a7956c2f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_070_HaiPlant_Hanyou': (554, '81ab58e2638ef044f99ece102ea80214a3ecc1db06c273d0be35260d3095bb10'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_080_SaitoAgt': (1729, 'f035b8479c89c3d55ce387a29c214c9e29d75dfe09dcc83ad1cf906c0e609e8a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_080_SaitoAgt_Hanyou': (1429, 'dbbe3c32e7129ee000a820f5235f2dbd96770bd984dff25a4e35e9c4f8d5e3de'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_090_BossRoom': (3840, '0bed617dbaf029bd4294a1433cc37a607376dac585adf742e51700817dee61a2'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_090_BossRoom_Hanyou': (8186, 'cf41c8502fc59e22ca5a52a3aa781a2f2ca3a70efe14c3760d0ed8a3c89cec70'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_100_LemLobby': (4794, '004d459419510cce74ae8ab1985888b9fa6d67888b262e3365c797b9c0b7419f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_100_LemLobby_Hanyou': (973, '6fc793a23356d7c3bc6e75b85e8e1bd4f75fca1db4896ea233fa8e53d94f5c30'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_110_BrahmanD': (4525, '78a7e7297b62f32e3915e0a0cd440769a192955515521ee0d8d40bec684b29ba'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_110_BrahmanD_Hanyou': (1576, '71e2a3ff521e919d768fa4a0732f7dddccda9dcb7afbdad1288a6e31d0afd404'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_120_RfAmusPk': (3772, 'fa7b6b8640bc0675a85d82a6b35019f8da1b8b199ba4e587ec706ef75136f5f0'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_120_RfAmusPk_Hanyou': (1176, 'e0f7cc4cdd2f9b3cc72aba6db1a36f478dd2f9d1c92893c16c85ebafc6b8a53d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_130_DatesCar': (4103, '2c5abeabce775856f46f83f84fa3b50837c5a678115bb9639e503d8dc65037c1'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_130_DatesCar_Hanyou': (334, '9be0653fc7ba388d2e915100cdc8f781d54d09e49af95ab65e3db1f78d706496'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_140_Psync_Rm': (1961, '470d3984ea790b5e3113b4dd72bb726259ede9ca33ad084c31b6f1b80380a930'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_140_Psync_Rm_Hanyou': (363, 'b748fbd8f6a8901cbfaefebf8383699362e76c3796750d832b77e63c9a80fe4a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_150_Psync_Rm': (333, '19fe23242fe9ddafb83fcf8824a928aad36ee4bea86f2e7be892dbd5610a6035'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_170_Psync_Rm': (139, '1a2d2a70abbd5acf0ce4457dcf3f4e4aeafe0d49bc2c3259fa2301a85def9ad6'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_180_Torisira': (6792, 'c13c8200cefb80bfba42907ad397fac7e221aee5f3360228917d77020492a529'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_180_Torisira_Hanyou': (381, 'd2d431904d0a4da99dbb9585a14163e46f07c7c5a4e901a8e08cdef7dad5e7ea'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_190_Psync_Rm': (2249, 'ea61ae71bf474e4984b377407b94ab88a65765e49b903a65b6df5c709ccfd80a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_190_Psync_Rm_Hanyou': (363, 'b748fbd8f6a8901cbfaefebf8383699362e76c3796750d832b77e63c9a80fe4a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_200_DatesCar': (2318, '2bb99d7ba1c257881e0b4b604a6a2446f91e13d86f62a2f828deb6291dc9547f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_200_DatesCar_Hanyou': (353, 'ee4d7ebb649908cce8f4ff8a131e85c00b29022cf23fb665dd7d95ab1a8cab95'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A3_210_Date_LDK': (259, 'ab578a15a0b65b1add044c970f8cc74e83d604c1b55848faa53218c64c7805d2'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A4_010_Date_LDK': (6305, 'e7b348c7a078caead9bed29f6d6897b62935ed2ef6d05bfa80d93467fe9558c5'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A4_010_Date_LDK_Hanyou': (2087, 'b3a6d574d26b1ea4b72cbc7fe433b46c60dfbf15ca1052f8e5fea52de05fb11e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A4_020_AStation': (2362, '94f0f152a4390e6b6e9b51f9a28ae16dbd5caa6ba3f121b3b19209d970ca2443'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A5_010_AStation': (9765, '3eb577f28cbbba0fbffb33ee2228358bfb49dcabd29b3ee558aed53b62fde245'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A5_010_AStation_Hanyou': (2125, '732053e5ebc3906bddf4ed7017425c2669e5ee6f729ad5b2d554351581afc28f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A5_020_JinjaMae': (2969, '1823ddd246bca9747431e01b28b75b58a079247a16903c62332fc14e9420609e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A5_030_Torisira': (3068, '765eaeb09380c58ee53cfb917733dbfaf9d8638dec9c1cb2a9d59a06d767c7d3'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A5_030_Torisira_Hanyou': (176, '6d7968d2a89fd398a2851465defc32b0419717aab6a192af852f73d420605a57'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A5_040_Psync_Rm': (3065, 'c34a0c7af9bc7146a63691aa9359ed149f70c390f498272cc625bf8a69ce4d07'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A5_040_Psync_Rm_Hanyou': (131, 'c88e6d419889c91164f7330effff463a20bdaaa107abce629d581dd64fa2f7f0'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A5_050_Psync_Rm': (546, '70ae9778c097d2b6a2162c6c492d9f84912ff9fc9719d66802514ea87dc23b11'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A5_070_Psync_Rm': (8464, '4a19562f3a0e6cea841f42f07292021a39c7c42325f94d1672c2d72fce74635b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A5_070_Psync_Rm_Hanyou': (363, 'b748fbd8f6a8901cbfaefebf8383699362e76c3796750d832b77e63c9a80fe4a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A5_080_DatesCar': (6517, '3478b9ce388694d75f3ad679eb3f9662d66616afd89568a4e6c0a8d0d0187b5e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A5_080_DatesCar_Hanyou': (252, '2b6004eea379c1d2e434a118e0872e80c9d1c8ca5b003cb65892a8774d6f2e01'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A5_090_Bloom_Pk': (11674, '4b0eebe3eb9f4f0518295bd39fb58c89ef4748222f1584d9ce6251b7990a3fb3'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A5_090_Bloom_Pk_Hanyou': (576, 'be8e3b0de008161179c11f1d0602e2a7b97864997d7fbe885d6ce309f9d2b136'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_010_BossRoom': (14038, '3ad3a3b917fc764866bdeeda8189b5cae2c133f3f61439ecf506e8e0d5590dd3'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_010_BossRoom_Hanyou': (7720, 'efe94a77f64124b2185e78fabbe6067a95ebea42d97f3b44bb1d9a57724c41b4'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_020_Psync_Rm': (2882, 'a43a1772b0f98b9908742750ac409ececd2a46fd63a58569c6d060dacee3149b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_020_Psync_Rm_Hanyou': (1149, 'd30658bb929fe3b8ba1cc7c44851aaaec1f55afbc8636b6f1628e7432796a143'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_030_BrahmanD': (6142, '8c97527f5d4b94f2a777c4184605fdb15a618bd174b9ee2f6acfc46c893a304d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_030_BrahmanD_Hanyou': (1585, 'f7e07a14386d6c68cfcf07eea964469a306c323b1a1165fa7615fa9fa135ae21'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_040_MarbleBr': (5753, '021e50a757d59a87c3f1745b86730c3744903c8a8383b57dd55d0b63de8f7b30'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_040_MarbleBr_Hanyou': (1990, '86d252565b7b25f765ed44ed22c5a5fed4bbd9eca512770e6cbdf9b8f062f2ae'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_050_MaidCafe': (5799, '942952dcb7b3156beac661d5e6db60eeecb342e48ed25c7afd9792a1081cbad3'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_050_MaidCafe_Hanyou': (3221, '85e8819f264162c7c85468cc5439eb582607ef2a8a37b7442d90489a2192262b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_060_LemLobby': (4949, '1c7b9e1cc6ca862e78e983dd689cddbb8979fb8847d6371e9d50f0e187ac4736'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_060_LemLobby_Hanyou': (1818, '9ad75da2142b757065c1d9a5e11455b90e9c8d43c3b45a8b62edc253acaaaa37'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_070_Kumakura': (5872, 'a1afb584c04c0ffeaea957555c903e1b7d42043c48cf68d46fa0c295ad015f2e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_070_Kumakura_Hanyou': (2177, '3c9b20577c716e7d69fb4738bc41c19da9a3cd3bf280614bd3b9cb889c3f9f54'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_080_SaganLDK': (2795, 'ee8f80ba5cf618076550155a0ba6d123784638bc444872fdf5a8082ec56c821f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_080_SaganLDK_Hanyou': (2466, '4becb5d6c51d411cf8480e430bb60cec92faac004f181b8b9e9002acc7299f3c'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_090_DatesCar': (2729, '5616c53d0384165e38eab599df75e8493b9a49a69ea5e6b12cef6f31a081c24f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_090_DatesCar_Hanyou': (1125, '96cb4fc47458c9cd70cd1d0cfcd38f34dec110b774eaa30818321b7431e190d5'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_100_StudioDV': (2420, '0566ee4abf93168dc9341e3cc011f49fad362e374cd66f5c1762ac94bb5d6643'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/A6_100_StudioDV_Hanyou': (500, '7bac34e695a7ebc1e28d1b41f484e6dae1350e42a46c2e0e2085ec3906871916'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/AAend_01': (2717, '71c10a4c38f81b61696866a962ed425e35a42621e625df9f204c306440d5a87e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/AAend_02': (3675, '6882ab783d698a9f2737f7b0cd20a9ea21cba3eb97b75e3fbc19e54398d512f6'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/AAend_03': (3188, '793b1f95bcf49b22ce37c8f7b08c7b0133cc73c295fffb95475289b95b454d7a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/AAend_04': (3072, '4221e8d0d8caf67729ab0a26265db9aa4b7e69885c213c0e01fa43a643b7e54e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/AAend_05': (3640, 'b2848fa04b2031b19d6f099410f67dc34a9a8f5e6bc1c67e75d04eb42f680318'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/AAend_06': (3453, 'e6a55da6eb4b685c268ee6a6c46d3b94b7f2dad7a96ad73f5240abbf6f7aaa41'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/AAend_06_B': (2066, 'a0801ba856e7496e59f3c869811373449622900e876ddc8b7454ed2af4b43914'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/AAend_07': (3004, 'b8e734e9b5348773c1ce1747e9ff516d5852efe13a06f04663f10075ae18f7da'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/AAend_08': (2427, '45e55ca289cbc653e00b32b80dc02427dc70fc716ee48dc8b9538a246551b97c'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/AAend_08_B': (1816, '7df583d8da1542b6e8831593e6e88abf5b54197016ed33b9b09c65c53f2f5c5c'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/AAend_09': (3909, 'f0580bed7b44df0e5be7b92d067b7c4f41d6ab7cc0beaeba95712f2698d733b0'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/AAend_10': (2751, 'c59a175536d26ea78b9c7f3b65b0c6968fa258183184f1d9f67fd4cb203b1915'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/ChapterId': (415, '0bcf862f26310df942780d5932a05a888db71f352e522b2512df8de103c0c694'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/CharacterId': (1286, '3d796c315d556b2837458864549cd1f7120864e821400a1d2fcf481d594180e4'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/DateId': (1359, '50bb4c1413c255a3bf4f2d4c2e589006f4f0945e4f97f98cea3adfac11d858e9'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/E1_escape': (38163, '75a0d905fb948ae3fdd2d886663696ff6a8476c82c5128039664007df53999b1'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/E2_escape': (55495, '133ee7d721d1806c02553e8d16bcce4e890a91b6473dc46e1c66565d23119768'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/E3_escape': (64776, 'ec6cf051b42e4efce75fb047b5df99433f2afe4b2911b2eea690fb80ddc128d4'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/E4_escape': (44220, '997a21d062a74f16e4472f3d84e88e2e2fcfe66f068f92a2a5e864d1ad17feee'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/E4_escape_outa': (453, '6500600ea51d807260813e72840db2d72391b5b5657993d5db61e1eba3fe0793'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/LocationId': (669, '6cd85db0fe67238d98f200be19d26135c7931f6fed75fb175ed1281a4f04f29e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/PsyncA_Announcement': (1100, 'b37031511e6905c61c9fe6cde25cc8730e2c9241d83f852c2fdcb90d61632cbc'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/PsyncA_Common': (119, 'e6f33484e898939290bfed8b8e7f27759d0b7315d56bb3f91c4495539ecd3ec7'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/PsyncA_ItemDetailId': (1836, 'dd35a02722475dff7b1f6f92dfb118d7f9b24ff08ad519facd90e68c83f5319f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/PsyncA_ItemId': (1281, 'c2ea71eaa80e2bad8fcb07061241da223606061c1deea67e2030136378e3952f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/PsyncA_NodeTable_1': (3208, '494ea4d02c22432e92625cd9d4fa5705131d1e5ecd822c57ab10dffb4170dbd1'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/PsyncA_NodeTable_2': (1737, 'f9067771ad63e76463ac88ebada548970bcdc49866a14f38536a8fdc0eeb8cd2'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/PsyncA_NodeTable_E4': (2113, '651634c8c1b37bf056e04c7dcee49ec66793283c59d5e16a1fb8c1f6d3987f9e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/PsyncA_NodeTable_S1': (693, 'b1ba6ac380f0d93e87b154b95a1340b97247dc44d079a3eab125796a9d688f1e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/PsyncA_NodeTable_S2': (603, 'fec063057890a33fcef5b9c26437a3cbb11ca09acd516aee032ca830241f3a10'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/PsyncA_NodeTable_S3': (372, 'd19cd43188c364e4833088a480f2fed9ab0a3d8b98882d81c2b648304883785c'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/PsyncA_NodeTable_inv': (9140, '90db65f5ee002e4b532c54732ee7bca3d6a0a756cc67f221a7aa4ea0c779959a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/PsyncA_QTEId': (602, 'ac3a480e59763aa8288c4dc6585fbaa6458fc5cb7810ef2b6cc6ebd118a4ae0c'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/PsyncA_TutorialId': (10650, '6d3c3fa3e62738b3a6520eaa9502b84940db5e2cd3db393a8b2d5a76382aee9a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/PsyncA_mapID': (810, '8f6226b53560df6111861571dfcb8ded8ad07d19caad5b5ad65ca01a20dfad38'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/S1_somnium': (28151, '9405076f0e571c80c7b5237a66dda03f14c617fe0daa34661185611ad2bcea8e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/S2_somnium': (30502, 'ff119b501ab0cd29588ae45502ea74d19b8bf9365fcd2eabfb2e7b73a92d6409'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/S3_somnium': (35498, '6005f72b724038dd417d7e5e814c28292380ca96176802d04ab89c065c48ef67'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/StaffrollText': (2523, '0fae284af17ed5e13263182c5a49e393424880e772c184d3628dc9930b2896cb'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/SwitchVoice': (3674, '87be0e38536479a4bedde58cd0c959b257bfc681ab911dd7ba44fd7594f812e6'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/SystemMessage': (8614, '85934908d220ce52bb48778cb1917fd989726b00fe7aef5dcc11bee58f5fea23'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/TitleId': (6232, 'a5cb527007da4e39b4f184ae78c29994090c87a3eab824c3f88fd6c38b711a67'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/Trivia': (9893, 'fc57ff47cfc239c65492e770cd40cdc81b1ee8b741d6625aa2f77fe6b11961c0'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/bonusmenu_album_ID': (233, '2be3774018decce4442b5762feac1315d271776afb1db4c8ba0a052d9df2fb01'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/bonusmenu_another_end_ID': (333, '7df94dfc8bd478808025675a0b2919476139ece22be8bc40b5186ec4954dbcb3'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/bonusmenu_dance_ID': (89, '9e1403dabaf1a9247b8a9c2ce51a4405119f790d46ab92dae6006a9c09dedb2a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/bonusmenu_nobel_ID': (219, 'de902c25192b4ccd369f88dc1f445a23fc3b5213a1d15965d1d88e27b0e90738'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/bonusmenu_top_ID': (641, '506469453cccd0a72a3c6549d4f926b2eb4a87fa37b1ad4147abe1bc13cf56fb'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/evaluation_ID': (5243, '9f5eee869fc4b58d52f8142f0d6f30be018e32daf9b5faf6ddb9f71f635c5a52'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/file_common_ID': (549, '3b864f6b7ce6b8cda4370d5e51aa0afb5fb3e48492722b2dd52b1d37b158b126'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/file_guide_ID': (7526, 'd62fc1468ea1cc65625d5af223cb0e8099fa22e1de2fda75a926539251565db4'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/file_info_ID': (39626, '9a05394bfea1cf4f44633b0ba4e667b838f6748e9c3ddb6a85df4d4482dfe3b2'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/file_profile_ID': (9664, 'f8fa582dfc3e694c030429fad6a9ef6306ec60ba75615a0ca1ac09302846555a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/file_trivia_ID': (10428, '2df86aa4e859d27c70d5c52077cbe4f201f3dbc87f6bc021547e4d4d4f091c6f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/flowchart_ID': (9223, '7f748b0ef2e936eeae1fd292cf3cfd01d4a2ac0145acbb77aa2bf4d8101fca39'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/novel_01': (12077, 'bc845ec447f4ae77fb111d806bfe252bdf22e096b192e2c377cb9a615df265b8'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/novel_02': (12418, '18d9c3424d764d21fdbd4d54b2b9f5b3c3900a4f87c7e9c65b85f62f8b831f4d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/novel_03': (11189, '8ae6256b344c500c25f9cc8933f804d55108c881400a788363ca158ecd041220'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/novel_04': (11856, 'f2b84eef06cb9865d60b4af769f75cf5edd73deac914677c4873d7bce900fd30'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/novel_05': (13258, '8d16895b54dd9a285c608206402bad631707d9477687476487e90d5ad9a8f674'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/optionmenu_options_ID': (2735, 'cad4e7b369e60794b5bb993ef6d9f6356c175bf23f3af82b942e21ae65e19c83'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/optionmenu_top_ID': (795, '5288e39b70dd2b04533533ed531c1cbf7b9d2b942f52376bc826e76ddb51d0da'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/saveload_ID': (1121, '1bba5b05f91d1f30474498ca868ce2831af61f1b5e8602f65766937717dba9ca'),
    },
    ('profile_nosleep_english_ui:zh-cn-auxiliary-labels', '1.16.0'): {
        SMALL_GRAPHIC: STOCK[SMALL_GRAPHIC],
        LARGE_GRAPHIC: STOCK[LARGE_GRAPHIC],
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A1_010_AStation': (1585, '265d75d0ce0dd27a92f468098d6f13a5cf4d5cd1a717edf7a1c62ad80cba7a30'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A1_010_AStation_Hanyou': (1122, '4a52f3464a52e51113909a852ab7f41a3c32690db1c58cc4b2b48e63860b4d4e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A1_020_KoganeSt': (539, '48e867db06c9e0d06496724bb9128e0a780ad03eddc28d4a1500a2e9c04dd7fa'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A1_031_EscapeE1': (2095, '3b2dcffd88a5ecfd89d60da7cb323bcf8cdef03054f5e233561ae7cf69f8356d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A1_032_EscapeE1': (1456, 'cf468ebffa2e4214cebee31d3b8d05f0eb3b35ed965cc59da4596b14fb209026'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_010_DatesCar': (2723, '44eff05f10c89f842fd7e802598705ac961ad0300a513464c64b20d3a7f2b140'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_010_DatesCar_Hanyou': (1113, '7488932df5170c28a6c29766559e88208374b417f14e3daa0af1ef7877b55a33'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_020_KoganeSt': (1223, '850ecd5c83bc19fbb71de3a25758b0970d7e5f784500782f61f0ed5e7a0877bc'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_030_SaganLDK': (5530, 'bf9f88ea92026017168844b20d8b5a1ce8d1720d6864367aa1f0b4f4537b2000'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_030_SaganLDK_Hanyou': (1979, 'cb220ddc282e044c84664d3ef5218c4a4536e3d69704d4ac0ead3520215df6c8'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_040_LemLobby': (4442, 'a2d24d98d49d7419a21a5b3178da132a49131c9ca3571dffda7f20c93a349f5d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_040_LemLobby_Hanyou': (1892, '467ee5984611d7378cff12b31223d7fa47e56bfb0d36aa6497d6b1c5ccb52017'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_050_MaidCafe': (4572, '7e83d6b919107711ecaba6fcc008af2cb69b45e46671b70b9e25eaaa5f9fa505'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_050_MaidCafe_Hanyou': (2065, 'c4a5c8cdf0a5280ac72f279880704983996a6c179a52f5a06e80197c2a70e1b1'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_060_Syokudou': (2895, 'cb0eaacff5272f11f1e25ba976ce52ebca6d7276d7b95255289f543dacc0ef5d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_060_Syokudou_Hanyou': (2646, '5164abb96df59ecd40f8ba1dbf6c43f53e5e306047e63d7691df23708ffe6f20'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_070_DatesCar': (2411, '6828e5687de7435221ba3f0bfa8eabb6d5852a6daea6ae56b975c271c1746bd3'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_070_DatesCar_Hanyou': (441, '3ced097f33e8534e613ac4b63791a0523ae4dd415059529c8f114893e0132d40'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_080_SoukoGai': (3432, 'ba664525326c1e5e49676188b9c200402f99ffdcdf034ec344eb2fe027524401'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_080_SoukoGai_Hanyou': (1366, '04faf7791676e0fb6e1b9a051c2009455002ac26a1a3ef334ceaa935ea1d52b5'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_090_FreezeWH': (2911, '53a7363f8bfda2f620f36292390afccb332a08b58157cd36f7ba99097537e50c'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_090_FreezeWH_Hanyou': (801, 'cca13ae01133bad1a43fe0e01ad7b1f5b3d6fd57f9deff79d7ddce5ce7c60ff3'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_100_Psync_Rm': (4326, '8e548c677af923e128f807108cc859b2ca711ee553645dd4f24f2d89583d5375'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_100_Psync_Rm_Hanyou': (1177, '4420057bbbfad01cc2f3c1b6812f65d2ea50e5f0923a22049454b68894b4179b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_110_Psync_Rm': (477, 'a7624fa9a6b90d07eb8e0a27bed6a5c98a2147a641fc00c40e02318ddb47b3b3'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_130_Psync_Rm': (7603, 'd672d1e1bb06ff237e156a3c3643f594f6ecb757c85636c52f8a2f79cd9134b0'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A2_130_Psync_Rm_Hanyou': (334, '3c774e48305d16e3c1e711160829939883639bec692ed700e2947e12daf89dd7'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_010_Psync_Rm': (5532, 'f01b6c51137589d897ea35ffb4e2c4a7ba2a882cada50d75a441ddfc307a2027'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_010_Psync_Rm_Hanyou': (334, '3c774e48305d16e3c1e711160829939883639bec692ed700e2947e12daf89dd7'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_020_Kumakura': (4253, '24420b56671cfb7f7d5ac728ac4c842b539c35dbe09b15e77c5aa1b2bdd11342'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_020_Kumakura_Hanyou': (2038, '520faee44a5cda90c3520df2194ba7873a6f461a950772a99aeb909c11d7d510'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_030_DatesCar': (4055, '44196dc32f522815580158d2e401746db2c4b3cff7408221a5f3d5fde2f6c7eb'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_030_DatesCar_Hanyou': (318, 'fce202cd352128ed574e45a6712227c6e40899eee9ed1339d5786953bcf6e8c4'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_040_YoyagiPk': (4815, '82bc47aa2dce5b0bc203a22a1900a2d622b0f0a880176bc2bc0a47241d83651c'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_040_YoyagiPk_Hanyou': (722, '12c0e80009bbcf0ccaffe13d4c873e7532ae50f0c7773a38df94e4ac926c73d1'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_050_MarbleBr': (8311, 'a398893e5b1c8119b20b887a568a467cba1d31ef36b6468f1cd488490d0a48e5'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_050_MarbleBr_Hanyou': (1991, '8bb6e84af9ef5fa93269b04123a5daf851ffb135178dbbf22339f2d01e71d2ba'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_060_Bloom_Pk': (3927, 'edd311e4e9b998a9381be1fd45cc2a7c6879a752c045834a5028571f6b400ee2'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_060_Bloom_Pk_Hanyou': (1379, 'f610c7b9513a568a1405abf2998012d47972cf4739790e41cc5724e1a5ed2ae9'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_070_HaiPlant': (1433, 'acc58e3dc7c43f39812380ce3746be629675e973ebb6b92e607f7161e390f587'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_070_HaiPlant_Hanyou': (521, 'b8bedb4aa96db62bde89edcd2618c76483d435fa70d0c0c93e54ec1c38e55dd9'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_080_SaitoAgt': (1583, '843b7978ac237d47d2168b4ceaca03b7def8d66674d796af372242574e412377'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_080_SaitoAgt_Hanyou': (1387, '3f9df6d472d23cd2f98e632da6f4a39425d225ea423a387f656dbd7d2bd9768e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_090_BossRoom': (3591, '873d2ccd9ab110202aae1b5f6cd6b7272269e7c9be7a668078bc04962a27fdd2'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_090_BossRoom_Hanyou': (7500, '5720448541c649e866fc7160bda98494bfe402fc852c2dbfff7a81a7e92066b0'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_100_LemLobby': (4650, 'e8b70c551b2ab58d7fb2c2b30b239f6018e1d79355d7ebe9ae16b0dfc42772f9'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_100_LemLobby_Hanyou': (835, 'a384e33f364c262f0ad3e6dc2af369cfd8055ebc92abf2898cab7bbb59aa7a88'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_110_BrahmanD': (4145, 'a4afca6691d0346c63481645318327da5bfd8732aa436f974d463f91591e03ec'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_110_BrahmanD_Hanyou': (1482, '9c3851b8b95c044cc967920ae7d228a09dd0c733e92d06803d9692d5bd85f686'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_120_RfAmusPk': (3369, 'ff58bac505c7779bff34a81b09c2bc588acd6e62d02a5c0c46e9db419eff0628'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_120_RfAmusPk_Hanyou': (1187, 'd17f7e4ab856bd9bd0833f361917cc95ab311671aeeb1569b8d6f3ff01828439'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_130_DatesCar': (3708, 'dfb7f4e2463f09358a08ecaf6fa476bcc135e0f0293d066d895f18e8c4ae315a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_130_DatesCar_Hanyou': (254, 'f941824619ccbf85f4fb8748355dcebc9758becfef4a5b01d1f0b29430d9e456'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_140_Psync_Rm': (1819, '96abddbfb0f698fdc1b37767d81038515bc68fdd183803b3c42d9fa6da76047e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_140_Psync_Rm_Hanyou': (334, '3c774e48305d16e3c1e711160829939883639bec692ed700e2947e12daf89dd7'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_150_Psync_Rm': (317, 'bf9017bf35c94f458d824d1d96f6581b75d3f814363071bf89e03dcb82cc0f68'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_170_Psync_Rm': (123, 'e4a6f0dbc6f26cd34dc8f5ce5ae3f4a831b7eef6404fe6a3f819256e0b76b09a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_180_Torisira': (6549, '36a2c65cce7cc491f2d22949e2d85cdadda703d6b1a7bb4cd507443047aa3e7e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_180_Torisira_Hanyou': (366, '63b5e88f199abcaa42c4f0669008d0cadf6c9ade8815d4f172b2774a40b5dae2'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_190_Psync_Rm': (2116, 'c6ac82958890be439a3aaee8ebe0292e9c493ad92bda7caa7bc5af54531fe416'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_190_Psync_Rm_Hanyou': (334, '3c774e48305d16e3c1e711160829939883639bec692ed700e2947e12daf89dd7'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_200_DatesCar': (2307, '9c981c1ea8f70b7aa95cc4551d31ebb16948db40597e91693e4edc85054e548d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_200_DatesCar_Hanyou': (286, '170d5cb91b35ff739962ba362e74c65c1d0083478e719fae21c21596802382a8'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A3_210_Date_LDK': (283, 'dc277eed62438cc331e5d75ad01793474472c008f1c5869c5a7e0905f1300e5e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A4_010_Date_LDK': (5524, 'c6327434a3520485e51fae5385296aa940243d75b287e51e8023a33f8528e547'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A4_010_Date_LDK_Hanyou': (1847, '76838c42a621589098f43ce08cce0cc1c45f98d42bf4d2d128fd1b20667ae0a1'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A4_020_AStation': (2203, 'd06f858cbe4d85a879ac691ff82ee8c30564b8032ef206a0d610cee13e28834a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A5_010_AStation': (8718, '03cb3a42acd7dfd0ea88add484955b7ae0f8cf26792400fd1baa8c6de70e9370'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A5_010_AStation_Hanyou': (1999, '32e9b9ae34e2a51f964bbbcc2e0bc26126b57e785462f93dd043dc7d8362cfe4'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A5_020_JinjaMae': (2596, '73f3bca86fad2eb76e351727cb94069c0f522a6af7ad8ded6000f24bc745ef09'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A5_030_Torisira': (2472, '19d4654229116ea30215737783a16fb1ce998877755af78d711d7648bfad9e87'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A5_030_Torisira_Hanyou': (195, '437bf539b08a4dec0b43481a2b000b6533995a9ecfc257ecc0ac4834f9f91e61'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A5_040_Psync_Rm': (2572, 'e73eeb3fb6c118f06313e9f1395c9302d701dcec53ef61fc3951866651d49e1c'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A5_040_Psync_Rm_Hanyou': (123, '6cb8f13c280eaea22c2cada3c07fa7c929e0fb30b89278ef8e85bd574aad5876'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A5_050_Psync_Rm': (470, 'bb6b657ef54c563fd7d7d705c70c129dbaa62690c2a058daf2ba39fbfefed7ce'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A5_070_Psync_Rm': (7293, '89bcdb5902aaeccc06f51f830e80b0c87667ffae4961fd27768b0ee921db84a6'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A5_070_Psync_Rm_Hanyou': (334, '3c774e48305d16e3c1e711160829939883639bec692ed700e2947e12daf89dd7'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A5_080_DatesCar': (5629, 'f715544658286ab63f2270886abb4afa378832f6a61bc94f9930a6a9de2ee447'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A5_080_DatesCar_Hanyou': (182, '08298150314aa3897b39cf6c3f035bcd1f410c37bfdcf34be563faba73bfb147'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A5_090_Bloom_Pk': (10512, 'a5dd61a7c2389de6eaf630571625d883543e80494a2a3bc6ebef98ac49bde03b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A5_090_Bloom_Pk_Hanyou': (570, 'dd276d99f2e5bb1b8b3bcf638b306ba740c7b3fac647354ba70724775d164765'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_010_BossRoom': (12552, 'a679e2b3866881c3bff252db426c57bfd0828aabfe648173b3da515107244dc5'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_010_BossRoom_Hanyou': (6759, '75f7d53b72c14e79ac63945df6421bc66aacd008291fd97f5f8bbdc951e1a08a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_020_Psync_Rm': (2375, '502eea5584671382382b8e52bcd490b148ba6390e0a93af090be7f0f1cff35a1'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_020_Psync_Rm_Hanyou': (1022, '726c5e7282833661b7963fefe84860c53675c939a57a75dfee1b3b6a6e9c1172'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_030_BrahmanD': (5309, '0ef486ba32d71d9ac5e216aed56a9aac6eb2d393123f4848dd0a9ab538b939a5'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_030_BrahmanD_Hanyou': (1392, '6da568ad3e89f3d953008bb950620d0cf869a3cbb30b3b5a6d7748df97accecd'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_040_MarbleBr': (5164, '948bc3c33829c3bc33b4e22545070e2f652eca22a4d98150a50dff9442cc51f6'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_040_MarbleBr_Hanyou': (1754, 'bc637e6b852084714c2027f9bff33797dd10e91ea11b10dad0aeb1da3d2be723'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_050_MaidCafe': (5047, '6b3cfe18ae057b0d9808dc9c7883fa793df71d6ee115af73077e4c361fc47276'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_050_MaidCafe_Hanyou': (2642, 'c6eaef42d060decb3fd7228643b1b9585417708661af68a84e2c3a7aedcb0f7b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_060_LemLobby': (4387, '277c6204c37e3a23a80e189de7ee3f36b9fac2b8b3b14cfd0a47df507143c474'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_060_LemLobby_Hanyou': (1606, '3d2ea1bb0f7b2af82b1302d8e1dd6f16f8e453bdc4881bb88b0042956a106e8b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_070_Kumakura': (5167, '4711b2d9a5560feeb5c0479b77a33dd54f88104d18033db452e3c391b53a265d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_070_Kumakura_Hanyou': (1889, '38e70ce6853e816eba1f6d005b62922393fe24888ac8999deca8741b57a584ca'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_080_SaganLDK': (2318, '295062fb523c9f2cd0490d87817116edd7798c920b603a15d1c37b5298a3ebed'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_080_SaganLDK_Hanyou': (2183, '2363860ede03d3bd76be140dc4d0b58d9c5736e7357f9448e44763b7f55d5266'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_090_DatesCar': (2363, 'e6a97e99d29e380b17c392f8e587de67dc7e2609555d962bef65237e052b339b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_090_DatesCar_Hanyou': (1034, '6f621aa1635348e1a6e4d74aaa1be12b4a0d04723d3d2633aaf27035834fdf5e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_100_StudioDV': (2130, '212c1975409fd0629cef8c7727a5207c0a911928600f140c9b409eb64ece3d25'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/A6_100_StudioDV_Hanyou': (509, '627a8e0b13f151a9a4ce0cb1c9694bab5fb9c82f3ab1d583e41000a2ae7b2d6c'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/AAend_01': (2725, 'f302410ce29fdea93ac361b2fa949bc99477804d4497487657cf9a364f79ae52'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/AAend_02': (3613, '65539c11fc0a4617eb1b0a06b1a6e5c26e1fe4258beb86871b98a90e2350917c'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/AAend_03': (3157, '3191cb4d852881322d57fe9098d1586ff547afdf098df85c852d0ae2c708417c'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/AAend_04': (3085, '1c6a06c975a33a4e818c68a4a73eecfd28bedfee20648324a46fd8563df64b5c'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/AAend_05': (3647, '655720c01faf0fb66dd0fc9368229b62925ef5330b96ffd37db555de262f811e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/AAend_06': (3484, '3670fb5a98d6532efa58a264478c726bcbfcc633c9bd3ed905df2aeb44c3033a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/AAend_06_B': (2077, 'fca88982d0170228fa8c28a62f6c720b50caf4db83a6c13264ac8ae69768300b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/AAend_07': (3135, '99e26164f57e951d7bbda4bbbf6210dd5fae9d998678430ce43acbc46a571117'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/AAend_08': (2507, '28095f02606c89c0788c751e3f43e347ddf2265e145677e6492d41f30048d740'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/AAend_08_B': (1730, 'a98200802914d75e6329f6d311ed238857d841c4bd8f940e686407e70cd6bbde'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/AAend_09': (3735, '48a3257ceba66280c54df09a1d4f265a741a3bc1fc744fa4ff2522d7221f9847'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/AAend_10': (2649, '221b8ea4a39e44fafe810a9fc68fd6de76363d5998657f4c75d998240587d9a0'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/ChapterId': (416, 'e10c9e1500fd0322ffcee904ace95081d352fcc8b5c4e0700c375f147420f826'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/CharacterId': (1228, 'e8910164bce5f386835a7857c9dbb81c6f0e9224cc59e412a1a3d2558e6d1b4d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/DateId': (1377, '9166abdabe87daed611102eb0c904f8ce37be7abe4ff9d3f2bd9ba60aa8489a0'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/E1_escape': (33474, 'f4045fecb516ad4baa44dac3a132f77ff2f599efabe4363ff67a6408d1132fbe'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/E2_escape': (47363, '238253ba4ddc5e653095e77078772e143d7e4551f10ffcf8957f31eae82f59b1'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/E3_escape': (54233, '1d4878b1f458f4e36cd4362a05f6d1cd7d9b838c78f6976476a2c1c380055772'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/E4_escape': (37545, '8aa32e6d00450037187b066f716f57cf9e73c39534fa24785dd937df823f8054'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/E4_escape_outa': (436, 'a66ec4162ed79c69ee5fded08c6dc6b6ac468b47c282c3c847a2db4deba7fc5a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/LocationId': (620, 'f24f9b71f25b8a45194472848b8c7d82d2744eb8274b92c6cf423e79fd3b4e0b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/PsyncA_Announcement': (991, 'fa2055ab922d0bdf3de2e2b3bbd347ac76f1b186859bdcf80a37865815c67db5'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/PsyncA_Common': (93, 'f07ae3b4beb1e77e056b3a225afbff4b4abf1ba31935c4108802587837c50fb5'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/PsyncA_ItemDetailId': (1625, '2461457ccbe12a099290264701e41a06532c0a0d95015d48b9351bb94fff73ab'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/PsyncA_ItemId': (1118, '3cc44a9711102a76c70a156280aa1419994986462aba69c011689b40f9da25c5'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/PsyncA_NodeTable_1': (2975, '6c9f38e710f7fd5bbb30a3be7432fec26b22769511bef703cfc0d30490e064fa'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/PsyncA_NodeTable_2': (1504, 'e585fb14d3e6ea63eecb8eb39d3a5278316cf32bf428ba41eda63db124fded70'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/PsyncA_NodeTable_E4': (1899, 'ecc7a253b5ba225fba66cf43ee7d26451355de74280cc2e0535ae41387242471'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/PsyncA_NodeTable_S1': (634, 'f19deae8f04baf01a457fc814a0a5c2c2a68749cc816ff7a3b27ba7528052922'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/PsyncA_NodeTable_S2': (517, 'd8d821092c3282d8a9e9e7f816a1bd158535f048e26bd0cbfabf26aede8d1435'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/PsyncA_NodeTable_S3': (348, '769c44c7a6f91f659ab3087c01aba12ea36a10a8b519f349c389dec5ef7db206'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/PsyncA_NodeTable_inv': (8099, 'a9a76fbcf88d4fdb42c877fa26ae09299ba2428f29bc5e55b13afeb6cf0137e9'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/PsyncA_QTEId': (514, '5c0eaa5cbde4ece4fc4d618f83922e8924b8b26d4065eefcfd9a146fd1179b36'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/PsyncA_TutorialId': (9603, 'a88baffa588df6672ecbfbd9dd4bde2baf9fda11290df52ab17b275f4b922f8d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/PsyncA_mapID': (763, '7641790e136742f6b11ba3a76efdbb1d2817368742dde31ee05397d90fb5fd2e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/S1_somnium': (26340, 'abf79f8ae83c5e46fe65ef5120ce8941e8527208aec0ad82a3d8f09be6a408ab'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/S2_somnium': (29582, '774dadbd3166fe1753ba56fe5023558294f809b5419d5979efa0ff12fbd2267d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/S3_somnium': (31575, 'da6f59fbd591dd8482622c98f63d1339493ee9da4a74e52e44dd632e0c87dec7'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/StaffrollText': (2347, '4eae247dfed397956c2c87212461c8acd132f77c13a177d32818449c18f5f6bf'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/SwitchVoice': (3711, 'd4830c6f6d49f5aa588ba3e249e8ea4adbaca0210ad0b569ec0d29fa3b348a89'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/SystemMessage': (7691, '01b485f838eccaf5aa1fc826268d80a5fa162e4714031aa4135ddfe06afe081b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/TitleId': (5702, 'd61b4c6b537d1bb3d68363bd085a10e513e4826ccefecfa9971403bbba97ad0e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/Trivia': (8908, 'cc44d2118a40d4b0d16b527376da0a86de535d5080467555f83eeefdc087098b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/bonusmenu_album_ID': (206, '8e92cc82aabfcdff37731e3b0f8174417d7dea3492e64952d2e982306a421077'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/bonusmenu_another_end_ID': (306, '6dcd4369121acff422d8c7073aa6207527a523bb058ee1ba94435911d057b574'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/bonusmenu_dance_ID': (40, '5886ce43b736fa80b03219f3faa2cb57c2dadc471727dc4af81ba532de8d7087'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/bonusmenu_nobel_ID': (192, 'bb9ee358334fd35fdc73e4b876667f2a8114912045c0e95a5095d299c871af67'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/bonusmenu_top_ID': (568, 'fc4a27fd7bbddc305e3bfa4039d7aad0af23bdec0dbfe7e4d4aaa38da2914e62'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/evaluation_ID': (4834, '5ccd63456c064c3c083be88fb8772090dbb884e7318c32caab08253b06f3012e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/file_common_ID': (523, '04c018b5612a285fabec25ece0b9c3fc797319a1807bdb179e7838065489e033'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/file_guide_ID': (6880, '1c15a20cb8b241bb3650d7c5a761fd182a4296dd24154e726c2a944ee49c6093'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/file_info_ID': (35736, '4f3cf1df21d23c5da23835885045bf31c13a4b2e8183f9c5adc6d055d21c6e94'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/file_profile_ID': (8548, '0ae8f6d3c2f210ccbfb7441233528d999156d03a319745811222bcdc1cd6b1a3'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/file_trivia_ID': (9343, 'de293f3fd2ab2a0e2f174ac82cbaa40680cdd2db27a1e0e4270998b5aaf08135'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/flowchart_ID': (8859, 'a2732a4b7935d65d2ad8a41f3575564eb34f73215952cc5f9f4d2a890094673e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/novel_01': (11481, '2324dbaa3fe44504e88944a318eaa99ff80ef18785ace8a9081c35d16f119602'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/novel_02': (12212, 'a979bc8b2c0677dd236f9af58cd3ca396bfb07dc577d454a93ae402410a81112'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/novel_03': (10677, 'a219693c87dd83114b33fe15f87fced846a5343d30b4bb20229c64a46fbb2fc7'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/novel_04': (10183, '5e80adb837c711540c28d7b5754713912aa15c9b65583c3659873d161da59349'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/novel_05': (11405, 'dbea6d7d754036d11a900493da1cbd0c918b7aa47829105ae53c5921b4c8bf27'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/optionmenu_options_ID': (2378, 'd71f646eacfb4b91c1343aa7f19a433e2917722536b379cc70a5b8801909b419'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/optionmenu_top_ID': (738, '5995a08fff79e028c046661682a47717e1561a432aa736994cff06d1eebbbeb8'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/saveload_ID': (911, 'aba6555e3b9723412233aaaebd166bb7427f3b5a6e53ceda9d17032eff1a250d'),
    },
    ('profile_nosleep_english_ui:zh-tw-auxiliary-labels', '1.16.0'): {
        SMALL_GRAPHIC: STOCK[SMALL_GRAPHIC],
        LARGE_GRAPHIC: STOCK[LARGE_GRAPHIC],
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A1_010_AStation': (1598, 'c57602156e9aab60e41c94d941b2ba630f1d1a25853dd968c0c15c95e7a83282'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A1_010_AStation_Hanyou': (1127, 'cbd0849857ddfe1290c18b1535bad3ad4df7c01d79426b64d28df52f45d75388'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A1_020_KoganeSt': (535, '3ed4e1a1c04ee5596a3563c39db8241bcc8307d79a0f68347c5a77f2b446e496'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A1_031_EscapeE1': (2127, '59914d137fbf9316c8ca50ef3f9c94b420bb801fd21a9b786cb93f072be58d8f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A1_032_EscapeE1': (1444, '76fe6875f3730095d55fe2117d3c321b77c25816e429c97f5188f50e5dc6bd9d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_010_DatesCar': (2696, 'bb6ef9b67f76b47090fcd078561230b7c663543fba834e346fd6cf17ce8b1bb0'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_010_DatesCar_Hanyou': (1110, '4343de350f26eead36f44169e551900ddcda084072b11e816c77bf0e7a9c77b9'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_020_KoganeSt': (1213, 'c6235ff45e013ff6c155323d348de20c7597aaedd44cc53da2d84f0200015131'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_030_SaganLDK': (5473, '5d205d6a33185df6fa92f060af564bdf6192512b2f780f2d2bfc9b5fc0097d36'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_030_SaganLDK_Hanyou': (1982, 'd7cc7b3dbfd2f737c8f8a933bec72edbf70796a471635241e36c8530811c0e2b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_040_LemLobby': (4434, '93e4227112cf1340c9ad2970f0aaa41ad8568c92b1a8d59b3a945ddcddf8e550'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_040_LemLobby_Hanyou': (1900, 'b89776de4993e67c47cf7fff324b45c2c1be54c6e7eff1ed9192582e7f93764d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_050_MaidCafe': (4588, '5789c7e53d406f74acead9f942160cef72bd03d3329837aa6c0af4281764f6c2'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_050_MaidCafe_Hanyou': (2014, 'cabb0c5f5b569f510426fb15db63b9fd11bbc600959efa71ea72691fdf4f107e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_060_Syokudou': (2915, '18373e15843e399ff40c90aca8020553cc2ee893847f0cca513f697323777d75'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_060_Syokudou_Hanyou': (2669, 'a217b5939b51bff0901ae980a63b970c59b118956482221a70f127e4462db597'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_070_DatesCar': (2410, 'b57c92f59fd69c8c323e3da9b81e1ef0edff7d90bcc8d9f6a0cf929039cd93f4'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_070_DatesCar_Hanyou': (451, 'e8583f0ae46053736f97a6b3e1c0897c7567d9df351e03fc339dce1baf0d8298'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_080_SoukoGai': (3395, '941eef52e2c6cfd1ca5e9cdbebfb5e1fc14063c10829e305ca35885a70a07d50'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_080_SoukoGai_Hanyou': (1375, '1a1a032cef22a9a0a466dbf30bb344b20dd77a2baf8d431201c134fafe79a87b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_090_FreezeWH': (2870, '40da170d5eb263f0a7797d5356234d6ddca9d012e151a027fa62e01289a7b4c8'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_090_FreezeWH_Hanyou': (804, 'f5dace8ba14ef24aea3120b73cf1af80e1bbca80b550e70685e6319f9aabc160'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_100_Psync_Rm': (4307, '6f61df1b95641e6260d9bcc394cf76944403639138c3cd420367ac5102638f6f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_100_Psync_Rm_Hanyou': (1194, 'cf8b4e6a83dd87cb86286bf984a57efcf59dd7824ffea4914e33f13b1f46a5d5'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_110_Psync_Rm': (481, '5e463d9c69d87ac7d3acb07a380907434e02eedcb4e5eca04cf31e32b7a4df69'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_130_Psync_Rm': (7544, '93ac317f1cbc79b2a21c1b8dc07e66933b7a28b0f283e6e84e50bca438f21106'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A2_130_Psync_Rm_Hanyou': (348, '190f21145d576460360ac5fb01a0f51d89207454b4a7188561debb3bbc62c9bd'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_010_Psync_Rm': (5578, 'd81681965ff337253ce82d05efc28e0b194e01c7eee8eb262ab4afc7951c70e3'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_010_Psync_Rm_Hanyou': (352, 'b6a61a2c332f5b0b24521acad51a143d45e56abc7e415561b1994c471f2120ed'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_020_Kumakura': (4324, '15057e51d66edbd98d10a7e7578615d5eed3ca684fed83db3603833ac331db7a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_020_Kumakura_Hanyou': (2063, 'ab1164146fe9ab45a6e7bb0f9d7d895a106bf1fdff8feaeab64f793c5a59f003'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_030_DatesCar': (4078, '9f57f4af1034883158cc624be7f368c2a27a8748f9aa6e53c7a857bf8ba8ffc8'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_030_DatesCar_Hanyou': (330, '772feae544a73d6b934ba77b83fef31a7883fe90cfff9280d2ef73694bb5eb26'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_040_YoyagiPk': (4870, '0684ea1f3d39b8906387f3c31fc7f0004c8537a5d9dab35e7f32ff0370b9893d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_040_YoyagiPk_Hanyou': (734, 'ff09a0868e525b2f8451437e16ff644ebf410ac87081f2f388dc7c6947ab6bac'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_050_MarbleBr': (8466, '801ec7a1819a5e1c7c0616f5bd88dd05726eeaeb8c511f9c5a02afcc6a5024b3'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_050_MarbleBr_Hanyou': (2010, '1e4a2b90ae756a95e587c27de965872562cce62b0f142ff26f925087c993142b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_060_Bloom_Pk': (4010, '806f1cccf46458430326f66268f2fe8e0b337a3ded9bad2d9b4540d93c224cdd'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_060_Bloom_Pk_Hanyou': (1404, '56a90a30ea21a36ded8260fd36e25fc6abb83c5334dc6fc808bc82d301190e99'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_070_HaiPlant': (1439, '280c1896461ecaa3f653d3cc0e805f1eacb08e54f05c9c480a773ac287b4d5d3'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_070_HaiPlant_Hanyou': (529, '4cca7cdbae28ea15485d72f331dbd89d57b47ba687df5c99553a6ec7c90999f0'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_080_SaitoAgt': (1586, 'b27a51a2b448abbfc31ff72b02275712953c51a63c0f6a509ba6d512fafcd724'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_080_SaitoAgt_Hanyou': (1431, 'c418f85a974c613a748238cb231cdfc625afeac9ca5c60f7d7db11cded978385'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_090_BossRoom': (3604, '3778b1a1daf895262e3c3bd0645f81a53c26f12cc3611a6b3f2fb35a93db4d5e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_090_BossRoom_Hanyou': (7633, '498049e0b6594a329ec15c3581c1e5dd9842159e43d4ab5e84792c8bef19d137'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_100_LemLobby': (4747, '2f4e43efcdac30d74628afa4ee2ab6cb71cf1fb9339e1358127288940ce73155'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_100_LemLobby_Hanyou': (838, '907992dc027235757ea43b673b41ba05cb6b202cef0950dbf0da943d5d0f3686'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_110_BrahmanD': (4164, '8a90b69302dbe80ecf62f8ee37026d62ead18edbaf19f4b6f5be8638412b8bd1'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_110_BrahmanD_Hanyou': (1473, '3b2e6907e96016c94ba29ce261206ac24612a7a610cbaed6529fda78bf7465da'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_120_RfAmusPk': (3420, 'b456c84b02531474cf7435699430086e3cad5233cd7e380871d71f4da32ffc30'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_120_RfAmusPk_Hanyou': (1201, '0b10215516c52b3d1e298aa6bca23fe9ff0e72bf4e7c95209ecf2a12ee06ea9e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_130_DatesCar': (3722, 'f193f7085eddd9c8ba0b38043a67f51f623ad02d7e5abb2d1057dbe33c334738'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_130_DatesCar_Hanyou': (263, '05cd547a295dce0ba9254e465da6cebb871ec4db7140de387e7819176726611a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_140_Psync_Rm': (1822, '280bbafe19a7fadf57b58e87c8e5138f3adaf4ae160cbfffc893698ab9982619'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_140_Psync_Rm_Hanyou': (352, 'b6a61a2c332f5b0b24521acad51a143d45e56abc7e415561b1994c471f2120ed'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_150_Psync_Rm': (323, '2f22fab7f5fed932298cce9cb9faacfcdcfc414504c6e6011271e1f3e1a9a105'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_170_Psync_Rm': (124, '9829e68b16156e349b2db982e0e4ec6df7615c341d1126b59ef022ca756e1b03'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_180_Torisira': (6546, '5bb16d094ba3a02b2b451c1bffa661cfe52d00d4254cb88c7aa9678e6834db7d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_180_Torisira_Hanyou': (351, '8409fdca7080c47b43d7a97108f76f95eed11452940cb82844ac682948fc902f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_190_Psync_Rm': (2108, '5b8a49006b99803647ac451fd3c12e74bb63a0465ed978edfa608c33e6aa7023'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_190_Psync_Rm_Hanyou': (352, 'b6a61a2c332f5b0b24521acad51a143d45e56abc7e415561b1994c471f2120ed'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_200_DatesCar': (2313, 'efe7c1317cea89d604949f5ea6e2bef168b2a521df6f17e3abc89884fc7fc8a5'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_200_DatesCar_Hanyou': (289, 'bd2036534d8b9c82d8fc8327eacf64f7ef1a951a10523f385d7966f9d07e2492'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A3_210_Date_LDK': (289, '9793ae7d9bb404a2a787f28be0ca8527fde26161d959e3144d90a52f7dccbcff'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A4_010_Date_LDK': (5489, 'a061510ed2beea40470ec3f52c5bc6a4fd7dfd1317b2566a4b0b64941cb94329'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A4_010_Date_LDK_Hanyou': (1851, '1b9f23d8f7c3c786f181ce119fc5a2dbc4bd1debbe44b1fd862cc7a99aec3e6c'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A4_020_AStation': (2176, '196563f24a63eb966e17c03ce678f21a84bfbebad56e2507f2f1279ab4dd7aab'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A5_010_AStation': (8840, 'cd75720151b6f90161ae5c85bc564883c2d4284f7b33d598a9ea141aa11e6dd0'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A5_010_AStation_Hanyou': (1993, '49afb154b1cbad157ea0062d0c369cf42d90510153e6c06953f17c61ae336dcf'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A5_020_JinjaMae': (2605, 'bee06cea1c8beecc8bf69027213c44da7ab44c6fe7ebce50de7cefeb6231c81f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A5_030_Torisira': (2494, '585ef151a56ba712d3990ffb2aa7cca573dd9093210a79cd10995b7e0ffe3c67'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A5_030_Torisira_Hanyou': (170, '566033967bd966ef167c3ffc98e17b23a327dc270852327b208810e0584f5fb6'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A5_040_Psync_Rm': (2577, 'b3d0262fa8f008088ed7e24fb2fcadf1e9dd7a4ba5fd47b202b5b2ce7c99af1e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A5_040_Psync_Rm_Hanyou': (123, 'fbdcb7387d9caf1beb30eeb0207f85d6e2cf4cc53fa672ec361f8623c8c14a1a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A5_050_Psync_Rm': (471, 'ffef46d3f6d44ff688b12fa00572b54f00da8043fc9b6f85cd5f99907605729c'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A5_070_Psync_Rm': (7293, '48ecde99c6ed8bd9326ebc9581742d83d5c578638b39b77bb618f7b9c1bc63b5'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A5_070_Psync_Rm_Hanyou': (352, 'b6a61a2c332f5b0b24521acad51a143d45e56abc7e415561b1994c471f2120ed'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A5_080_DatesCar': (5658, 'd14e9ef703a16ce1435aba64cbde7553479c2d8dae9ba21888c75118ef67c38e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A5_080_DatesCar_Hanyou': (182, '90ad2337d63bba3a95c8e94a274a71bbc9fb7831d02db2aaf5dc9cd2b2470782'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A5_090_Bloom_Pk': (10469, '5f8a2362ae4b892af36645594239ca142162a0a4c77a30f35adef2f1172e7b7b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A5_090_Bloom_Pk_Hanyou': (576, '733ae42e47537245ea4b9b099abe15d454a686d291d82c613d28f65e3c20497c'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_010_BossRoom': (12490, '9030f036fc4121cdaa19296a40084e872cc82aec391ef932a577d686203ca530'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_010_BossRoom_Hanyou': (6654, 'cfdd3ef2abbf77bea532b052ede300210d13f9b933c10c9187efd5672a7d1413'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_020_Psync_Rm': (2401, 'f10b7a5644753f8fe2c7674471c67a67b359386cb60ae8f945111175bb28ade5'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_020_Psync_Rm_Hanyou': (1039, '6dedd56a1c0de90b27b87abbf9ce800d213afaaf44fad46c821165a835a24396'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_030_BrahmanD': (5283, '1650e98b489833ef84187facda6654bc0ebcf8ce444447c941e2aaf2114cb32a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_030_BrahmanD_Hanyou': (1389, '60344690a25a95bc6a17c99045ca444470fc35fd250028848aeaa47b1bed705f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_040_MarbleBr': (5121, 'be6999512b2f14706a882d37c1519cfd1ff40a03d09677bfe98139a65f7c2377'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_040_MarbleBr_Hanyou': (1746, '7543a9928d89cc3d5c34518b5fd074b4015a802013ede311c3659bdd540bbdfa'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_050_MaidCafe': (5031, '3edbf6e6a1aa315496335954397b2a4dd42036a816df127a9537023a89ae3b94'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_050_MaidCafe_Hanyou': (2654, '3164aa1a33dba4b760a349295cdead3b20450d8e66c3e8c536a564a7a7459856'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_060_LemLobby': (4395, '67a00cfbfd6c550977a48c1e4c4850be6585b3a87a5170fde98301a822853ba7'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_060_LemLobby_Hanyou': (1604, 'cc7ad6eb7344faece87c0cae2b44ccf305384075450b171af601fc42e4d1d2a6'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_070_Kumakura': (5197, '4769674ddceadf177d3bec3d43be1e18e0ffa0f9f9f561e84d17d62c2271a644'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_070_Kumakura_Hanyou': (1899, '102aa6995c48ee72dd8ae47cfab814a0d19dc807906d4e7dc84d03a3f1a57937'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_080_SaganLDK': (2312, '84fb23c0a27f0dea3ce0b03ad1327130544b732ce20c7ab35e383be7ab31f0b1'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_080_SaganLDK_Hanyou': (2190, 'a7bdfdb5984792c62d62f437a37d3dd9fa0892decdc3957b9cae9023608a4733'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_090_DatesCar': (2334, '822608b05102f9a00abd39ad054221c3558dcdb531c3bc5515dac9c88488f2e0'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_090_DatesCar_Hanyou': (1033, 'a79fbb27612f66e90542e769feb5812c5edb9d8302e5b4d783f013fc691d96d9'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_100_StudioDV': (2167, '4f0e46bff81ab4decc03e7014e4c00d5239b04fb009f6ff6d4734bb2b5117e95'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/A6_100_StudioDV_Hanyou': (510, '3dd82541a59ae497e930bf764f72bcdd24d12c77bc3a0c52d4ecd4a9ea9cdfcb'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/AAend_01': (2772, 'bda342bc545c0702ff6b6c4f9a7661af4e357e4e0f7850833edbd86ecc56080d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/AAend_02': (3614, 'fe058175cb0c45909ea6fe307711c4d3ff0cdbf01ccda3a75e195fc332bf8de1'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/AAend_03': (3174, 'f5da0997e31829a2e4f35fc0f2d3f6519f989f2a370cdee47f6c4bd98c09609a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/AAend_04': (3099, '06040505e1ef05e0d1a2cffdd0e1a5018a68736ec9388d281f72f8eb321ab03b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/AAend_05': (3685, '369ded64b259eb1264ed8da9c0b383fc23213b9349edd4b09cac50d5aeb2386d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/AAend_06': (3498, 'f648d72556a9b4866988d81ceafd22137afb9bd34b615983c223970144b67090'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/AAend_06_B': (2075, '42347d394522e38544783a760fb7e4a29823e61162d6e15d1aa3ad4e4710eee8'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/AAend_07': (3085, 'ac1e977546b2a62848fb2bc65edf37ba6993c710f3a3f508e9e659c728bd69ca'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/AAend_08': (2548, '1a25350124cb2dd3665ae5ef42c22a02b6af702d28b110080b80344aac7c1daa'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/AAend_08_B': (1744, 'fff863380bac4d5045f7d4c3254a1ff32ac394d378131b60e4f1ee5f3e9bebf1'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/AAend_09': (3771, '847fdc007f35f347a2dbf0051d8852ad77817a523cbfb1a3fb9cc6c5d34007c4'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/AAend_10': (2638, 'f0783e04931fa64a6baf2a4bc9fdb4c5fa87cc713115aaff3e1dcabf7f24328a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/ChapterId': (415, 'c39c9ab4014486de860eba8790f4bad678ce30768a24661ae3a0f6d6667b460e'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/CharacterId': (1224, 'e60d74f229f283d9fced25e1c91672aca4384e05fe73af3283fe336ad969e8ba'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/DateId': (1375, 'e5a518f4d9519f27ad1a3edb279d360994c7daeaf12d6ea8a46e8d0f54b2a3e2'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/E1_escape': (33513, '6e97d2ceccdef8d8217706e88c8473c75ea02e0d0c650588743c11cdffcc961b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/E2_escape': (47098, 'b21f0158756a3d26a774eee11015f99d61059a073921364baf4c168f113a644a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/E3_escape': (54275, '8a85da80ca1647e31ab943618ae431894eaa6d4675d08a0fbbc3aabbf412eddb'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/E4_escape': (37547, 'edf3dc90e32ddb5deabb8bd6107aa8da501cc6aea8407857c0593fe1f6682038'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/E4_escape_outa': (440, '3256c590ae52f712ac4217254735b080b5c282707e0a13c942a6347117a750d8'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/LocationId': (624, '11c8d5b02a782837e966c1ab7f737cccded9cbe306f15658dbce2608c71a6821'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/PsyncA_Announcement': (1007, '5f72698d35117d4e7dcfbf1100900158644578cbfd64c7f616624ce318033916'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/PsyncA_Common': (93, 'f50858239087128f905812387e10fbf3b4f76dad57874df67becc0d90b85434a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/PsyncA_ItemDetailId': (1624, 'd77dc53bca236fc2ce50c5ebcf3adb180f1d43c9b875464993449b89010cac18'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/PsyncA_ItemId': (1130, '9452f00a08c035b04dbc38968a6ee8cc0ecd2f8e3fbf03559ee3be8d4bb598ba'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/PsyncA_NodeTable_1': (2991, '751ba3679e9a06d017933992e626b02b68e464652ef663a533a257ad11f85bdb'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/PsyncA_NodeTable_2': (1484, '23ee74886c67b5d4705e8e27eebfd440daa44e3d1867a8468fe42640d13f5c2c'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/PsyncA_NodeTable_E4': (1879, '4bbba49f1141c152a8869742f4e68eef384f0b43221fd16c8bb328ad8af36fc5'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/PsyncA_NodeTable_S1': (633, 'f1890375602260c51424170d9945d53b25d77b9d3b13f30e18bcc2a18226bdb3'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/PsyncA_NodeTable_S2': (543, 'ce05365188934506073c1042618415c249ecd85630255ed52f7691bd030238b8'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/PsyncA_NodeTable_S3': (343, '2b171fde545d291ab3e3855248689fad0eb71dd51e17ebf68c6c77d3394c2efd'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/PsyncA_NodeTable_inv': (8116, 'e74ae9d838907a6134f8b3387a7f59bb543eec87748311f1a827d2bf44f11849'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/PsyncA_QTEId': (515, 'c7d82cbcc101b094bf126e330f2884819741061d6c10cde80e1d79c19d77091d'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/PsyncA_TutorialId': (9674, 'b6123a7cfe19bd0c03d28e899e4dc2efe09fb6840e70a62cc638bd09de63029f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/PsyncA_mapID': (764, '47c35a12ab93001b5b160c6eb32e92536b714ab37711a23f7779e42646878573'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/S1_somnium': (26450, '3374de948e5e276c8430782f47c9ffff110452f7f4202f191b5b5cab76352201'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/S2_somnium': (29686, 'df9e906d62ef2bbc2c95182accbfbca90ce5c3597fe8ff7782e77c5f9b91af40'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/S3_somnium': (31440, 'b51fdd6965ab4f6c89b02b038d07ed19cfdd77aff223a59a3712e6e6179f8983'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/StaffrollText': (2362, '6e774da5695e7fe1f37878ee55a2d675732670310e1c24fd83d907a0eabf8b05'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/SwitchVoice': (3737, '9873ee5606e955d1570b4a7f8a5e612cf44a11b1176016f08294d4a62d88596b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/SystemMessage': (7740, 'aee101ee8e9b2987af8efc68a7e81310d2569c16a800e181f2c55fbe680925d7'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/TitleId': (5731, 'e8a2ea30b800f9c4bc00477513d09b8ac5c84fa08f3f4db4d49a8feb40b5b1aa'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/Trivia': (8792, '1445b637db531ec7952b60cbbf01059e7b7c55eb2712ee06051a973c305f708c'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/bonusmenu_album_ID': (206, '0653c0a1db21a0ce909d769b1a64f9d7cfd7eb57e4395b19a7c7556bb7c3566a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/bonusmenu_another_end_ID': (304, '5672e55a4be616f2dcfed9c2d99fabd0fe9be21d74bb7251eb511365907b4b6f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/bonusmenu_dance_ID': (40, '49d8e496ea7c521681e20f03ea3d237569b5b31af8eb5a9327c982d797f7f367'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/bonusmenu_nobel_ID': (192, '0f92fef5d77197dcb3be7c3e88f26de22ca0032834ab385d7253c217ae9ba128'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/bonusmenu_top_ID': (558, '3e0a914b0132aa3dbd0af8d712f0b176fdc53bcd56c24c4482a4a6633a05f003'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/evaluation_ID': (4867, 'da86e83cb5b91157b45188c4946de3476a93cc6fd1946aa21104dc58a8b06427'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/file_common_ID': (525, '945b13fdb0216348ae5e5e5fc7a49d1b265b2fec493626e5afbb38234a3278e7'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/file_guide_ID': (6853, 'ac66bb7773b11c2157bb6250529196d3a89838da897b4df8a079c112cec907a1'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/file_info_ID': (35829, '1f9118b8aa73e6904fe1a2ead9a683b754356f589d7df9a5e6106102e7cb9121'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/file_profile_ID': (8602, '307714fb151acc3c6094479137910f1e16ec5e5efd79fd34b6dd89e39af5f9f8'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/file_trivia_ID': (9243, 'b9a2e376535d0e60f348adaeb9357afe9f3c33df4380d9243fdafb701608d9dc'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/flowchart_ID': (8800, '9776202ec16d6e89b1a93c3dc39d1252d2224ef2d860b5cb3f17791870755502'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/novel_01': (11579, 'fa897888fdcc57e3cb2852202af748445602c3a568dc08e309a72ddd57fb26e0'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/novel_02': (12237, '06d7b00432b200a3ba7dfd5d7032a62dc7d5fe75ccc3d5d0c1bed6db6d8531e7'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/novel_03': (10764, '1555bd7deafb477ca791a1807e4cf5109048bcb53d514a39b53081e0f190baa1'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/novel_04': (10205, '7b58cfc744d48ccc2225c7d83a582d2d7e53000cffff5c2ed90c55767f0e6125'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/novel_05': (11434, '967bb73d3bfff4d3bdcd987e4a39513e9b99a879dce9167033c605383373c08f'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/optionmenu_options_ID': (2390, 'f000eab0fbebdf771efebefb226b62f1c4eeb59ff5c34250785eb75a0066647a'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/optionmenu_top_ID': (748, 'fb2cd56851148e30d77e9f707008208fcb02ff9434000fa6aeeb8115f412f82b'),
        'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/saveload_ID': (925, '3a964c9d96559b4384c334929474aabf6e9e061f9d9ee27ba37d2a113435c9e1'),
    },
}


LOCAL_STOCK.update({
    ('profile_nosleep_english_ui:ja-measured-labels', '1.17.0'): LOCAL_STOCK[('profile_nosleep_english_ui:ja-auxiliary-labels', '1.16.0')],
    ('profile_nosleep_english_ui:zh-cn-measured-labels', '1.17.0'): LOCAL_STOCK[('profile_nosleep_english_ui:zh-cn-auxiliary-labels', '1.16.0')],
    ('profile_nosleep_english_ui:zh-tw-measured-labels', '1.17.0'): LOCAL_STOCK[('profile_nosleep_english_ui:zh-tw-auxiliary-labels', '1.16.0')],
})


LOCAL_STOCK.update({
    ('profile_nosleep_english_ui:en-safe-roles', '1.18.0'): AUX_STOCK,
    ('profile_nosleep_english_ui:ja-safe-roles', '1.18.0'): LOCAL_STOCK[('profile_nosleep_english_ui:ja-measured-labels', '1.17.0')],
    ('profile_nosleep_english_ui:zh-cn-safe-roles', '1.18.0'): LOCAL_STOCK[('profile_nosleep_english_ui:zh-cn-measured-labels', '1.17.0')],
    ('profile_nosleep_english_ui:zh-tw-safe-roles', '1.18.0'): LOCAL_STOCK[('profile_nosleep_english_ui:zh-tw-measured-labels', '1.17.0')],
})


for _language in ('en', 'ja', 'zh-cn', 'zh-tw'):
    LOCAL_STOCK[(f'profile_nosleep_english_ui:{_language}-cubemaps', '1.19.0')] = LOCAL_STOCK[
        (f'profile_nosleep_english_ui:{_language}-safe-roles', '1.18.0')]


for _language in nosleep_fixed_stock.LOCALES:
    LOCAL_STOCK[(f'profile_nosleep_english_ui:{_language}-fixed-textures', '1.20.0')] = LOCAL_STOCK[
        (f'profile_nosleep_english_ui:{_language}-safe-roles', '1.18.0')]


for _language in nosleep_fixed_stock.LOCALES:
    LOCAL_STOCK[(f'profile_nosleep_english_ui:{_language}-timeline-roles', '1.21.0')] = LOCAL_STOCK[
        (f'profile_nosleep_english_ui:{_language}-fixed-textures', '1.20.0')]


OPTIONAL_E4_STOCK = {'en': {'NoSleepForKanameDate_Data/StreamingAssets/Text/en/E4_escape_common': (50, '7481546295725bd30fe0dde453f31bd30e24e489066e6ce52b83727e8259d64b'), 'NoSleepForKanameDate_Data/StreamingAssets/Text/en/E4_escape_moma': (117, '22b5d796ff94b88baed581b37abe80c687ab49acf70cec9fee6247eb8c5916e6')}, 'ja': {'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/E4_escape_common': (57, '2c0a97820c2bfe28d64498babbc1a483928908d13c5a0ef504797bb3071087be'), 'NoSleepForKanameDate_Data/StreamingAssets/Text/ja/E4_escape_moma': (117, '6490c82c97a40929b5111abae25994c9058bcf9811c232fc510c55b6f04553d8')}, 'zh-cn': {'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/E4_escape_common': (62, '7910c4081ac56ed35530745303ea07d78a16a28e0ebd150d6fd8dda2ea309041'), 'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_CN/E4_escape_moma': (129, 'bf5b182eac811e91dbb5d6394510bd6f0a976bd0c3e17248b0528a3d42edcd55')}, 'zh-tw': {'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/E4_escape_common': (62, '9d126488c7559ad551b95e4c63ecb2e7f2471f6e9148876c99100a97b3d235a8'), 'NoSleepForKanameDate_Data/StreamingAssets/Text/zh_TW/E4_escape_moma': (129, 'e118cddcf1ee548631fb8aa921096d43e680862e1cb7c1b22a80da9bf88f914a')}}
for _language in nosleep_fixed_stock.LOCALES:
    LOCAL_STOCK[(f'profile_nosleep_english_ui:{_language}-optional-e4', '1.22.0')] = LOCAL_STOCK[
        (f'profile_nosleep_english_ui:{_language}-timeline-roles', '1.21.0')] | OPTIONAL_E4_STOCK[_language]


def applies(profile):
    return (profile.get('profile_id'), profile.get('version')) in (PROFILE, UI_PROFILE, LOCK_PROFILE, AUX_PROFILE, *LOCAL_STOCK)


def select_algorithm(profile, name, path, original, output):
    """Choose an installer payload or refuse a changed carrier outside this scope."""
    if not applies(profile) or original == output:
        return None
    if nosleep_fixed_stock.authorized(profile, name):
        return nosleep_fixed_stock.algorithm(name, path, original, output)
    if nosleep_hdr_stock.permits(profile, name):
        return nosleep_hdr_stock.algorithm(name, path, original, output)
    identity = (profile.get('profile_id'), profile.get('version'))
    stock = LOCAL_STOCK[identity] if identity in LOCAL_STOCK else AUX_STOCK if identity == AUX_PROFILE else LOCK_STOCK if identity == LOCK_PROFILE else UI_STOCK if identity == UI_PROFILE else STOCK
    if name != path or (original['size'], original['sha256']) != stock.get(name):
        raise PatchError('invalid_outputs')
    target_size = output['size']
    if type(target_size) is not int:
        raise PatchError('invalid_outputs')
    if name == LARGE_GRAPHIC:
        if delta.BLOCK <= target_size <= MAX_LARGE_TARGET:
            return delta.ALGORITHM
    elif 0 < target_size <= MAX_SHORT_TARGET:
        return short_stock_delta.ALGORITHM if target_size == original['size'] else RESIZE_ALGORITHM
    raise PatchError('invalid_outputs')


def _checked_bytes(stream, evidence, code):
    stream.seek(0)
    data = stream.read(evidence['size'] + 1)
    if len(data) != evidence['size'] or sha256(data).hexdigest() != evidence['sha256']:
        raise PatchError(code)
    return data


def _large_copy_spans(original, target, checkpoint):
    from plugins.vn_unity_container.nosleep_complete import NoSleepAllLarge
    from scriptneko.sdk import GameAssetError

    archive = NoSleepAllLarge()
    configuration = {'variant': archive.variant}
    try:
        stock, edited = (archive.inspect(stream, configuration) for stream in (original, target))
        before, after = (index.state.outer.state for index in (stock, edited))
        member, = [entry for entry in stock.members if entry.name == LARGE_MEMBER]
        if (stock.members != edited.members or before.nodes != after.nodes
                or len(before.blocks) != len(after.blocks) or len(before.blocks) != 2668):
            raise PatchError('output_changed')
        texture = member.state
        node, = [node for node in before.nodes if node.name.decode('ascii') == texture.pixel_file]
        start = node.offset + texture.pixel_offset
        end = start + texture.layout.byte_count
        copies = []
        modified = False
        for old, new in zip(before.blocks, after.blocks, strict=True):
            checkpoint()
            if (old.expanded, old.virtual) != (new.expanded, new.virtual):
                raise PatchError('output_changed')
            old_encoded = delta_shifted_xor.exact(original, old.physical, old.stored)
            new_encoded = delta_shifted_xor.exact(target, new.physical, new.stored)
            if old.flags == new.flags and old_encoded == new_encoded:
                if copies and copies[-1][0] + copies[-1][2] == old.physical and copies[-1][1] + copies[-1][2] == new.physical:
                    source, destination, size = copies.pop()
                    copies.append((source, destination, size + old.stored))
                else:
                    copies.append((old.physical, new.physical, old.stored))
                continue
            first = max(start - old.virtual, 0)
            last = min(end - old.virtual, old.expanded)
            if first >= last:
                raise PatchError('output_changed')
            old_pixels = archive.outer.block(original, old)
            new_pixels = archive.outer.block(target, new)
            if old_pixels[:first] != new_pixels[:first] or old_pixels[last:] != new_pixels[last:]:
                raise PatchError('output_changed')
            modified |= old_pixels[first:last] != new_pixels[first:last]
    except (GameAssetError, ValueError) as error:
        if isinstance(error, PatchError):
            raise
        raise PatchError('output_changed') from error
    if not modified or not copies:
        raise PatchError('output_changed')
    return copies


def write(profile, item, original, target, output, checkpoint=None, progress=None, *, resize_codec=None):
    """Write a bounded stock-relative payload from already exported native files."""
    before, after = item['original'], item['output']
    algorithm = select_algorithm(profile, item['name'], item['path'], before, after)
    if algorithm is None or item['payload']['algorithm'] != algorithm:
        raise PatchError('invalid_outputs')
    check = checkpoint or (lambda: None)
    check()
    if nosleep_fixed_stock.authorized(profile,item['name']):
        return nosleep_fixed_stock.write(item,original,target,output,check,progress)
    if algorithm == delta.ALGORITHM:
        stock_hash = sha256()
        original.seek(0)
        remaining = before['size']
        while remaining:
            check()
            data = original.read(min(delta.CHUNK, remaining))
            if not data:
                raise PatchError('source_changed')
            stock_hash.update(data)
            remaining -= len(data)
        if original.read(1) or stock_hash.hexdigest() != before['sha256']:
            raise PatchError('source_changed')
        if target.seek(0, 2) != after['size']:
            raise PatchError('output_changed')
        copies = (nosleep_hdr_stock.copy_spans(item['name'], original, target, check, cubes=nosleep_hdr_stock.cube_scope(profile, item['name']))
                  if nosleep_hdr_stock.permits(profile, item['name']) else _large_copy_spans(original, target, check))
        result = delta_shifted_xor.encode(original, target, output, before['size'], after['size'], copies, check)
        if result['literal_bytes'] or result['original_sha256'] != before['sha256'] or result['output_sha256'] != after['sha256']:
            raise PatchError('output_changed')
    else:
        original_data = _checked_bytes(original, before, 'source_changed')
        target_data = _checked_bytes(target, after, 'output_changed')
        if algorithm == RESIZE_ALGORITHM:
            if resize_codec is None:
                from scriptneko.game_patches import short_resize_stock_delta as resize_codec
            if resize_codec.ALGORITHM != algorithm or resize_codec.MAX_TARGET_BYTES != MAX_SHORT_TARGET:
                raise PatchError('invalid_outputs')
            codec = resize_codec
        else:
            codec = short_stock_delta
        body = codec.encode(original_data, target_data)
        check()
        if output.write(body) != len(body):
            raise PatchError('invalid_outputs')
        result = {'original_sha256': before['sha256'], 'output_sha256': after['sha256'], 'literal_bytes': 0}
    if progress:
        progress(after['size'])
    return result
