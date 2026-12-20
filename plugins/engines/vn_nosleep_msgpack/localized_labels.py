# SPDX-License-Identifier: GPL-3.0-only
"""Exact localized key inventories. Script and actor carriers share the original signature."""
from scriptneko.sdk import FormatError, GameAssetError
from .additional_labels import AdditionalMap,AdditionalText,AdditionalPackage,layout
from .nosleep_controlled import NoSleepControlledPackage,NativeMap

CONFIG={"variant":"nosleep-v47-localized-labels-v1"}
EXPECTED={
    'A1_010_AStation': '88a1231f4f6f1b055845b9e3450226914c96b2cd9de775795049e1f7e0682151',
    'A1_010_AStation_Hanyou': '211360572ad60ec642c31799047cea142251f3d21a8e6a331c980e30fedd0327',
    'A1_020_KoganeSt': '2d2cb601b9b8dbbe1abf1e128e47ea4f607f5127b5c75c6a662ccbb3d6e7fb74',
    'A1_031_EscapeE1': '455b9ddb937cf9924c9d6ca8e543cd82ee7a0e8072c70ea6ab017d026d2ece3c',
    'A1_032_EscapeE1': '842a1fa25ef01d3c11f03e7d78f728940799957402c950c747e27dcb360ed892',
    'A2_010_DatesCar': 'e7766b234ceb35d240b5ae441d663415e6737767ebe6c22b76eb076db4682f2f',
    'A2_010_DatesCar_Hanyou': 'd6654e8656fa859d9329c852558c74cb813f016abb3b31f197238f2353827fba',
    'A2_020_KoganeSt': 'a06d1864620a4d6afeefc0b6272ff36786137227658d67ca0bef5b35f8849fb3',
    'A2_030_SaganLDK': '96045d085a52714a0b3017809d3f3b286eaeea2e73189be5557adab8be8e628d',
    'A2_030_SaganLDK_Hanyou': '53530d7aa36de25b2e6f295aed2f1aec95768721e0cf9536c958256213715a0c',
    'A2_040_LemLobby': '1a23fb3311803a5c6de603f21fa1b52f1b5324b88ef9bb0bc96227bdf312de61',
    'A2_040_LemLobby_Hanyou': 'b4486171aaca461f2be2f2e45ff1e1bc05c6c2dd250ed62a62314b4babde0153',
    'A2_050_MaidCafe': '10e28c6bec0bf140a656adba8e8ca2ac6a9759c7932d1ad44919c9e9dcdd86be',
    'A2_050_MaidCafe_Hanyou': '4e75d29d48e883ce23fd75074e0e52b26c1c2ecae2d1ac00506b694c02081bfb',
    'A2_060_Syokudou': '1d6ae33adef0296f97c80f95779f8a3985f7fc1348868bb2135abcbed20de0d0',
    'A2_060_Syokudou_Hanyou': 'df2443fc5d139747fca41903a174ef72708c8c0716d04bf53e34826a4aa26a3b',
    'A2_070_DatesCar': 'd266675fa2d8c5bc9fb59f649d29276ca31c405a1eb444d909f725b0099a8c3a',
    'A2_070_DatesCar_Hanyou': '8a27ae0c14156c90e75ef64871722759c6e2240336331ea73eedf7a0d3716254',
    'A2_080_SoukoGai': '77ecc2a33096e2573775771966227cd689449b0175e1897fb90f2a0809fd3180',
    'A2_080_SoukoGai_Hanyou': '1799b1d2fb76c3eb076fda1052d175215b16e43fea8c1f2416b58ed78bcff423',
    'A2_090_FreezeWH': '91579c82675fe39142f0c7fc2f1b283ec2b3ecdc05eae92ab43d7aa69292e337',
    'A2_090_FreezeWH_Hanyou': '56f4ac788b09054fde7d03e06bd2eeec8d1e54b70314347294c9423e170807e9',
    'A2_100_Psync_Rm': 'c476a4682b3cc9b9e2e65cfc26d8191d0ea53f0858ff6657efa16d774d414d80',
    'A2_100_Psync_Rm_Hanyou': '57d0a4d70f14198d53c99da0c8b9b4ca7af3ac060d7b92d99638165e3b244a11',
    'A2_110_Psync_Rm': 'b7ae9d09dfeb1fbc50f6462a9cafb92d65b638cd4ffdd2b623ebed97cc3ad9f7',
    'A2_130_Psync_Rm': '183d92da1b6db5d6269bf5af33fd25864891db83005a5dd601f5402892e7e6de',
    'A2_130_Psync_Rm_Hanyou': 'd52b56204f8a9cb7da583fffadf644b366711867b7a3094fa2e771c16c26e340',
    'A3_010_Psync_Rm': '70bd62de3fa281cc281824cef7561549a01ca8ef06060732d85e12060b337bee',
    'A3_010_Psync_Rm_Hanyou': 'd52b56204f8a9cb7da583fffadf644b366711867b7a3094fa2e771c16c26e340',
    'A3_020_Kumakura': '8e01f849e109f48a70cf2802fe871897a463703837a11c5060a9dcba9d1570fb',
    'A3_020_Kumakura_Hanyou': '8c2ab96adc156cc62639c7f0f1b1dd9bede5837da647a89587cc87221f81a1c7',
    'A3_030_DatesCar': '2a3f1338588fb64855b38e35b5e3e1b63ebd95b4982f9580122752adb94c6480',
    'A3_030_DatesCar_Hanyou': '45063defe3bf8adf990582715b779288fcf02199ce8808189083cd974f396547',
    'A3_040_YoyagiPk': 'cec726b2e0fcf9cd680dc010693656c03098c8502b832099434808131565beb6',
    'A3_040_YoyagiPk_Hanyou': 'ae02c64f48d2a56fb06d5aeb8c9bd685f9444ad40f359c5726051ddb4a52b46c',
    'A3_050_MarbleBr': '3e8ab039d45049d7df83cd44c178ff2213c43010a54821900e5f73f4d0c94b70',
    'A3_050_MarbleBr_Hanyou': 'd0499756575f2697b71d44577996b48e3c8200a1e391be1010322971fa9fb23f',
    'A3_060_Bloom_Pk': '200206b131c67804c1ca6cf04aa89aa85dbf34e2c5fdb2c4e7a70487df1fb583',
    'A3_060_Bloom_Pk_Hanyou': '368a6b90cb7cb78b5bb7393ed32eaf30722ccc7e972ba778c5f9d40e06d8a95b',
    'A3_070_HaiPlant': 'd8d970521d2e6bbaa0a8fd558f62b424e533081e2a20358e3c1e596d7899d827',
    'A3_070_HaiPlant_Hanyou': '024086dd215c0b43f574923eaeeccd4b0d7f8dc5f0c2bbf63d0a7d3da648bd36',
    'A3_080_SaitoAgt': 'de588e900afe2bbdd8b20cc356c86e7a5c40f4bd5d40daadb3769483ed523f66',
    'A3_080_SaitoAgt_Hanyou': '558ea1a59c2340d058fe925d3b1e2eed55db7258e0fee86ab62f86bf4cd1babc',
    'A3_090_BossRoom': 'a549ac9413dabb5118da0b695f216fca30275d82758d3f20e18fd40203033bd1',
    'A3_090_BossRoom_Hanyou': '5985824568d642928dc6f68b4a2460025b5cb982f45ac9e4d3addc2441e48f95',
    'A3_100_LemLobby': '5ae1907c18f9009398363242ce5dc9df1d9bd27f3219ac40257cf42dfcf71742',
    'A3_100_LemLobby_Hanyou': '13f896082e60e4eb73ad54bbdc3d815e586c5b69950260f3b0394086bb8bc1c0',
    'A3_110_BrahmanD': '11c6b17dfcfecccc390f789d521c709ecccc8666a3c24946845c108d625e4f1c',
    'A3_110_BrahmanD_Hanyou': '49e48b42a0b18329e914f79199c0529c7cc5f4e8447460f4613f9cf4b8e637bd',
    'A3_120_RfAmusPk': 'e30c6b3a991230e0ee2c866830c3f5e6e9ab1b9da3861b7349a176458edfbdab',
    'A3_120_RfAmusPk_Hanyou': 'ff2bcb2d836c258f628e0a0f29000f4fdcabc3c45e78f831f7dab805fcf040a9',
    'A3_130_DatesCar': 'a85548f8c74fd11639913597441fb9adf48e230473773293b8bf7e682ffd6935',
    'A3_130_DatesCar_Hanyou': 'ddec3baceb27af4a32b8c2bb2db2d3bff50a6c141418bcd5bde5d65937212e9f',
    'A3_140_Psync_Rm': 'acee03852481ce0cc39b075675a0113376beaafd74832115dcad5925d076bcad',
    'A3_140_Psync_Rm_Hanyou': 'd52b56204f8a9cb7da583fffadf644b366711867b7a3094fa2e771c16c26e340',
    'A3_150_Psync_Rm': 'b6bb3ddbd6e61378af111aedde7b35ba9a9af50e8a3d4b8173b1627a3ad6dd7f',
    'A3_170_Psync_Rm': 'af65ba63c4c029d17699ac84e96a98a925a2447f98ea3d03e7d4ae44ee06de5b',
    'A3_180_Torisira': '8fbf04f96896ad4a36816c706986d8313e38db6a46da3684c320c27bc39e2c1f',
    'A3_180_Torisira_Hanyou': '9cb71e4f1796ccdbfb6cc8552ca00c5201baf2674c8d4cd8a8fb6448c0a5a141',
    'A3_190_Psync_Rm': '0226f8f6685e84173a7c78fe556d2c815809204e9c772e78786fd4cff2b3681e',
    'A3_190_Psync_Rm_Hanyou': 'd52b56204f8a9cb7da583fffadf644b366711867b7a3094fa2e771c16c26e340',
    'A3_200_DatesCar': 'de3cd9853e419bc2f31d2c335cd820429e44a34b2ff7461b4d5b31a62f066d5e',
    'A3_200_DatesCar_Hanyou': 'b04ea7f3d4346507900a54971b5c80d9112953fba473d1b37ef75360ba8cd0e7',
    'A3_210_Date_LDK': 'ac70ccf62947d49b9b115d456d986784800ae23dbdd13e28ee15f160a273f71d',
    'A4_010_Date_LDK': '6572586eaf01558e489027e53dcfdf5c925c459b0ef013fda191de186017dbd1',
    'A4_010_Date_LDK_Hanyou': 'ca03409fe0d863357019e9ceee706dcf50eaca89ac38e8c916e5aa67d7b3aaec',
    'A4_020_AStation': 'ca81eabd1a35d6ce0290c0c943aa401b16cac81f4c1fd5e0792d241f2ed64d49',
    'A5_010_AStation': '223096aea766f4f440f3caa6fc81c913e99495ad3ad48ee7bc7f97649c426fdf',
    'A5_010_AStation_Hanyou': 'ae18c0c2bb4eca73c746c4347312db0a33f1a7d1c6f3e3d15b24213206712dc5',
    'A5_020_JinjaMae': '82b569296c47759ea01de467547d9f07abdc830197b2288d6b3d2136b8377778',
    'A5_030_Torisira': 'd0e745e2368cd0fbc43d53dd8e8e65bf5c51f13f6ec5adfa655bd320b711b3c8',
    'A5_030_Torisira_Hanyou': 'd67abf176902faecece6fc64f2a2fcdea6f988dc9fa1b365439231dd763729bf',
    'A5_040_Psync_Rm': '5fb649dece642db7dad0920fc61280875d59340b137ee9f2c550251583eac3e8',
    'A5_040_Psync_Rm_Hanyou': 'd52b56204f8a9cb7da583fffadf644b366711867b7a3094fa2e771c16c26e340',
    'A5_050_Psync_Rm': '97917efbe3a7b35fbbea9816d0f270ed1b8cd91828b0ba516b0393debc9f9277',
    'A5_070_Psync_Rm': '3691793c91c859301aa5048643e694fe7f3ae868b412a9ea299e652d9e00bdc0',
    'A5_070_Psync_Rm_Hanyou': 'd52b56204f8a9cb7da583fffadf644b366711867b7a3094fa2e771c16c26e340',
    'A5_080_DatesCar': 'adb942fd90208a1880f15463fbe960e93e6a528c682a4d583f62acf3f63889c3',
    'A5_080_DatesCar_Hanyou': 'df4d43cba2c5638d6757dd6cea76959caedc13dcfaab8d66adf5a5ecfa6b8e12',
    'A5_090_Bloom_Pk': '52b6d1ab08ab0f9f60eea418f8cc7e4a04dad939469ca477f53794a574bd4ac6',
    'A5_090_Bloom_Pk_Hanyou': '0e9d05d928f22e9998820abad32b34dab30a60a18da937a1450b471834798f52',
    'A6_010_BossRoom': 'a7531d7cf1a17cb22aea6dd9e1dd3dd1b27c8397d0636503cbcefb78e9ab8cc5',
    'A6_010_BossRoom_Hanyou': '2c62153439c423e75abc917d65d674a575790ec5336c69ca4830ae3dfade4bb3',
    'A6_020_Psync_Rm': 'a0e281a6547ab537ff3beef71d4641c6934c0fc3e93000cfaf41b17f45cfe5ae',
    'A6_020_Psync_Rm_Hanyou': '76d0810919796b88a0353d5a0e0e781ed53ca954c9d4b7ed47a116d208f6884e',
    'A6_030_BrahmanD': '21b93b28dd4b9710ca0e33fcd172eb6e55fcc22fa23013125bf30780eb61daf5',
    'A6_030_BrahmanD_Hanyou': '7d2392e18091dca0a9c36ea78eb678be36e91657b8d1eb92259d9469a3997bc1',
    'A6_040_MarbleBr': '6be4ababe749f75e4ec5a3b59da598b58864da79cf36793bd11ef278a2e4016b',
    'A6_040_MarbleBr_Hanyou': '82b2cb10f65e89a72d4733b599f7aa18b865d201ae80c387f3ba8943a065cd21',
    'A6_050_MaidCafe': 'd48c7529948d89c713774faa9a2a2ec2e7ac916635c39811e0dc5de00f0b551a',
    'A6_050_MaidCafe_Hanyou': 'c89652c114a56e001acf3cf867897f0cebb6ca371e769abddf0f289ce6ea42a0',
    'A6_060_LemLobby': 'aa0dd015dacc393fd61f9b77b9ad0656b573fc4fe7ac3b2e9870ba99955cabaf',
    'A6_060_LemLobby_Hanyou': '9d807bd47d1e131a47ff22ac6ecc431171bc24dddd11ce5ebceecf9ba6da131e',
    'A6_070_Kumakura': '43878b56943777771e1653600f21cd97266a3590124be222352c6f74cf3be8f6',
    'A6_070_Kumakura_Hanyou': 'b9d9091c492b2ae0d41d82602c037de6a71819b40cf0156a3c967bcd0cce7dce',
    'A6_080_SaganLDK': '3916d968f52fd1567f153fd81706fcbf88a99a280daa0448b0a2495d56e9c760',
    'A6_080_SaganLDK_Hanyou': 'be509458831c7e64142e70ef12b57cc9ad105ebe288277f1d87b06688c5489b4',
    'A6_090_DatesCar': 'b76f82958f865ce20c09a5a0896fd29c33b71d2ade371f8ca1c337904a2ca37b',
    'A6_090_DatesCar_Hanyou': '8edfa16fb6e5681c312b05f9235e36dfe0863fe5166550e403ac647b55a52f40',
    'A6_100_StudioDV': '24dc13dbf1d72b8d3868885c67a86e00860b66a77b321054a9cbb89792e2bdfb',
    'A6_100_StudioDV_Hanyou': '1851671b011d4d174c05c8537a49cfac541a9cbf734bbd907b43da920b6bc2f7',
    'AAend_01': '354502c26fa6e82a7db11d26ebea379a8475e983642313e2956e55522eb11866',
    'AAend_02': 'fd63f1aca9b0dd9c5b9033a639492f1e68d917fa866a047adce6e6ccc7007730',
    'AAend_03': '0b9cd94e0a152f37948adcefb0ba970159a2b872704e235e4c36f1c3f9eb61b2',
    'AAend_04': '9eef415fa3f0ee08fdad7b514379ea982ed1641732c70f24f60248af2b3395ac',
    'AAend_05': '6421ecf0d83fc432a6e983f8b05bf434c744ab648de7943562fa0129f322acb7',
    'AAend_06': 'e4070c1a7f4b058b3f47f21821600a6c42ab4a478756634f0658933c3301258d',
    'AAend_06_B': '3d5b1e3fafc88bf9c64eb06af95b6c2f347e64fe666f6d9c3fad9e5fc8958b4b',
    'AAend_07': 'fd63f1aca9b0dd9c5b9033a639492f1e68d917fa866a047adce6e6ccc7007730',
    'AAend_08': '4297ad2eb1144bbf01a566b1ecada45d5c166a6261cbf3e99109065bd800d778',
    'AAend_08_B': '0da83f70d8fe473b8ab47bb4290409484223de5e96496e22414b77fb0a644d6e',
    'AAend_09': '973e8589c6555bddf2745d1d0dd20c51e112ecc663f56bfb1ffb89f69113558d',
    'AAend_10': 'da4907c936b1270e0d30393882a45df0eb0ff9b86af89736e9b2d81d2cb6f422',
    'ChapterId': 'a75758e1c4c3ef75c54dfec977ec987df41c04d9503454815a9501c2f37105b1',
    'CharacterId': 'd66988850a51156994e434e9a810c9881ee35d1de1371e0aeab1a399e78d128c',
    'DateId': '029133fbc9f18f06c799db230f827f65c6d5575fdcd34c6cb871073b784afe51',
    'E1_escape': '07381208e72e1abc80e3bd8eb118a9161f945797b2845afc5c4870a729d91551',
    'E2_escape': 'dae070395752ddb874410e053ece44ad992c65bd25098c2e146638358eca81f0',
    'E3_escape': 'ce1e356583d2692d935a70d293c14712a0ea81395b840e82e4249d6fb7ddc6f5',
    'E4_escape': 'dd48dde8b0d612a14b149a7e49d13cd2cbd46f0642959084d5a822a79666e086',
    'E4_escape_outa': '1088d4f0d1fc753887c2fdb74d9d8f77d9612f100c41b964c0e74dd612af1e5c',
    'LocationId': 'eae2384f794baf02514a72edf227adf2cce04259ef1ae95661efd0ce719502e4',
    'PsyncA_Announcement': '59fb899b0d7d8ac43dda513aa9f03aada0e6977658b9ab65ffd0ffcac5f32525',
    'PsyncA_Common': '73291f27d4753e4b0c8822b25e11d5b6bc5ddf937b2bd4d6d94fc1424549f883',
    'PsyncA_ItemDetailId': '830e11f0bb9fb7889da9dd116e1aba723f686cac7ad8bd92299be88b07258dd2',
    'PsyncA_ItemId': '25515d209f7865f706591a1f8da3042df66f6c045ae3236e0f95c0c040cab30d',
    'PsyncA_NodeTable_1': '07aebcf438f0778a0f5ace7e0e92eb5caaa5332ff43ee052a02529f22043d276',
    'PsyncA_NodeTable_2': '7194d90f3353ac2eb5b78e21f2fee586396e86d8a5383a6a526b873a6b48b2ec',
    'PsyncA_NodeTable_E4': 'e9fab30d5325b07aa8e7e162367246a23c920f564f1515e8c0d4215b6b522ddb',
    'PsyncA_NodeTable_S1': '55189dbcf32a7fd1bd6fddcf4a5eb8b0c09ed240cdeb6e419112cea00e03af73',
    'PsyncA_NodeTable_S2': '31f72be06587ca7d054afbbe863adaf01c900390223f452c30b3323c8104b5a3',
    'PsyncA_NodeTable_S3': 'cfa6081e2f179ff4949ae374c8c4d023d5026eb81a711afadac0124b1905edae',
    'PsyncA_NodeTable_inv': '98f0d8628b2f0c14d933fcec84a6b018b31eab624f206c8fd18abd29497ccde4',
    'PsyncA_QTEId': '68bd629b7a9a88cf21272cd25c602eabaff0f26c773c450482ab0c5e11ff4c64',
    'PsyncA_TutorialId': 'd501bf688f911c4f03bd0a895d981c4624b4afeb1c144bf5b670e6895f7fb70a',
    'PsyncA_mapID': '652340444f71c1329bdc630d57312f815ebea1dd4b78be55ccbba836ce6c73df',
    'S1_somnium': '5f9e5c0378a6641b9917cc31eea50f7b09e2f719c82849da7c75944b34b16538',
    'S2_somnium': '7e0c2e78d374b8a97f0f58c77f95c190e325c932f248e9bae136319acb77e4b7',
    'S3_somnium': '8b335ac4aceb40a5ba384460b0f85cdd4a8c4d331018832d4127009909d85c07',
    'StaffrollText': 'a1c97d4f3e2236f7807187fda852f7ca8d8a01d2a86641dfb5478f47174b4999',
    'SwitchVoice': '89800a878a34130884766475aeb20b393cfce5e44efd404732d6440aadf08e5f',
    'SystemMessage': '362cab8bbeba7cfe7b0701356fb0bb016ef4f42eaa55e6e9f3191f111ad549f5',
    'TitleId': 'e090ce3ae82002bec893ddcf7b42359a92c6cc759a55a24993cc3827cba4e6b2',
    'Trivia': '99bc3f8a6921ef3a5dade8a57219441c94070b39f5e530d58f72ee4349a34b66',
    'bonusmenu_album_ID': 'fa95fadc5b38a2abfd50a15be657fa55bbc1591e673d9d8c892bdfbce43370e3',
    'bonusmenu_another_end_ID': '8d37a48905d3ddebdd5848dd7068445f345704ad7857033eca041b11143ae0cb',
    'bonusmenu_dance_ID': 'b0b62685df583b8e558445102cce72eabe24da96042f6c8cff38f12713499646',
    'bonusmenu_nobel_ID': 'f43717531d8b3489e1d79ec7f98a415a49b8f7af3372b9fd504ae0eb2f20095c',
    'bonusmenu_top_ID': '6f4e3030b894114aef987e8448e02bcaf85d98adead4a6ed46cdbcb78c12fe45',
    'evaluation_ID': '62637d6111bd5499ab0e6f1499c12db1f4a58d435c1e276bad2584ce9466dc85',
    'file_common_ID': 'f0c734848cdd72e9c607c7def81056a5153b41fdfb08dc4cd6907481ddc711ba',
    'file_guide_ID': '7cfd250429caa23ffda730cf5d51402feaa58f37f6e51d203c1e3d3a91d0d78c',
    'file_info_ID': '8d72dc92a498d1b851b78b85fc133f35e98768197c21aa5d9792738a08eef7c9',
    'file_profile_ID': '14d3656b398ec6103d362fbe9654d036f37ed7e7b31abc85465ecd22a4119ecf',
    'file_trivia_ID': 'ba2b0ef0786c7c4374e0aae65eb3310307e4c7cec3db63b8691d6398c2172bb1',
    'flowchart_ID': '6dfa23f85887b488227e9d7e1c81942a49489d87e3b45eba16421263e13f64ae',
    'novel_01': '03df2d4f15fa5f6c24c925eb373a49d293545175c56beb2dbf67dba54e9b71ab',
    'novel_02': '5380879f2ab035b42fd19804fec5806f34eb3f2a5f3e274afc238a364939dbb8',
    'novel_03': 'fb7c698f8225f049b760c342643293d7c98271f99c3e909c47dc72e3590ad2bb',
    'novel_04': '5380879f2ab035b42fd19804fec5806f34eb3f2a5f3e274afc238a364939dbb8',
    'novel_05': 'f1f0e6cd41d0de11472495f91beb504a1cb3dc2234b01e10d25b7e3aae6c0828',
    'optionmenu_options_ID': 'e1935d4f35085cbfa22462d572c46ef962f10106d8308deb017556666204c8b5',
    'optionmenu_top_ID': '51bc7d250402ed2bac317581c792952717aabe9f0eb2f336b4b274ebf3fa3500',
    'saveload_ID': '640b1f0a570ca574f0e340b1e56793b0624f5ae5d513a89797fdaac800a74fea',
}
REORDERED={
    'ja': {'A5_010_AStation': 'e673ed16203ad2b4f88462dad89d3da5d7d78293b135efb1e0800e24a7e57925'},
    'zh_CN': {'A5_010_AStation': 'e673ed16203ad2b4f88462dad89d3da5d7d78293b135efb1e0800e24a7e57925', 'E4_escape': 'fe6917663b3368c093c51a032b3bf36956a365c627443b6fdf781f4eef8b9116'},
    'zh_TW': {'A5_010_AStation': 'e673ed16203ad2b4f88462dad89d3da5d7d78293b135efb1e0800e24a7e57925', 'E4_escape': 'fe6917663b3368c093c51a032b3bf36956a365c627443b6fdf781f4eef8b9116'},
}


class LocalizedMap(AdditionalMap):
    def __init__(self):
        super().__init__()
        for changes in REORDERED.values():
            for key, signature in changes.items():
                self.allowed[signature] = self.allowed[EXPECTED[key]]


class LocalizedText(AdditionalText):
    format_id="vn_nosleep_msgpack:localized-extra-message-text"

    def __init__(self):
        self.base=NativeMap()
        self.base.map=LocalizedMap()

    @staticmethod
    def validate_config(config):
        if dict(config)!=CONFIG:
            raise FormatError("config","Expected the localized label profile")


class LocalizedPackage(AdditionalPackage):
    codec_id="vn_nosleep_msgpack:localized-extra-message-package"
    text_config=CONFIG

    def __init__(self, check=lambda:None):
        super().__init__(check)
        self.format=LocalizedText()

    def validate_context(self,config,*,context):
        NoSleepControlledPackage.validate_context(self,config,context=context)
        if config["language"] not in REORDERED:
            raise GameAssetError("context","Expected a supported localized table family")

    def snapshot(self,sources,config,context):
        baseline,data,projection=super().snapshot(sources,config,context)
        expected=EXPECTED | REORDERED[config["language"]]
        found={m.name:layout(data[m.state.source]) for m in baseline.members}
        if len(found)!=len(baseline.members) or found!=expected:
            raise GameAssetError("variant","Unexpected localized native table layout")
        return baseline,data,projection
