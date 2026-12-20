# SPDX-License-Identifier: GPL-3.0-only
"""Bound the exact expanded No Sleep Polish-font release to its native owners."""

from hashlib import sha256
import json

from scriptneko.game_patches import delta, short_resize_stock_delta, short_stock_delta
from scriptneko.game_patches.errors import PatchError
from scriptneko.sdk import GameAssetError


IDENTITY = ('profile_nosleep_native_assets:en-native-polish-font-catalogue-v12', '1.12.0')
STOCK_TEXT = {
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A1_010_AStation': (1477, '315c602119babbda2173b9bca7244562f08e17ac725e5ffcb803d718f4b044aa'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A1_010_AStation_Hanyou': (1293, '5eea01266a497460a59faf90b0ca0847932a532905bb1d5de62a2b25df10555e'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A1_020_KoganeSt': (441, '2fbddd9f168e57c7dcda4bcd970de758f330ba137112f15ad4b127ead03c01fa'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A1_031_EscapeE1': (1980, 'cad02b9280f8513a1f255fb2962295b568269c40e224616360f37c411c0df066'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A1_032_EscapeE1': (1304, '71b2072f10eff1c760dbb27edc55e3d48d16dfe235431a877a994cf786d479f3'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_010_DatesCar': (2810, 'c75cb6ea268ddb670fc7873f71f8c6c1bbb7c5f6071993ed231708038921aacd'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_010_DatesCar_Hanyou': (1369, 'd60e8ce853ef4e61bd4f37acb8446b1096d33e2570305bf7a60eaf0bd07abf15'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_020_KoganeSt': (1337, '88e0fa9b10694aa52264675668580e7fc122e6b7e8617a72440529cba849d2fa'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_030_SaganLDK': (5549, '9b3b652f723b5506a95ddd3f25c2c30fab1fc5f3f67294f0200debe499736b4d'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_030_SaganLDK_Hanyou': (2049, 'fc82bf648842db51a910a1b9b9bc0b1a4d8b321863b5b8da526772fa70cf0504'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_040_LemLobby': (4620, '667f2cf7c86aeadeaf687c56b9581ce6bf671e224cd54e5b74827a972d8a3a78'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_040_LemLobby_Hanyou': (2204, '7409eefb740496d978a1480e4e3075abf9cfad7cab0c5f48b40f944e95ac2491'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_050_MaidCafe': (4645, 'a7df6cfd9421ceadc1a3c825d2816f97a69c5fb1da65b10857b8f9536bb14b25'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_050_MaidCafe_Hanyou': (2212, '5e9361e0b57e749b5223b953c6d640a0ae72a2bb8b90c09973546358965d5d4c'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_060_Syokudou': (3063, 'e6810a6b1c6a554bf96a06ca33a6974e6a4e69c3b21d55f14795ebad48d41e4a'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_060_Syokudou_Hanyou': (2697, '2437c511fbe50d6e9529446938fea766eadb1846d4d305fe0b40aad498c5045c'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_070_DatesCar': (2684, '06c89b153f2b8c6fc2901f424f87377bce329775dad9cdab1fd9fa527b05563c'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_070_DatesCar_Hanyou': (553, 'c8c64ad574362b6c97dbe182a077d86c303325917895368f4b639f1b910cda29'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_080_SoukoGai': (3330, '0b56b6724e33b7f59043a839f9850dfefde8c973394c4119a93601c4ea2a4ca6'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_080_SoukoGai_Hanyou': (1358, 'c6ea2ae79d2f80051350677e3233a300facf646879922a3bf234f6a26c8d2fdf'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_090_FreezeWH': (3135, 'fbcf40836a67c64b576e158843e81da50f514a4c15d8d17c6a7d1ab2963e6c8a'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_090_FreezeWH_Hanyou': (822, 'd41c9897d122d611a614f032a26542826c5f658f969ccc484283c8488fa07255'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_100_Psync_Rm': (4347, '6ba44d25c9f85329ee90afaa31618f7f65bfcc433bdf230c46b257d7c1b8f20c'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_100_Psync_Rm_Hanyou': (1159, '4a082949464d2e30dd0f8257e0bbc6931f96e1f4bdccfbe36dd45d8612bea651'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_110_Psync_Rm': (443, '7dc50f3c919f88c313fae835977a8f20dba25cbbc30e39cff4f1b4000b4d70f9'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_130_Psync_Rm': (7501, 'a2281802cf35543411339e6877b381c381ab58e3cb9bc2a1fb1d6019de2d5f19'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A2_130_Psync_Rm_Hanyou': (348, '3487e3b9db0b481ca216eebfd8ee4f324671638991f7f8fec253055c1a011a0b'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_010_Psync_Rm': (4896, '4d63578aab58b622464ec4505d490fc951263e2fc574e6cedabacd3346f82622'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_010_Psync_Rm_Hanyou': (348, '3487e3b9db0b481ca216eebfd8ee4f324671638991f7f8fec253055c1a011a0b'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_020_Kumakura': (4100, '9ab5a7c9e2d329f0eea17033183a2763d5d15ab684f9f03fbb45675e16e50d14'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_020_Kumakura_Hanyou': (2143, 'e858705701b5f955054523f0892f326365d21fd51b12cedc40d40c6c03e280f4'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_030_DatesCar': (3887, '30987cc24f16716ee680a8518263c9d46dff6ce30506214fbd151b13519a53ba'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_030_DatesCar_Hanyou': (341, 'acc0b070023833f1f01303ba8295b97ad92dc3f2d1870253c62c1d24e4e6b92f'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_040_YoyagiPk': (4233, '06b5c0b39d2458023cb2b3974ae9779529a219c5b788f833e6dbd51a023a9113'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_040_YoyagiPk_Hanyou': (675, '3e2bc7e9f2f3c836d05aeb6d7c2cfe9e56d80f3698d3fe53db35be920dc71e1d'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_050_MarbleBr': (7389, 'ce9e45134cb19763ed3149002af4d4dcc9c2bd97633088fa324610f20625d864'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_050_MarbleBr_Hanyou': (1796, 'df92702434ab6489cb4d5be3d8c937a08c248a5df70fe5f2d182a5a56a51796f'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_060_Bloom_Pk': (3401, 'a244f65f46079bd6a885eb593ae62da656fd64d7308b14625272e76fe94f85e9'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_060_Bloom_Pk_Hanyou': (1341, '79e7806b4b5c1fc10f55d0b9d194de4577a9b4a09b39e08de094cfc879309329'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_070_HaiPlant': (1355, 'ec91896e4f440c26449dddc3592a3005d363736bb88b7bc48a418c2983f2d7ac'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_070_HaiPlant_Hanyou': (510, '37a51e1d53fa80b3e2e4a81d2c2fb47c2f02eaec52e854ad823626f51323504d'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_080_SaitoAgt': (1445, '5d416a1ced1472c666bd64294b0eb78a7add83d937755e19564fe04dd2ffae35'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_080_SaitoAgt_Hanyou': (1274, 'bcb50c104ba7ca69406afccc4d4de8436e253991f2e4e9610483f462190c458f'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_090_BossRoom': (3212, '4ec05c97e07ee0721d57b5209feb6e8c538897090d71fa49e1a2a483e6951ba2'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_090_BossRoom_Hanyou': (7062, '808b2034487ea1de3c8a7243c5e9c5319d82466897813f1a3ff6c987c795ea96'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_100_LemLobby': (3920, 'c7f176624b4f59fc64f653d1bb8544f59474cea294e1deaa400f2ed039ec7a7e'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_100_LemLobby_Hanyou': (843, 'ced7d83229aa5e3b853e1948724ff57e3be2fd0ded9922d984e12462577807ad'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_110_BrahmanD': (3719, 'ca437fef02c444ef899c07083a71750b66092f66836e828dfde942aede03faf3'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_110_BrahmanD_Hanyou': (1391, '3770069aca710720c566a37f74e7755942b73d63d39f7b6dc87debb44e02abb5'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_120_RfAmusPk': (2902, '96a5cb93244ca479a5accb787171aa75e549a6edd0bded114c512249abdb8626'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_120_RfAmusPk_Hanyou': (1045, '941a16a4d6441f76b6c752fd5f230cfa349a12f0e8f1d47f4686fbc5ff129027'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_130_DatesCar': (3366, '8af49ac450ab0b2ee7c7733421d10935644d66de5847023adb72c3f4741944f5'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_130_DatesCar_Hanyou': (314, '2f3029cd9095cf85161e502555a333e1b17ae31f5eb62314db73d0764a129187'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_140_Psync_Rm': (1680, 'd644b73cf00df5bbea3c42a755af7fc24b89c4cd5e191561c180465feb2daf68'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_140_Psync_Rm_Hanyou': (329, 'ed4cd77dce98defa79f9671fdf62b03cd68afa72c309ce3b4c624cae400f4858'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_150_Psync_Rm': (274, '2e8b1b4a321aa846474e241d70986a59c925d33863a94e50db0b99a546258a03'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_170_Psync_Rm': (112, '4e1c9d7b95a76a31e52d56c406f74e703bf18f89a5051479509dfe50a0da2351'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_180_Torisira': (6123, '9988ea52a1795f5a27c606ce54a4d71db0beed4510054b1ef5b2fdc3cab2dec3'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_180_Torisira_Hanyou': (359, '545b12f0054b435e8b026264da64a051ccacc7d26a7abac6763c42f75526ff8e'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_190_Psync_Rm': (1825, '24b8992632dfaa580d135dd112f72dcd1ae0682d31591afcfb21fef036833c33'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_190_Psync_Rm_Hanyou': (329, 'ed4cd77dce98defa79f9671fdf62b03cd68afa72c309ce3b4c624cae400f4858'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_200_DatesCar': (2020, '68d390fa1fc41cdbefee1120678be8d5102870bf24200bbfeff9034e946b1e8d'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_200_DatesCar_Hanyou': (352, 'a4f9ba662eddfd063ed189afea3454c78bdee3f15659f72be3005f444a451547'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A3_210_Date_LDK': (237, '478130bff72c177544aaed4c398a9048c2485bd453cba1657e97df36bffa230b'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A4_010_Date_LDK': (5186, '06e7a710c3c3a5d2f4a9f51adcee2dc0df87ff1cb80632b158fac7cb21777e12'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A4_010_Date_LDK_Hanyou': (1949, '97efcc6fb54a518ce77c33ec48b663ea7a51efa389073eaec0226d0d9ea4f114'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A4_020_AStation': (2059, '4c01f98b1792642731ced94a041aca18531bccbcbe4472a92a708e597caaad26'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A5_010_AStation': (8423, 'cd1a7ae332244f561d3d514a01521871495f6709995be13def40a717de7e6098'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A5_010_AStation_Hanyou': (2223, '8c93cc0e0bcef773cdd6475f2a27722f4be88a9ad643471b3200b4157722445c'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A5_020_JinjaMae': (2616, '69ee7e7aae2f439713d92ba700e24b27d708e87a5fd20d1a26ab7feedc1f7cb1'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A5_030_Torisira': (2475, 'da11c1e01424ad44b28525cd7b3ae031f89dc0fa79c58b12d659bd380365d382'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A5_030_Torisira_Hanyou': (177, 'd374e6d56ba5b531cb1bab910071eb4586cc56d32bf8773ad97f4865aaf1640f'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A5_040_Psync_Rm': (2538, '895b7c1d0c15ef10ae011b908790bbbd5b873c03b0747b5123e56cd70adff783'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A5_040_Psync_Rm_Hanyou': (110, '44b91d0f7c552cbff3942f36a3bd72f8a8e653ead5d0e70e3e334f8b2173a5b2'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A5_050_Psync_Rm': (403, '48ca208c9d5ba32765337b3781c3648532be1c5b48d70642803533e0ad312cc6'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A5_070_Psync_Rm': (7351, '67fafc948890ddf9b0f461e29093a8695457bf73451be9f15995362b4c8fe7b0'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A5_070_Psync_Rm_Hanyou': (329, 'ed4cd77dce98defa79f9671fdf62b03cd68afa72c309ce3b4c624cae400f4858'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A5_080_DatesCar': (5639, 'ded860a3a52a1de38d1b34a41fa997a1b52ffcd7ce70d810b5aecbb5b32b9c84'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A5_080_DatesCar_Hanyou': (221, '027ec1dc17e2b9db02497a0ae8395e50623713748da15da2ee22ddd2fb238d92'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A5_090_Bloom_Pk': (10237, 'f1782b08d6eba528cef25a29a05e46ead0008faa4750524e56fac0c30b5bd3b5'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A5_090_Bloom_Pk_Hanyou': (570, '15e53021e550e80bddaef9e826e5bea4a8390aaf677efe2f6e61f79988deaf98'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_010_BossRoom': (12772, '1b47e4d8995dcddb594124c4409dec9e35dd680d3ae9027c6426ea10b114342a'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_010_BossRoom_Hanyou': (7017, 'b2b03d0fe9c7f9847198e40ec40c02d7cf93e3984f41b2515cee61089452711e'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_020_Psync_Rm': (2366, '36848474804fc7fc72a74ee9b5207d5c7b7a16e9a675ee69d8af8ef6461927f3'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_020_Psync_Rm_Hanyou': (977, 'af7c9b944e52b3370efd7d371d5e6b2d9f2a6344e3b2592e2e054cb16201ae4f'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_030_BrahmanD': (5435, '7da34d4a402b5c55007edb053e643224f1024576c21e76d5fc24206c22473230'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_030_BrahmanD_Hanyou': (1396, '8408c938935e10ff35f64c6d8ed453582323658a301389d9d0487d1c094cc7ac'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_040_MarbleBr': (5252, '494479ce371e412e2566982d7f743d716fbf7286f2210219a06de8a34c94bb69'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_040_MarbleBr_Hanyou': (1829, '4bf50b4c6cedf5854af311c61078ff27c6f2e9e50d329ce062abadc12f35ccc3'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_050_MaidCafe': (5014, '733d53cd12b3fa1ba02d144eed0122b856d1dd3a41a791766ebff3680cce84cc'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_050_MaidCafe_Hanyou': (2746, '611ea621a2e42c71bd30785abba65991c9ee4e8043d3023eeb986c99be9658e6'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_060_LemLobby': (4333, '40fe2479a93970ed64d0b28c3c231829038658fb384d747773ba44da7c4fc0fe'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_060_LemLobby_Hanyou': (1618, 'de17895f5c5ffcd5e218face54003ff86003bcdc5ac5fd51c86c85bf9ddaaae2'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_070_Kumakura': (5029, '3a6a6510b2af887ed0e1ac3a045950fec406098f68b7d02811d67d7c7b5f17da'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_070_Kumakura_Hanyou': (2073, '70e77d45044818d1d66cc5eb3731f326b8430fcf29aefd977651a00eb15260d4'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_080_SaganLDK': (2226, '307e4f25eba9ce4cbd2e5f0a474466325dd178b7c5e0eac806f3cff293a68556'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_080_SaganLDK_Hanyou': (2192, 'a28ce907efc96faf6a8c716aebf88f85e1b38ac536305c478e40154d373cdb4d'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_090_DatesCar': (2599, '40cf65ed87d0e52660252a00452f90e745bcc4f417013d9598fc2f82e0c08376'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_090_DatesCar_Hanyou': (960, '619625f245ce7b29ad393850fbae058e59697b35b11acf6d4adf4642af76fe26'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_100_StudioDV': (2041, '0c8a82f7f85e89a668c9ae2c6848778b1158b713822556250dbf70b9502186f2'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/A6_100_StudioDV_Hanyou': (451, 'a779afaa509e2402b25216108c36cd38eedb826124252bcc41a1166f36b6a602'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/AAend_01': (2415, '3c777a543f53de9b732ed81d3b03588b54b2fb89f3e36c6482e2d94dafb54559'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/AAend_02': (3093, 'f1b765c2fde798aaf8ff2044994bbe5a6fee37463f657e8b0c18dbc0f3b69ec5'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/AAend_03': (2778, '9115c25fb68a9141c5f04ebdd0907f9a7d6ae23c9e254fad08792243db9e7fb4'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/AAend_04': (2628, '7492e4896f5a14482d0ce89052f44d1822a45cb0ce491623b542a1a3a2ef5366'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/AAend_05': (2997, '974d093c5e6713491d5ac7a2cdea3fff6ea16ecb077a8d72646dbd9c35575506'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/AAend_06': (3007, '350c897b6c4a3218158fdb9ca764ac8694905263fb9279c8a35cc67c1f3d78fb'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/AAend_06_B': (1809, '5db6ae31274940c7e1f3d9c35e32aed1ca165b28b8055b6996b7c439f4c7d658'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/AAend_07': (2607, 'ef0d512c904a5d805d3b1ff8e9c493c0fb346e704acdafc57afb6e017ba69e20'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/AAend_08': (2198, '45a28e397c22627a4c41be9f2855ad348231cfea7bbc2dbc115e197da74b9aa8'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/AAend_08_B': (1524, '3b8afab81b941a0ebac460d24cbb09db1cbb9c39920e45e98a868e61d192c704'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/AAend_09': (3519, 'f529993604136999a414ab2e879724ffd9339c341cc011e25b88604a5db825c2'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/AAend_10': (2300, '2bf60960030b63c7e5778ca069c563ed797c1a4551fbac0b804e4cb9dfbf37fe'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/E1_escape': (33062, '48acd2be0c277f913cc64cbdfc9a9cf135238ae592b6321cc77b71c06b21c777'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/E2_escape': (48205, 'f137427de43966ba9f77a00725e70faddd0ab0a42e82197692d639f62911ea51'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/E3_escape': (55304, '377361bd115650a91442b4296b0f83704715e0442030ee0eacf64242de778574'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/E4_escape': (37461, '1568a2383ddb9936d333eeed8886f634e1acd9f86ae20f223308423106fe1984'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/E4_escape_outa': (429, '428b8604b54ef7fa05f09d57a98807015d9c7d6ec9814242c503235e77eed643'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/PsyncA_Common': (110, 'dea7d697f6fed0ccd687622cf09ebb78cbef766cac36f3eaf5dfbd3ed614d877'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/S1_somnium': (24737, 'd116eaa1efb62308d4d2e9a3a323985b9c3bd90930fa8cd41361b181e188100f'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/S2_somnium': (27895, '48f0910aa8c7b8cb2aa43a1b4405d58d3d486a86ce1cc6739548e3da5347b588'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/S3_somnium': (31831, '7fff67caa0b8303ae992dc747cfed5630692ddc35f47c125ed4695ad39f620fb'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/novel_01': (10527, 'b057f58d1ffa8933eefce0d732ee77e1552d13e7787d50acbb0994530a39d219'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/novel_02': (10943, '740677d2de42fbe80324aefa108718545681f68770ed4fb9ce85da8f41c74edc'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/novel_03': (9394, '4e3674e2285aa2acae9260168cca4f0b1846e4de3c454acdb0d73b2ab3b3357a'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/novel_04': (10116, '67ff72554431f18927dac778c5214fd531344374b434ffaf01eb19c3f4133412'),
    'NoSleepForKanameDate_Data/StreamingAssets/Text/en/novel_05': (11390, '32071270319f857720f985595a25e6cc67134ad3c99a4eb756fa653816b89249'),
}  # Populated from the checked native scope when staging the application source.
ROSTER_SHA256 = '4eb712bec27379694757db7aca29599e3a7449c501e6f14ff7457e1053390011'  # Populated from the exact captured profile.


def matches(profile):
    return (profile.get('profile_id'), profile.get('version')) == IDENTITY


def roster_pin(rows):
    return sha256(json.dumps(rows, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def choose(name, path, original, output):
    if path != name or STOCK_TEXT.get(name) != (original['size'], original['sha256']):
        raise PatchError('invalid_outputs')
    if original == output:
        return delta.ALGORITHM
    if 0 < original['size'] == output['size'] < delta.BLOCK:
        return short_stock_delta.ALGORITHM
    if short_resize_stock_delta.valid_sizes(original['size'], output['size']):
        return short_resize_stock_delta.ALGORITHM
    raise PatchError('invalid_outputs')


def validate(plan, outputs, graph, algorithm):
    capture = {row['name']: row for row in plan['files']}
    rendered = {row['name']: row for row in outputs}
    graph.require(len(capture) == len(plan['files']) == len(rendered) == len(outputs) == 287
                  and capture.keys() == rendered.keys(), 'source_changed', 'Capture all 287 exact No Sleep files')
    graph.require(all(name == row['path'] for name, row in capture.items())
                  and roster_pin({name: row['sha256'] for name, row in capture.items()}) == ROSTER_SHA256,
                  'source_changed', 'A native project source differs from the qualified No Sleep edition')
    atomic = {graph.BUILTIN, graph.CATALOG, graph.HASH}
    changed = set()
    for name, item in capture.items():
        if name in graph.CAPTURE:
            graph.require((item['size'], item['sha256']) == graph.CAPTURE[name], 'source_changed',
                          'An atomic bundle source changed')
        before, after = ({key: row[key] for key in ('size', 'sha256')} for row in (item, rendered[name]))
        if name in STOCK_TEXT:
            graph.require(STOCK_TEXT[name] == (before['size'], before['sha256']), 'source_changed',
                          'The captured No Sleep dialogue differs from its exact source')
        if before == after:
            continue
        changed.add(name)
        graph.require(name in STOCK_TEXT or name in atomic, 'conflict',
                      'The requested edit is outside the compact No Sleep font project')
        try:
            algorithm(name, name, before, after)
        except PatchError as error:
            raise GameAssetError('conflict', 'A native output is outside the 1.11 stock-relative limits') from error
    graph.require(not changed & atomic or atomic <= changed, 'conflict',
                  'The edited built-in bundle and its catalog must be exported together')
