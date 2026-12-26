# SPDX-License-Identifier: GPL-3.0-only
"""Pinned basename image lookups in two exact language layouts.

The language path is registered after the base. Exclude direct paths and
unknown archives. Include only reviewed literal and bounded selections.
The one animated sheet retains all nine clips in its fixed-size canvas.
The caller checks the base digest before using the exception, then checks
the language digest during qualification. Keep the base copy excluded.
"""
from hashlib import sha256


_IMAGES = {
    # Morgana data_fr.xp3
    ('41dac4252296046d31b1d7085d74a4dcf92c27e84662458ba7c274c98ee3769f',
     '61fcf864bab560ab349e747d26d87ece751b9ffe5408a742ae8d980b6401a976'): frozenset({
        '198d04d99ebe5e87280585dbc877fb7b4ee3e6cb91e59e7642ee32e2a23a0890',
        '185e94d19283d410fe8dcc31cfa05e7426f9c462899bc12261c0fa49926fe580',
        'c735d4ac4f8c4a62ae4fab975f4678a819375495bcc01a8c55b6aba1aa8daa40',
        '47b77ecbe6fb9fd19491680aef847a876ea2f4489cdda33d563ebf7d69fe5b64',
        '69d9e5cb4ab834783e3f8b906ca6fcd0c928afef04b7272a11e4216e67894489',
        '6a7d5969427d28adf7c521be6cdac0a10eded7b77efacc926e593e5a21156168',
        '6e39c1ac9299a61fb8f3a79020f84df20d78f5c8e6c1f157dc9f8db8789041af',
        'f8be4ebc67a6fd6afb89e4b8d2b3ab9069721321dbae2734b76c68396d61d399',
        '70b7270a0504c263b4d4da94e2769d869a4db9276b1a2cffdfb92a7e7d2a497f',
        'd10701a9fd40d50a8d7b206733f44392b9ac29677f1924aae54e0e4ec4fcb185',
    }),
    # Morgana data_it.xp3
    ('41dac4252296046d31b1d7085d74a4dcf92c27e84662458ba7c274c98ee3769f',
     '615b33c2da2f177058a77f119f38e81bb14180e7187c2cba84438822c98e1fba'): frozenset({
        '198d04d99ebe5e87280585dbc877fb7b4ee3e6cb91e59e7642ee32e2a23a0890',
        '185e94d19283d410fe8dcc31cfa05e7426f9c462899bc12261c0fa49926fe580',
        'c735d4ac4f8c4a62ae4fab975f4678a819375495bcc01a8c55b6aba1aa8daa40',
        '47b77ecbe6fb9fd19491680aef847a876ea2f4489cdda33d563ebf7d69fe5b64',
        '69d9e5cb4ab834783e3f8b906ca6fcd0c928afef04b7272a11e4216e67894489',
        '6a7d5969427d28adf7c521be6cdac0a10eded7b77efacc926e593e5a21156168',
        '6e39c1ac9299a61fb8f3a79020f84df20d78f5c8e6c1f157dc9f8db8789041af',
        'f8be4ebc67a6fd6afb89e4b8d2b3ab9069721321dbae2734b76c68396d61d399',
        '70b7270a0504c263b4d4da94e2769d869a4db9276b1a2cffdfb92a7e7d2a497f',
        'd10701a9fd40d50a8d7b206733f44392b9ac29677f1924aae54e0e4ec4fcb185',
    }),
    # Morgana data_pt-br.xp3
    ('41dac4252296046d31b1d7085d74a4dcf92c27e84662458ba7c274c98ee3769f',
     '3f303a6f6cff3be4d9a04e69d208e549b6678b82d63150909985e9fb1a6442af'): frozenset({
        'd17ebc3bf2ebeac94492b29b46683181e5af78b78230af1b180a977e6be05583',
        '70b7270a0504c263b4d4da94e2769d869a4db9276b1a2cffdfb92a7e7d2a497f',
        'd10701a9fd40d50a8d7b206733f44392b9ac29677f1924aae54e0e4ec4fcb185',
    }),
    # Morgana data_ru.xp3
    ('41dac4252296046d31b1d7085d74a4dcf92c27e84662458ba7c274c98ee3769f',
     '1846e8b49d69531430ea437d7cdd472ab7aa95835e2ef95768678aa3145d4e16'): frozenset({
        '198d04d99ebe5e87280585dbc877fb7b4ee3e6cb91e59e7642ee32e2a23a0890',
        'd782141fbc585e9dc4b1be9bf294f97ca729465da1a73dcc35ad70fa8ac6b496',
    }),
    # Morgana data_zh.xp3
    ('41dac4252296046d31b1d7085d74a4dcf92c27e84662458ba7c274c98ee3769f',
     'f7270c467dc7814a946c0dc0e000d7826f4ff747ab85a541d2c2d9dd9720cb17'): frozenset({
        'c4558e8187029a450f7c762d46c99e9c5c597bb63439517d3e517187bd187b6d',
        'd17ebc3bf2ebeac94492b29b46683181e5af78b78230af1b180a977e6be05583',
    }),
    # Requiem data_zh.xp3
    ('45e0b87e70862434538131b85c9c54871c268598193aab533a0365278515cffd',
     '297cdd16c7318343878036277a54d49e27299ee26c7bcf180a30aa441d6e6e41'): frozenset({
        '198d04d99ebe5e87280585dbc877fb7b4ee3e6cb91e59e7642ee32e2a23a0890',
        'c4558e8187029a450f7c762d46c99e9c5c597bb63439517d3e517187bd187b6d',
        'b154795cad41ba4da294545e73c98db97c3fbf70e119362272701495e25a4e51',
        'f8d082baf294f29b5b61b433803f9ceb66fd8d07ef6eabebf75916eaace2b488',
        'ddcd1002ac320316c3ce1eaa8f9ba5491c8e3fca51b0ef8093f442b4f033ed17',
        '3e0c73f17eed35d2eeac5b071c65086a124c7e1f4c3130d140a01b294f96bce0',
        '86e9de29d8d48cd5fcb206e9d1bf03fdf4a5f29e36088352c61e29fab9fe5dd7',
        '5d9847c347401c2884ddfebba6db74e1cb2c53e99080e5c5fa96e03782947857',
        '6ea7b16e30772351049e321ea3746fdf50cc5789c212abc625ec8ed54bde8946',
        '854ee63ece17fb04c55fd5e39a7e9e2d731ef4c64cadc7bee6c5f8ecc3bceea4',
        '83ad379703aba783ae9c4939f370cebf31b73f396b90e5a85186cc7c2d25ed93',
        'bc0348bcc7c81c98c09c92b7ca3c1b20d112bfc72fae2116b8642821b4778735',
        '00b89c57806a3664ef371c366ec5338b8bb4c2c79b7af05cc5191d6548d4769f',
        '0bf1db86633bfd38c89e879183476647cc2ba91e67c5eba58c155738103ae108',
        '0d3d3be4ba60a9420740ad844859986e635555beb1928f9081943362bff287d4',
        '0f3999a66fa20c4e2edfaba1faff1dca3e295ffde8c89ddc89aa2a90ec53349c',
        '19f31058777a0f81c8b9521109de79d7942e96a59989a88ed6787c220085a1b0',
        '203b7efe704fddffe2e14786d7df8f7e302383bc86da41a810508d70d29de010',
        '2cd6e5870a8506735f0054bb7e66801a72cffc84cb0565075a832663d9284230',
        '3384c380b1103bf58442a0d1391b080acf47adf34836f9a77b16652cd9654282',
        '3d3f7cce09c7db0bc3b4c0f64c7d6fe20aab3aa9ff0d87820dd9ce16bad8c3b9',
        '41ee4a6ad352795417a57660ad1ebdf878f923742ff639274f5c2526ac5309bd',
        '440ff8dd68bcab125511c02d38b46d8f442d34458f6f3f48501744d488694be7',
        '459aae7ff0abb00e7fb2fab051273b53cd3046a0e6523e1283d11df76d52b332',
        '4a856ad71e7b2b495058b7bc09c32248a84e952e01bf590f8cc08b94eb0d5ff3',
        '4d5d47444aeb1902eb663271420ef568ba7b074219b9f709e4346de640cbc754',
        '554f28db1255a172d4f7be7f940597c0fbd4139176bc2b8414f3b6546768ed46',
        '5a98b161404323bca71501a847df1fc752377017c55043188846c52435853a68',
        '5ce7c3ee67cc86d3845591289d9a224c109d1920fd083b2f144bf4e8991d4047',
        '630d75927a1f1d8fe0791a40d071d63a191135a0ae982f49bd07d446d630db7a',
        '647c9fd7a610d6b23382d44f3a06a2afde91f734ebbc7f76dafb9e9343f138cf',
        '675548d4c1abb78279aa455bfbf69b5936d889ced1812deb95d506016af13bf1',
        '7021c5f9ee522975ebe3ace4de814546a86c839406954058408f6d3471b34166',
        '73bcd410f8dade5f087249e213bb44c1fcde368b574f20d3704ea5ad7fd02269',
        '815c1389338921bc9a309409c29cebecb611f654121c3dbcbce2771d442c8277',
        '9344044b93803b393b77ab9835d2318c57e02c11b89b9a4b80129832ed4a7db6',
        '949b6d28cf3159c1dd6f84801e2047fd2a07ba87d3e6b5027db360e7bf58bcfa',
        '955a12265cd7b14ff1797d8736da87fb6eef06a9b819fbb390a3666431e19196',
        '99e3c5466f579e275b2698984c1b5e3f8f1832a3e5a88f8ca791fcfe7c344ba0',
        '9ae5f77d53764e351918501b9bbf3bf6302ec7f3d1235a22cf403680126a5185',
        'a052a2c8d74ae40ecd6bfca0f90ac58e28c1931565e93b53258af72ea2cf8ca4',
        'a5d13157fe046fac5029ede11e1b6fe7aa414c22f486323089224b212f361c83',
        'a70d30319a3dfa4c25a531d5d9ba5b492543400b8b928edef65fb281d7f2b83d',
        'aaa312586c78da818014e5ded274e864b7d74289fc67d672dfc607be7a8a8ce7',
        'b3794f6c76683db666a1708fb11682d0ee9c33b05b6eac05d188bf9a7282022f',
        'bf6f289fb302ce5ded0dfe7b87bf2a4240a0824430382b5c7455574b75ea19ed',
        'c106be2ae9eeebae4066ea4884fe65a9ce070aa8fc1149844076351e46086378',
        'c779dda608cce1108dcfae6cf933fc2a205c9576119fbc5f9aa16b00cbc8476b',
        'cafe44c9caa1dde9510b88da5948a8ded42871ee6381db67afd7e84a773bd7f4',
        'cff4e0002c1e66596b57776629228d5a1fd3ebc7ce4be7346c7f8c3965e18a73',
        'd0a94b659c0a9856207d00a32bf7a0ca12e8a6b947c0d62a7d71ed4b12a4a3f5',
        'd3fe6611672239e759d3a00d739b1df8f5a3d680e9ecbe41fc417de5667e6e30',
        'd54c946e540ba2fccc05e427d2c0dbe568f1cd88a8d401b557a385ec4cc0bb69',
        'da70735703cc80c63cb76366de5f968b23b981a66b8b34c7807276b64f6e706f',
        'db330d8cd8c65110ad0a440d32b20e4ba608a09fcbe844fe6e2ddd9284134a82',
        'dfb9bf3e22018c929fc05b895f8477e686ec5a84d02b1b6e06b06201582e3a3d',
        'e4c21191509d5506bb392f3ecc01bed35f17f903623292c9eab441fc44600d42',
        'e515b0b46152b2e159cdb72f89d4ce49d5f2f672de4d82d0df7b0363573d1489',
        'e8217bcfec38aeeb790c88146135504f503e4de5c93edc6c1d69fcbfbec44db6',
        'e854b3e39253e04113613c2b1320ce1c7c38f15b1d8a9a46634bc0566c05951b',
        'ecfe4257e98f1f27962c018e7fca3c5c8efbd6bc5aedcbd1af97e56cc52a0bc1',
        'f59c5705807611a19211a207c0a7224f9f69c812f116c2dcd1bf4239f3c11a8e',
        'f973b98617a203175acd213c378e1186973a50f2afa9d059ee828063454db41b',
        'fe4f54eb7032625df63b9fc36a65ded7ebdd5cf74326aec47ae9360889ef8cb9',
        'fe8860d1c3d267969e0524d24142d8cc6cd30a4819b271d6a8df71b73e4a861d',
        'fed64be00ed07dfcfe66c1945f13d2c95e0193fc3c100815cd02afe1565add47',
        # History close button via Override.tjs and ExtendedHistoryLayer.tjs.
        '1ac2abd7a05c01d1b11e99f375b289d0a7338f991ae922f9887b9baf767ee044',
    }),
    # Requiem data_fr.xp3
    ('45e0b87e70862434538131b85c9c54871c268598193aab533a0365278515cffd',
     'c96d49052aaf468d6c0c4c59c6aacc3d4d64ae99b36da9b132b70670a05898a1'): frozenset({
        '3384c380b1103bf58442a0d1391b080acf47adf34836f9a77b16652cd9654282',
        '440ff8dd68bcab125511c02d38b46d8f442d34458f6f3f48501744d488694be7',
        '554f28db1255a172d4f7be7f940597c0fbd4139176bc2b8414f3b6546768ed46',
        '675548d4c1abb78279aa455bfbf69b5936d889ced1812deb95d506016af13bf1',
        '70b7270a0504c263b4d4da94e2769d869a4db9276b1a2cffdfb92a7e7d2a497f',
        '73bcd410f8dade5f087249e213bb44c1fcde368b574f20d3704ea5ad7fd02269',
        '955a12265cd7b14ff1797d8736da87fb6eef06a9b819fbb390a3666431e19196',
        '99e3c5466f579e275b2698984c1b5e3f8f1832a3e5a88f8ca791fcfe7c344ba0',
        'c779dda608cce1108dcfae6cf933fc2a205c9576119fbc5f9aa16b00cbc8476b',
        'd0a94b659c0a9856207d00a32bf7a0ca12e8a6b947c0d62a7d71ed4b12a4a3f5',
        'd10701a9fd40d50a8d7b206733f44392b9ac29677f1924aae54e0e4ec4fcb185',
        'e854b3e39253e04113613c2b1320ce1c7c38f15b1d8a9a46634bc0566c05951b',
        'ecfe4257e98f1f27962c018e7fca3c5c8efbd6bc5aedcbd1af97e56cc52a0bc1',
        'fe4f54eb7032625df63b9fc36a65ded7ebdd5cf74326aec47ae9360889ef8cb9',
    }),
}


def localized_images(slots, paths, conflicts):
    if not slots or len(slots) != 2 or not conflicts or "data.xp3" not in slots:
        return None
    base = slots["data.xp3"]
    if base.title not in ("morgana", "requiem") or base.locale != "base":
        return None
    local, = (v for k, v in slots.items() if k != "data.xp3")
    if local.title != base.title or local.locale == "base" or not local.stories:
        return None
    allowed = _IMAGES.get((base.digest, local.digest))
    if not allowed:
        return None
    # Reject extra common, patch or language trees and loose overrides.
    for relative in paths:
        name = relative.casefold()
        if name.startswith("wallpapers/") and name.count("/") == 1 and name.endswith(".jpg"):
            continue
        if (name.startswith(("common", "patch", "data/")) or
                (name.startswith("data_") and ("/" in name or not name.endswith(".xp3"))) or
                name.endswith((".ks", ".tjs", ".asd", ".png", ".jpg", ".jpeg", ".tlg"))):
            return None
    selected = frozenset(n for n in conflicts if n.endswith((".png", ".jpg"))
                         and sha256(n.encode("utf-8")).hexdigest() in allowed)
    if len(selected) == len(allowed):
        return local.path, selected
    return None
