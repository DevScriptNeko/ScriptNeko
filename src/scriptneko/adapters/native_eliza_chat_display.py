# SPDX-License-Identifier: GPL-3.0-only
"""Present file-scoped chat prefixes without adding people to the roster."""

from hashlib import sha256
from pathlib import PurePosixPath
from scriptneko.game_assets.workspace import load_workspace
from scriptneko.paths import within
from scriptneko.sdk import FormatError, GameAssetError
from .native_game_binding import validate_import_binding

CODEC = {
    "codec_id": "vn_zachtronics_text:eliza-correspondence",
    "version": "1.0.0",
    "config": {"variant": "eliza-utf8-correspondence-v1"},
}
# Eight physical threads, in filename order. A channel number never identifies a person globally.
THREADS = {
    "holiday-im01.txt": (
        1,
        "937ba73d3b4996d2beea314202d89544f61e6b0fd3a48e758d0e9ecc3ed6b558",
    ),
    "holiday-im02.txt": (
        2,
        "99dd076a623ab366cf1dc86a223bcd2b91c1427a848292d526d5e4456e11da31",
    ),
    "maya-im01.txt": (
        3,
        "fe4971b1002693276b2d1a61a3bba3440b682fe6e12eb19560ed118e4b1e82ed",
    ),
    "maya-im02.txt": (
        4,
        "208fc29e89677e7c4d727387e0b9633ba2fd62c6557089ee0bca61a6d542349a",
    ),
    "soren-tmim01.txt": (
        5,
        "bcb15f821479b4d5772bd0ca866c00ad5f926e3580720659cc80d39c9d09802a",
    ),
    "soren-tmim02.txt": (
        6,
        "1f9d040dbda9cbb1a467ee38921a6c8222496dac6e5a6c6f06dc6eba9f7a5437",
    ),
    "soren-tmim03.txt": (
        7,
        "5abff7679fa8c5cb171d0890f908524f5b0f6a2f2e904c04c026e090b711d759",
    ),
    "soren-tmim04.txt": (
        8,
        "09ae65248934c4aca5ad62a16e6f68a0ecb2ba393bbce19a833a8b84b441cb72",
    ),
}
PROFILES = {
    "en": (
        "profile_eliza_residual_combined:windows-steam-716500-en-typed-story-graphics",
        "1.0.0",
        (
            "e034d95e318774a0a26c3a35cb4d0060819dd1652e2730f7774e536c5a42d462",
            "a3a64738bdbea988e8104df014055a3a6f1402e93e39b122486c58d4f9ef8f3d",
            "26705cbf4df8de8c83ff4d4b5a45f1176d5bbe3d098c90d5081312e47cac8462",
            "928b204d5074b2bc6a5a1fa7df572a04b83d01087635e0b128cfe93a093ac0b1",
            "f12cec4ca085216548f243f31da02d20a802c00045ff9a5c91291a9603d6359a",
            "b816fa1b5c57b2a153af3538045d1214a988c53607645eeb47c057695d1cdc1e",
            "89130b25ea16d726b666111a72f0ea1c8653376c414f4bb79e38537399d61cf6",
            "5a99ef73dcbdc2709e23d75a9bb2b408d3097e927696e954efe96e9fd011cb0d",
        ),
    ),
    "hu": (
        "profile_eliza_residual_combined:windows-steam-716500-hu-typed-story-graphics",
        "1.0.0",
        (
            "221cbde466ae628e7c131d699790fe0de35110b4a62adc197c732d6564af5f76",
            "5adcf755d6f2d39d23549f1f90cd833eddc251e4f2b44760c8a3807f8c78514c",
            "93fdf72863bd9d354ac8bc54f03ff63f335e7be63bd560f6cc6a3e962d5bda79",
            "57a92d805c67184f04286b913ba39b19b9b5367aa967df542d349897cd6074be",
            "6b5773b40315e509af8e14f0774dffa9bbe117b979015858c9729533401ecc04",
            "2bdb85e12601f2e86d921af499fd1b85bfc667851b6dcf790edaabea09476e05",
            "d8e8ed000bd6cb5714f76a41eb03daeed4c83333256ca0261d4ae32e0ff02c71",
            "8d434fc4697ecdb236c82a8e2ad8ce008328b79b59954c333e4250ea98985c00",
        ),
    ),
    "ru": (
        "profile_eliza_residual_combined:windows-steam-716500-ru-typed-story-graphics",
        "1.0.0",
        (
            "2fb26f7bb7a24309bcd4741460bcfc75679b7c75df627a56d0df66c64f34fabd",
            "3a309a194947f5fb4fc294aa7f43e1bc797dd773e63d609677e386db9c0a85cc",
            "50e3e8ccb54ab1b9f83eef9e464b5d7a692af3488889ed51b34415a1f4670452",
            "0c85c63c1e34318c3d85200633b9e19a6deb1527db338f3ab44508209347963f",
            "a0d9c92a434bab71f1e28968aeeb8c803b08cb7e9a44e66e20ff1b8b62698bec",
            "22778677372f5f0ad7296589bb4cdee09dffb11587d8edd71d3a5a5a62cc9815",
            "4714e66d9572de80c6fa77f6b436563de7b033f135402736908252c28cb3dd73",
            "a42f4603608cafc1a604cc154355abb6f86e5860f638162d88936c0c66b579c8",
        ),
    ),
    "de": (
        "profile_eliza_residual_combined:windows-steam-716500-de-typed-story-graphics",
        "1.0.0",
        (
            "570049567adde49ce738d9cc5a9580f676e04352140726cfc0ece9041495fc98",
            "a6c8294f478776e87dcd71ece07aa83ac085fa33f0f0313f43913538397947bd",
            "6188b1c7bc133d489eb4d01e25c176a0cbce7f34aad3d89213e5b5fe313e5e54",
            "2925b7505579db877654d508aa20237fddfad2c087edb3681e32cd9fb91df111",
            "356ff953ea43f86a98aff4db9e57f63c38529aa14665e47d8b2434c2aa5a4845",
            "e5bc5ad61d70ac7b0d703f7e6cbd0d6b8403b3b8aa9ec8c23ed38179733680a0",
            "8769085d8038ead80424a1288708e55171e732670134526979ae1c2f4b6e054b",
            "d5ebf920682bfdc991a53eaf66b0488e84a4cc94f9975209867c3d9be80ac54b",
        ),
    ),
    "es": (
        "profile_eliza_residual_combined:windows-steam-716500-es-typed-story-graphics",
        "1.0.0",
        (
            "251ec45b5d57587608fcae5213b53738e24a1893b2a43e5323fd7f6447e2ada7",
            "410b32a868bae0ef504f78c1f9f94d7c4b5b6fbcc68a7dae52df6216a5f7e0e7",
            "9bccab801bd5341dada5862794f60ff21808d3cd4d4c7580f481f72c145685e0",
            "7b7519498319239324b286386369e4b4f5e9c058dcc395f1bcc365fe4876027d",
            "225c69928b1724ab11a9507a20d8fe492923f43fac651fc351e9a13e76e80101",
            "64177187965e003de498cbaac37b1af357ec6843fd4419ad1c37f1b20b27d331",
            "8bd4cbc37b0a1e6e64d9f95f15ca1abd9ffb2c8b2a3cde467126d714874c0db7",
            "27015275f5ce3fdd6f1d8f67b877a156014a6c42cafe0377d9d5ac9b3b1995c7",
        ),
    ),
    "it": (
        "profile_eliza_residual_combined:windows-steam-716500-it-typed-story-graphics",
        "1.0.0",
        (
            "3d287e735ff90475862ad3b9d01adea497041814ccc4c7efc820d027445c05ad",
            "031f5a09c983756045902d5a7c6089bbdae17d0e0f837b3ae4275e3a0f5e3233",
            "37e481ca85b4d335e09e154925d3cf5683ff1b92fc3f25c674dc64ca70b8d401",
            "f693988dc24108cbbcd48ef0e63e98958b22e6f1995216b8a09b3b82e78c2ee7",
            "c36feb1863ad575e5675b809e9beec5e58fcb3e7a830cff2a5bbf75ee056a176",
            "45dc03410ec665ca741eef1bc6ddc6339431826b05e15d7c18c7c3c223b1d97c",
            "680e00a417e44a17c0084693936c3186d458552e580a8e6fb30e6aef1735b6d5",
            "aa752c6bf3c54a43923f7f8fc995ff19c16da9cc122eed88bf5a97b49dacd60b",
        ),
    ),
    "zh": (
        "profile_eliza_residual_combined:windows-steam-716500-zh-typed-story-graphics",
        "1.0.0",
        (
            "4c1e177a9faa10a825d27851015046bb88c422339db1966307bda2885c5f8f6c",
            "edfcc2ebf92e32963237c01b176d8e2b96768c22310d4a48d76093c53f195664",
            "5b5436915234f0f82a417320b5d0aff8229ccd8c5a8637b2cd730413179d2626",
            "d24c014e696ef13e0a79675ce4b7b9125dd7b3664e016ddd2767e65892f6b7e6",
            "c7cb3e570ae04b96030b53cd8c9ca370e18fa102053a56c2249f86e157adeb88",
            "2356903e6bf4a02a6af8cc1498378f70f4fdc603a1e6813dc6564e88fdb94944",
            "c015fc839f74d08889153232ab28b887d8aca27312d3a0ad9fc6412effe24e95",
            "dfcb75e3b6feea3c96a5daa377fd8b09cb649556217e04c823e1e308b8e6ef9f",
        ),
    ),
    "pt": (
        "profile_eliza_residual_combined:windows-steam-716500-pt-typed-story-graphics",
        "1.0.0",
        (
            "7f18d33f47831372fdd661bc940d4bc192f003f78ac5b5f92b4a4d45dd0739a3",
            "8db7b116de0f7d3c9e6547983a5fef03c8b8d17f11d500262e7fb4f2e8f70b70",
            "5b7c3ddcefce0f22c9488d9194b118230ca05ac8ba4738b80fa3f1147be5b9a2",
            "486004527e5adec76af69b7ef9b48fed456f91f2940c218c15d82614322a91db",
            "71c65fb495a8f25f4f2078adaeb4d90d45e9f677f5d0b7673db75bcde35e9ac2",
            "3fa9c15ea103efb7646ae46c68f0cc62a0852fa8a329275d6d6b19db94843506",
            "c12b98aad1398acef3d6d1823f9e3ee921e4230301c69f30d179b4769d0d3414",
            "87a4f42365fa625481f7b49fd5603449f0da5b4726907f18388194371338b2b0",
        ),
    ),
    "fr": (
        "profile_eliza_held_voice:windows-steam-716500-fr-held-voice",
        "1.6.0",
        (
            "c193f8786837e29db7f90180c5f06b5c78ff5a608213aca992ee16ae878dbec6",
            "173ba6dbc77fc72de88ac151601c2386f073d3f896f90702c1111e390a65211e",
            "d6195855d88af11ee02a8c9eda24e52c73e461255ad631f2c4b700205ff62589",
            "1b8a6a67bae741d11b7784f4c28769980f89c7bba1196b64e3663026740281a6",
            "a87f6bef73d430b002df582fced5925871a819b0b20ffbf2b6e09903e408029f",
            "760d77f3c7c7984a0586fc0beb0f4a64651032e4bff2465da62161dd5e90eef8",
            "489fc35bc62cd61b8af3d1f6d7f1b6d8eb41419d0b8afe0e5f2797c9792de7ee",
            "c339198920bdecb3f9f6c498bb1ed2620f53f643d15f391635740343633bdd56",
        ),
    ),
    "ja": (
        "profile_eliza_held_voice:windows-steam-716500-ja-held-voice",
        "1.6.0",
        (
            "b2b40dc6bf3116525ddfd6a1460ee1305e3cc5a45c3baf178352d1a1c5562eea",
            "135022305d27a96f3412ec25377822268e6c28c4e186870f3604d9c995473346",
            "918afc7da413537f462e81231ceedb9df703d92cf4a030333cfbfff64b8fdc54",
            "960959be10ae38b113ac9c0e67f1431020402a056dd9558dd4f200d28237427d",
            "dde996f58e9e5c35acf5a396f251847ec361c8163bc27d11145e03e66f063651",
            "b7e49c76ae097f966f2d3b3bb106b7960c1acecd06598998e9de5465e30ddce6",
            "47f13517f07db9fc1b1b4c961d845f7613e27f85ca76aba7bdad429481f48d62",
            "6c9dea1da8c10fa2e225413832357d4b4be30c209af00c6bf339c774267935a5",
        ),
    ),
}


def labels(raw, registry, member):
    number, expected = THREADS[member]
    doc = registry.parse(CODEC["codec_id"], raw, CODEC["config"])
    lines = [s for s in raw.decode("utf-8").splitlines() if s]
    if not lines or len(lines) != len(doc.units):
        return {}
    order = []
    result = {}
    for i, (line, u) in enumerate(zip(lines, doc.units, strict=True)):
        if (
            line[:2] not in ("0:", "1:")
            or u.key != f"line-{i:04d}"
            or u.source != line[2:].strip()
            or u.speaker is not None
        ):
            return {}
        order.append(line[0])
        result[u.key] = (u.source, f"Chat {number:02d} · {line[:2]}")
    if sha256("".join(order).encode("ascii")).hexdigest() != expected:
        return {}
    return result


class ElizaChatDisplay:
    def __init__(self, runtime):
        self.runtime = runtime

    def __call__(self, project, rows):
        keys = {
            r["file_key"]
            for r in rows
            if r.get("speaker") is None
            and not r.get("speaker_contexts")
            and isinstance(r.get("file_key"), str)
            and r["file_key"].rsplit("/", 1)[-1] in THREADS
        }
        if not keys:
            return
        try:
            identity = project.metadata["_game_assets_import"]
            imports = self.runtime.game_asset_projects
            job = imports._load(identity)
            if job.get("state") != "ready":
                return
            loc = job["intent"]["source_locale"]
            profile_id, version, pins = PROFILES[loc]
            if (
                job["profile"]["profile_id"] != profile_id
                or job["profile"]["version"] != version
            ):
                return
            workspace = load_workspace(
                within(imports._directory(identity), "workspace")
            )
            validate_import_binding(job, workspace, project)
            result = {}
            for asset in workspace.manifest["assets"]:
                if (
                    asset["kind"] != "dialogue"
                    or asset["document_path"] not in keys
                    or asset["codec"] != CODEC
                ):
                    continue
                member = asset["member_name"]
                if (
                    member not in THREADS
                    or asset["source_name"] != f"Content/emails/{loc}/{member}"
                ):
                    continue
                number, _ = THREADS[member]
                expected = pins[number - 1]
                if asset["native_sha256"] != expected:
                    continue
                with within(workspace.root, asset["document_path"]).open("rb") as f:
                    raw = f.read(128 * 1024 + 1)
                if len(raw) > 128 * 1024 or sha256(raw).hexdigest() != expected:
                    continue
                result[asset["document_path"]] = labels(
                    raw, self.runtime.templates.registry, member
                )
            for row in rows:
                if row.get("speaker") is not None or row.get("speaker_contexts"):
                    continue
                label = result.get(row.get("file_key"), {}).get(row.get("unit_id"))
                if label and label[0] == row.get("source_text"):
                    row["speaker_contexts"] = [
                        dict(
                            speaker=label[1],
                            event_sheet=PurePosixPath(row["file_key"]).name,
                            action="message",
                            consumer="Chat",
                        )
                    ]
        except OSError, ValueError, TypeError, KeyError, GameAssetError, FormatError:
            return
