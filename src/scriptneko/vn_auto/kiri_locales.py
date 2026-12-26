"""Identify the ordinary XP3 localized layouts supported by the bundled archive reader."""
from dataclasses import replace
from hashlib import sha256

from scriptneko.game_assets.contracts import GameAssetError, MAX_ARCHIVE_BYTES
from scriptneko.game_assets.registry import _ReadOnlyStream
from scriptneko.game_library.paths import file_identity, open_readonly
from . import kiri_stock
from .model import Container

_NORA_LANGUAGES = ('ja', 'en', 'zh-CN', 'zh-TW')
_MORGANA_UI = {
    'morgana': {
        'base': ('data.xp3', '41dac4252296046d31b1d7085d74a4dcf92c27e84662458ba7c274c98ee3769f'),
        'en': ('data_en.xp3', 'b6948f50afa351e2d48c721f234fafef021bfa0f5ea5ba670a8ebe4cb2639691'),
        'fr': ('data_fr.xp3', '61fcf864bab560ab349e747d26d87ece751b9ffe5408a742ae8d980b6401a976'),
        'it': ('data_it.xp3', '615b33c2da2f177058a77f119f38e81bb14180e7187c2cba84438822c98e1fba'),
        'ja': ('data_jp.xp3', '6d3148d82c6f5df45825a0fa3d4992effc27a63f2e4a0a0f1a4773a0b7b08a79'),
        'ko': ('data_ko.xp3', 'ddb50db70185996f0074aa8e9e108b006eaacf74b5bf17773a986efb13197f14'),
        'pt-BR': ('data_pt-br.xp3', '3f303a6f6cff3be4d9a04e69d208e549b6678b82d63150909985e9fb1a6442af'),
        'ru': ('data_ru.xp3', '1846e8b49d69531430ea437d7cdd472ab7aa95835e2ef95768678aa3145d4e16'),
        'zh-CN': ('data_zh.xp3', 'f7270c467dc7814a946c0dc0e000d7826f4ff747ab85a541d2c2d9dd9720cb17'),
    },
    'requiem': {
        'base': ('data.xp3', '45e0b87e70862434538131b85c9c54871c268598193aab533a0365278515cffd'),
        'en': ('data_en.xp3', 'feed2031c749b3ec7bc51e00c5e4eec47c0f7223c37c4f5a504c98b1db7ea341'),
        'fr': ('data_fr.xp3', 'c96d49052aaf468d6c0c4c59c6aacc3d4d64ae99b36da9b132b70670a05898a1'),
        'ja': ('data_jp.xp3', '6c8d3116c096fdf3fb5945622562ddbbc9fb20841c9a294db37bd2b41216a28d'),
        'ko': ('data_ko.xp3', '2b4a2b8ea805030e6a75f1d7676a622acb3c56672921444867b60185c0ac0825'),
        'zh-CN': ('data_zh.xp3', '297cdd16c7318343878036277a54d49e27299ee26c7bcf180a30aa441d6e6e41'),
    },
}
# Window prompts were checked only on these original language archives.
_MORGANA_WINDOW = {title: dict(entries) for title, entries in _MORGANA_UI.items()}
_HASHIHIME_NAMES = {
    'en': 'f82551dc381c356fc357f139dc085e22394fba2fabd07475a7a6a5fdb6c944c6',
    'zh-CN': 'f43c509b826a8406fdeada5a800f0c6a34b5dbf76367e77e6358a0138cbe2071',
    'zh-TW': '63d3c0563c86206727d2d7ba2bfd3063aec84c92063572ab028903531248adf2',
}
_HASHIHIME_UI = {
    'en': '7f1223bcefab3d6f2f35133c28a9cbac0399fa854bfb70fea08298c260e79217',
    'zh-CN': '22f010ab63cf8d21a8f70ea4a76f7ceb5e8e3df30688ec5a110158e6841393c5',
    'zh-TW': 'c1a471736bc39c5f6bae4e58abbc85c6ff4513d6850a1c64c6f68c0499e66b9a',
}
_HASHIHIME_BASE = 'b9542fdc92284e37a44d24a2db4b9a761bb49b4df83f0e0cd56f5ad6c3c94373'
_NORA = {
    'bgimage.xp3': '371c8ed41478ab2b935299c12c732d20cb94cee539ae77b68972cdba1c50249c',
    'data.xp3': '15a58e7da011206f584155f418831ec7b87af55c95b602e9b591034b19a6cd61',
    'evimage.xp3': 'be04fa08affc88a81d597549f948acb12eb063fdc4f59ecf100d321e971128e2',
    'fgimage.xp3': '5d660520957ccd54e16f2fe4e11438cf7e59efd6d52c48091130e4c6179b9480',
}
_MARCO_LANGUAGES = ('ja', 'en', 'zh-CN', 'zh-TW', 'fr')
_MARCO = {
    'data.xp3': '069a254bb0820863760103c6c128b8ef5b5cb4694cd39774014bddc55c79b1d9',
    'patch.xp3': '4ca3ed4bd878bae4065f1563e1565200ee4d319280ad235a43c87a5f93d2920d',
    'bgimage.xp3': '79c94b1add6f56d35d981404854a817d123a6b4a9b8d941fb6dc15bdc584665f',
    'evimage.xp3': 'bd6c8b44f1b4a49ec82910aab07e3d191b8e96759d4308935a638571c07e9f0f',
    'evimage2.xp3': '5e2f8a6300e1f4a57d1600c54751f2a1f7f5e58f907871284a5b9eba6ff829ed',
    'fgimage.xp3': '9f92a9b200067948edcbd3a73daaba49d0f5871d950db92a51705e23bb82d3d9',
    'others.xp3': '4b4372ddbdc96c5dbde10e26e564dd60d0bcf9be6dd5f8b65cb484d395f48707',
}


def _scn_editions():
    return {
        'marco': (_MARCO, _MARCO_LANGUAGES, 'patch.xp3', {'video.xp3', 'video2.xp3', 'voice.xp3', 'steam.xp3'}),
        'nora': (_NORA, _NORA_LANGUAGES, 'data.xp3', {'voice.xp3'}),
    }


_PATCH_LAYOUTS = {
    'ja': 'e117427bdce1e296e12bcff80dd82ae6bc3f5fa2d3ef59f4eb9c430a88aaa96d',
    'en': 'b70218d44471e1793a1ddf21778090319260d0d8fed9b0123476db2c1caf08ca',
    'zh-CN': 'ef946c324eebbf00898c518679af290e81bd8b0c870b12ebe00907bdc01fdf4c',
    'zh-TW': '7de2715dcf3dc2f8b1e0912e161d110124495acb5c144383edb21b9569168d5f',
    'fr': '74c1c5a0996275675f5dd3c8e396b28402cbd78712c01be6a0da64aa01c9718a',
}


# Per-language filename, original prefix and complete editable rule layout.
# Neither a filename nor an index alone grants the local projection.
_LANGUAGE_LAYOUTS = {
    'plain-hashihime-en-names-v1': (
        'data_en.xp3', '7f1223bcefab3d6f2f35133c28a9cbac0399fa854bfb70fea08298c260e79217',
        '1f7e0d2e20ef4bce9cb2bd18a0d1e91e8baaff76e4817b8eb964dd267f62da27'),
    'plain-hashihime-zh-CN-names-v1': (
        'data_zh_hans.xp3', '22f010ab63cf8d21a8f70ea4a76f7ceb5e8e3df30688ec5a110158e6841393c5',
        '0e01810841801648d5eb6ce8b6786cce233bce11e423cf8d32ebb3eb7c289d03'),
    'plain-hashihime-zh-TW-names-v1': (
        'data_zh_hant.xp3', 'c1a471736bc39c5f6bae4e58abbc85c6ff4513d6850a1c64c6f68c0499e66b9a',
        '4314488b9b7646294bb5b2b6455c1f494454452732dc68f429b86ce83b5f1d42'),
    'plain-morgana-en-window-v1': (
        'data_en.xp3', 'b6948f50afa351e2d48c721f234fafef021bfa0f5ea5ba670a8ebe4cb2639691',
        '87dd9489916661931ea62e75e8428ab21e00b4cd6b57cfca5a7dbf96f15b3e20'),
    'plain-morgana-fr-window-v1': (
        'data_fr.xp3', '61fcf864bab560ab349e747d26d87ece751b9ffe5408a742ae8d980b6401a976',
        'f593d1aab1107a8a55a1c323559777a80ebad63ec33c676101930b65ebf2180c'),
    'plain-morgana-it-window-v1': (
        'data_it.xp3', '615b33c2da2f177058a77f119f38e81bb14180e7187c2cba84438822c98e1fba',
        '9fd90955bf24ee34475fed8a7185a474f2ab86cea9e6a1ec4e6d2d23bfe00b24'),
    'plain-morgana-ja-window-v1': (
        'data_jp.xp3', '6d3148d82c6f5df45825a0fa3d4992effc27a63f2e4a0a0f1a4773a0b7b08a79',
        '6adcee060962291c308d85a03ee636436949c37171eafe51142ab1ec2781c8d3'),
    'plain-morgana-ko-window-v1': (
        'data_ko.xp3', 'ddb50db70185996f0074aa8e9e108b006eaacf74b5bf17773a986efb13197f14',
        '961ac9d2190680b5750a9330a6e4045e5057bb25c15ff4ad9813e96987968688'),
    'plain-morgana-pt-BR-window-v1': (
        'data_pt-br.xp3', '3f303a6f6cff3be4d9a04e69d208e549b6678b82d63150909985e9fb1a6442af',
        '341b138bd7f5925a3a8426d612e48aa85e4e57e5c8cc3d425f12a1ff8d11d7a9'),
    'plain-morgana-ru-window-v1': (
        'data_ru.xp3', '1846e8b49d69531430ea437d7cdd472ab7aa95835e2ef95768678aa3145d4e16',
        'fa24db2fb440a06a8b014524cdc43cfec7366f6d42e2a54e91cb77145e174785'),
    'plain-morgana-zh-CN-window-v1': (
        'data_zh.xp3', 'f7270c467dc7814a946c0dc0e000d7826f4ff747ab85a541d2c2d9dd9720cb17',
        'fe2562b62d5af9e95c1404fa6719f2157bcb4bc074be2160dc1eb89367fc3565'),
    'plain-requiem-en-window-v1': (
        'data_en.xp3', 'feed2031c749b3ec7bc51e00c5e4eec47c0f7223c37c4f5a504c98b1db7ea341',
        'e1a707e8c98722dd466d61f3ad9db30339139a4f5ff4947e4e87f94bd5db8e18'),
    'plain-requiem-fr-window-v1': (
        'data_fr.xp3', 'c96d49052aaf468d6c0c4c59c6aacc3d4d64ae99b36da9b132b70670a05898a1',
        'a0bbf5729da478435caa374f6b3a73ff464cd9d022d92bc81ef7f709ccece5bf'),
    'plain-requiem-ja-window-v1': (
        'data_jp.xp3', '6c8d3116c096fdf3fb5945622562ddbbc9fb20841c9a294db37bd2b41216a28d',
        '313028076018af6e6341de30ec9e38850279e0ecbd196ea970413cabcc156e53'),
    'plain-requiem-ko-window-v1': (
        'data_ko.xp3', '2b4a2b8ea805030e6a75f1d7676a622acb3c56672921444867b60185c0ac0825',
        '5f62e4b8639c133254449f65c66f31f038507187f71054de4566f610ace78155'),
    'plain-requiem-zh-CN-window-v1': (
        'data_zh.xp3', '297cdd16c7318343878036277a54d49e27299ee26c7bcf180a30aa441d6e6e41',
        'dd6a6f69f19438a683c02789761e7a8b63c7f6b16b88188840dcd5277cea952c'),
}


# Full per-language rules including one separately bound macro file.
_NAMES_LAYOUTS = {
    'plain-morgana-en-window-v1': 'd9f2cde3bf57210caa7c9d0cb3a53a12977eea119a0352c6430240a893dff2bd',
    'plain-morgana-fr-window-v1': 'c522ecad695ba3600fc525aacaa4c8041a3483cb11a99426233dd94e61511685',
    'plain-morgana-it-window-v1': 'd9eb3a9b9728273bde023cb07015b1782ad28a611f6255b38ae957b61a70bb93',
    'plain-morgana-ja-window-v1': '2cf96b0dabfbb203de6db9dfe4a0b3e53f730532e16b396f32575b41cbf48155',
    'plain-morgana-ko-window-v1': 'eb2b4770c5bd9c2bc659c1a32c53e238f625b9a602acf94ab07afe5935e04433',
    'plain-morgana-pt-BR-window-v1': '259939b72f0691555ff0b7d63c2f42fe486af9cedcd0ccb1ea712a67be3cff18',
    'plain-morgana-ru-window-v1': '8861f589dca39eec82837fa911c623b7e7dc6d779cd123b11b61650bc3a5dcf8',
    'plain-morgana-zh-CN-window-v1': '93a9091061966f98a2a6d26dc496523065def78836e8c332ebb602689217e8ca',
    'plain-requiem-en-window-v1': 'a70f7f5b270563968c8a6c5e67a98e93b88621ca485034cc0499e243e3b9a10e',
    'plain-requiem-fr-window-v1': 'dd3da52cfd0fd07f28ffb0b5a45c63a7227a84451f4017434e8e0ba9ce59e619',
    'plain-requiem-ja-window-v1': '3c83ac5c21b0392e8767c91a8306ded3e8ca43a24b6c8e1e978bee9962e1da0f',
    'plain-requiem-ko-window-v1': '0ba036ea91d1e51ecff0c535265141e58a8cbb70dd5d2a23969bfb479b27effb',
    'plain-requiem-zh-CN-window-v1': '5e74078eac8af6466cd5abb2667241a88771486f7e48bc1872172256c9dc49ee',
}


def _language_layout(variant, path, rules, legacy):
    from .kiri_reopen import layout
    expected = _NAMES_LAYOUTS.get(variant) if any(
        r.codec and r.codec.config.get('dialect') == 'morgana-names-v1' for r in rules) else legacy
    return bool(expected and layout(path, rules) == expected)


# Revised data.xp3 is a companion only. Pin the complete language and
# image projections, including every excluded name, before creating a plan.
_BASE_LAYOUTS = {
    'local-plain-hashihime-base-en-v1': (
        'plain-hashihime-en-names-v1',
        '15fda4d7b6312259b981b25995b45007802165b99e2ae61652970ac0eb478e66'),
    'local-plain-hashihime-base-zh-CN-v1': (
        'plain-hashihime-zh-CN-names-v1',
        '15fda4d7b6312259b981b25995b45007802165b99e2ae61652970ac0eb478e66'),
    'local-plain-hashihime-base-zh-TW-v1': (
        'plain-hashihime-zh-TW-names-v1',
        '15fda4d7b6312259b981b25995b45007802165b99e2ae61652970ac0eb478e66'),
    'local-plain-morgana-base-en-v1': (
        'plain-morgana-en-window-v1',
        '3ae326e1342d4f2b651127dcbf186251de9dd8a5d8994a666ad08173a54848f2'),
    'local-plain-morgana-base-fr-v1': (
        'plain-morgana-fr-window-v1',
        '55e75ddc7f0a40e584e85de0ce079446fbb5bf00b0e5c8b824912f563f5af234'),
    'local-plain-morgana-base-it-v1': (
        'plain-morgana-it-window-v1',
        '55e75ddc7f0a40e584e85de0ce079446fbb5bf00b0e5c8b824912f563f5af234'),
    'local-plain-morgana-base-ja-v1': (
        'plain-morgana-ja-window-v1',
        '3ae326e1342d4f2b651127dcbf186251de9dd8a5d8994a666ad08173a54848f2'),
    'local-plain-morgana-base-ko-v1': (
        'plain-morgana-ko-window-v1',
        '3ae326e1342d4f2b651127dcbf186251de9dd8a5d8994a666ad08173a54848f2'),
    'local-plain-morgana-base-pt-BR-v1': (
        'plain-morgana-pt-BR-window-v1',
        '4bb0969a141f52d4dbcd7b8032e66844143ec361b7b02fcdd70e61dfc80ba455'),
    'local-plain-morgana-base-ru-v1': (
        'plain-morgana-ru-window-v1',
        'f71e812195c60de5bf9771fb99d87d57f3d16532d595114003af8fc12610154c'),
    'local-plain-morgana-base-zh-CN-v1': (
        'plain-morgana-zh-CN-window-v1',
        'c5f9d34ca6e09c252184523b8189e8b0f2e10af3eb3a0954a7a2fd73d38aa7c0'),
    'local-plain-requiem-base-en-v1': (
        'plain-requiem-en-window-v1',
        '71046a6baba60ee141f5b31727da7359621269f1d8cb1b640d8ccf5d7ca1e14f'),
    'local-plain-requiem-base-fr-v1': (
        'plain-requiem-fr-window-v1',
        'c1c86fc103c699a006e6b8625960b66d34a81c9f32acb728be84a0c676fa82b1'),
    'local-plain-requiem-base-ja-v1': (
        'plain-requiem-ja-window-v1',
        '71046a6baba60ee141f5b31727da7359621269f1d8cb1b640d8ccf5d7ca1e14f'),
    'local-plain-requiem-base-ko-v1': (
        'plain-requiem-ko-window-v1',
        '71046a6baba60ee141f5b31727da7359621269f1d8cb1b640d8ccf5d7ca1e14f'),
    'local-plain-requiem-base-zh-CN-v1': (
        'plain-requiem-zh-CN-window-v1',
        'fed038ac9b92245f524397bef5156f5d0d19f2408d5f7f9a4d25af5a2f579e7b'),
}


def _base_key(slot, source):
    return f'local-plain-{slot.title}-base-{source}-v1'


def _base_proof(slot):
    if not getattr(slot, 'base_track', '') or slot.locale != 'base' or slot.path != 'data.xp3':
        return None
    return _BASE_LAYOUTS.get(_base_key(slot, slot.base_track))


def _base_candidate(root, paths, native, source, check):
    if paths.get('data.xp3') != 'data.xp3':
        return None
    archives = {p for p in paths.values() if p.casefold().endswith('.xp3')}
    for slot in native.locale_inventory():
        if getattr(slot, 'locale', '') != 'base' or slot.path != 'data.xp3':
            continue
        editions = [s for s in native.locale_inventory() if s.title == slot.title]
        if archives != {s.path for s in editions}:
            continue
        # A missing or wrong language may identify the edition, never grant
        # an editable projection. choose() will request a supported language.
        track = next((s.locale for s in editions if s.locale != 'base'), None)
        if not track or _base_key(slot, track) not in _BASE_LAYOUTS:
            continue
        active = source if _base_key(slot, source) in _BASE_LAYOUTS else track
        candidate = _revision(root, replace(slot, base_track=active), source, check)
        if candidate:
            return candidate
    return None


def _restore_base(src, sources, proof):
    from .kiri_reopen import layout
    story_variant, digest = proof
    title = story_variant.split('-', 2)[1]
    pin = _LANGUAGE_LAYOUTS.get(story_variant)
    expected = _HASHIHIME_BASE if title == 'hashihime' else _MORGANA_UI[title]['base'][1]
    story = next((s for s in sources if s is not src), None)
    if (len(sources) != 2 or not pin or not story or src.name != 'data.xp3'
            or not src.sha256 or src.sha256 == expected or set(src.archive.config) != {'variant'}
            or src.archive.codec_id != 'vn_kirikiri:xp3' or src.archive.version != '1.0.0'
            or any(r.kind != 'image' or not r.codec for r in src.rules)
            or layout(src.name, src.rules) != digest or story.name != pin[0]
            or story.archive.config.get('variant') not in (story_variant, 'local-' + story_variant)
            or set(story.archive.config) != {'variant'} or story.archive.version != '1.0.0'
            or any(not r.codec for r in story.rules)
            or not _language_layout(story_variant, story.name, story.rules, pin[2])):
        raise GameAssetError('lineage', 'Expected the complete matching base and language archives')
    return replace(src, sha256=expected, archive=replace(
        src.archive, config={'variant': f'plain-{title}-base-v1'}))


_NORA_RULES = {
    'bgimage.xp3': '637e0951e4f55721eb6d2315c7c7b922de1edec7d7eb50a9ba8a7e179fb685a5',
    'evimage.xp3': 'fa093ff22aa857803ba6252f254c556393d3e93ecc471da6414b8ea7faaee54c',
    'fgimage.xp3': '8176f1372b00549847a65de94a220f9b97fdfed548038e4aaddd2f5991d4612f',
}
# The UI archive uses a second-generation JPEG writer only in a local
# revision. Original projects retain the initial stock-only writer.
_NORA_STORY_RULES = {
    'ja': ('700f5f8cab30b70e38f79c192a34062fd93ef849c795b39efa9990b1a5b3494e',
           '09801271645df96e180354cdb5d84b7a8ae726e36b8989767729ec7bd135ea13'),
    'en': ('5e313e05bc65df76657ed1ff133bf36bc31a86065c39d810ab6471d7b8e17759',
           'd28b94ac7ef78b8863a635027e0001cad35c092e66947799ee09a317244aec23'),
    'zh-CN': ('a616faad869dc7be9eaf0a1ab70ca8acc3be481f689a2eeef40e037ea1520639',
              '2e6bedb05eaddd65d320bed2a0283c8acc268877715e69e5a3da1d4555017a97'),
    'zh-TW': ('08d344c2388e1c77f54cf6f04d780e25067aac29ad5d0ad8416c9f50babe1100',
              'b4b5e1d129632cb47a48d3cb772b8df0a52fe5453f2242ecdfb60950fbd18d3d'),
}


_NORA_LABEL_RULES = {
    'ja': ('ab7c0790f6dabd4f94195447cd7bb7b9522856c861bbe1801ecc7c511edbc0c6',
           '734ff8fb23411ce01914bb35e3fb11e0544dd314d149bef589a3c3b0ed95b1cb'),
    'en': ('7d49d2651408a940232bc9345fcd926f1c1cff800443f87c3536af1e64e58255',
           'ae7819147a1a01d52ae021fdfbb19c7bebe56df5868813259c7fd235908cdfc8'),
    'zh-CN': ('ba513232a3bf0ba388a19280179e7054b045238c8157f2e007bf14fd23a79398',
              'e89f95603363356472fa28b391576253d2223af0dd30f49895038dd3918da871'),
    'zh-TW': ('ad2ee83ffd6161f1139053792dcddbfcd722eb07fe3da782f863da0f90b62ac1',
              'e19c2d9a3a0d69e11f29bffcbb811a428f942af38c020dc22113ded2b5aff3e5'),
}


def nora_labels(sources):
    return any(r.codec and r.codec.config.get('variant') == 'nora-labels-v1'
               for s in sources for r in s.rules)


def nora_revision(variant):
    return type(variant) is str and variant.startswith('plain-nora-') and '-local-' in variant


def _nora_language(sources):
    from scriptneko.game_assets.contracts import GameSource
    from .kiri_reopen import layout

    def require(ok):
        if not ok:
            raise GameAssetError('lineage', 'Expected the complete Nora archive and language plan')

    require(len(sources) == 4 and all(type(s) is GameSource for s in sources)
            and {s.name for s in sources} == _NORA.keys())
    require(len({s.sha256 for s in sources}) == 4)
    layouts = _NORA_LABEL_RULES if nora_labels(sources) else _NORA_STORY_RULES
    language = None
    for s in sources:
        require(s.archive.codec_id == 'vn_kirikiri:xp3' and s.archive.version == '1.0.0'
                and set(s.archive.config) == {'variant'} and all(r.codec for r in s.rules))
        variant = s.archive.config['variant']
        local = nora_revision(variant)
        if local:
            require(type(s.sha256) is str and len(s.sha256) == 64 and s.sha256 not in _NORA.values()
                    and all(c in '0123456789abcdef' for c in s.sha256))
        else:
            require(s.sha256 == _NORA[s.name])
        pin = layout(s.name, s.rules)
        if s.name == 'data.xp3':
            language = next((lang for lang, pair in layouts.items() if pin == pair[int(local)]), None)
            require(language and variant == (f'plain-nora-data-ui-local-{language}-v1' if local
                                             else 'plain-nora-data-ui-v1'))
        else:
            require(pin == _NORA_RULES[s.name] and variant ==
                    'plain-nora-' + s.name[:-4] + ('-local-v1' if local else '-v1'))
    return language


_MARCO_ART_LAYOUTS = {
    'data.xp3': 'dc4c0f85e973dd4f3678dee41b1afd8fe9b7f90d5df99c65228bb8f90d8dce20',
    'bgimage.xp3': 'f1ef074184b26b5831e740303a90e4016485e58c56ea54fd0f7b1b15576032db',
    'evimage.xp3': '68fc3b9ec036223b306c5c6e60bee3b84ca8179229cfe98d7cf7781fc5821bde',
    'evimage2.xp3': '73552955776ebf47897aaf5c94cf771bf552249dbe8bdac3496f64a5c63cd605',
    'fgimage.xp3': '876ceddc41add89fe592ebb0d04867b27045bef997065a90d2a1e058a2942e8a',
    'others.xp3': 'ada6dab3ddfc0841c687702f105a013d31a57ceecb44f5c309399f364be129de',
}
_MARCO_DATA_LAYOUT = '3bea3b31e28d40555d94cf0555c3c73d8d2b55463bff36c58413cb3ed39a22f9'


def marco_art_revision(variant):
    return type(variant) is str and variant.startswith('plain-marco-') and variant.endswith('-local-v1')


def _marco_language(sources):
    from scriptneko.game_assets.contracts import GameSource
    from .kiri_reopen import layout

    def require(ok):
        if not ok:
            raise GameAssetError('lineage', 'Expected the complete Marco language and artwork plan')

    require(len(sources) == len(_MARCO) and all(type(s) is GameSource for s in sources)
            and {s.name for s in sources} == _MARCO.keys())
    language = None
    seen = set()
    for s in sources:
        require(s.archive.codec_id == 'vn_kirikiri:xp3' and s.archive.version == '1.0.0'
                and set(s.archive.config) == {'variant'} and all(r.codec for r in s.rules)
                and type(s.sha256) is str and len(s.sha256) == 64 and s.sha256 not in seen
                and all(c in '0123456789abcdef' for c in s.sha256))
        seen.add(s.sha256)
        name = s.archive.config['variant']
        pin = layout(s.name, s.rules)
        if s.name == 'patch.xp3':
            language = _patch_language(s)
            if not language:
                require(name == 'plain-marco-patch-v1' and s.sha256 == _MARCO[s.name])
                language = next((lang for lang, digest in _PATCH_LAYOUTS.items() if digest == pin), None)
            require(language)
            continue
        local = marco_art_revision(name)
        stem = 'data-ui' if s.name == 'data.xp3' else s.name[:-4]
        require(name == 'plain-marco-' + stem + ('-local-v1' if local else '-v1'))
        require(s.sha256 not in _MARCO.values() if local else s.sha256 == _MARCO[s.name])
        expected = _MARCO_DATA_LAYOUT if local and s.name == 'data.xp3' else _MARCO_ART_LAYOUTS[s.name]
        require(all(r.kind == 'image' for r in s.rules) and pin == expected)
    return language


def _scn_choice(root, paths, native, source, check, result, title):
    # A revision keeps the whole installation layout, even if only one
    # member in one archive changed. Never assemble unrelated subsets.
    archives = {p for p in paths.values() if p.casefold().endswith('.xp3')}
    expected, languages, _, ancillary = _scn_editions()[title]
    if archives != expected.keys() | ancillary:
        return None
    slots = {s.path: s for s in native.locale_inventory() if s.title == title}
    if {p: s.digest for p, s in slots.items()} != expected:
        return None
    changed = False
    for path, slot in slots.items():
        with open_readonly(root, path) as stream:
            size = file_identity(stream)['size']
        if size == slot.size:
            continue
        edited = _revision(root, slot, source, check)
        if edited is None:
            result.issues['roundtrip'] += 1
            return {}
        slots[path] = edited
        changed = True
    if not changed:
        return None
    result.engine = 'KiriKiri'
    if any(p.casefold().endswith(('.ks', '.tjs', '.scn')) for p in paths.values()):
        result.issues['ambiguous'] += 1
        return {}
    result.languages.update(languages)
    if source not in languages:
        result.issues['language_variant' if source else 'source_language'] += 1
        return {}
    data = slots['data.xp3']
    if title == 'marco':
        slots[data.path] = replace(data, locale='data-ui-local' if data.revision_of else 'data-ui')
        return slots
    slots[data.path] = replace(data, locale='data-ui-local-' + source if data.revision_of else 'data-ui',
                               stories=125 if source == 'ja' else 124)
    return slots


def _revision(root, slot, source, check, *, original=False):
    """Only route a bounded export containing the entire known original.

    The native reader separately replays all changed records, including the
    requested SCN language. This fingerprint alone never qualifies an edit.
    """
    with open_readonly(root, slot.path) as stream:
        identity = dict(file_identity(stream))
        stock = original and identity['size'] == slot.size
        large = ((slot.title == 'nora' and _NORA.get(slot.path) == slot.digest)
                 or (slot.title == 'marco' and slot.path in _MARCO_ART_LAYOUTS
                     and _MARCO.get(slot.path) == slot.digest))
        limit = min(slot.size + 1024**3, 2 * 1024**3 - 96 * 1024**2) if large else 256 * 1024**2
        if _base_proof(slot):
            limit = min(2 * 1024**3, slot.size + 128 * 1024**2)
        if not stock and not slot.size < identity['size'] <= limit:
            return None
        header = stream.read(19)
        pointer = int.from_bytes(header[11:], 'little')
        if len(header) != 19 or not (pointer == 23 if stock else slot.size < pointer < identity['size']):
            return None
        base = sha256(header[:11] + (23).to_bytes(8, 'little'))
        edited = sha256(header)
        pos = 19
        while pos < identity['size']:
            check()
            block = stream.read(min(1024**2, identity['size'] - pos))
            if not block:
                return None
            if pos < slot.size:
                base.update(block[:slot.size - pos])
            edited.update(block)
            pos += len(block)
        if base.hexdigest() != slot.digest or dict(file_identity(stream)) != identity:
            return None
        if large:
            return replace(slot, locale=slot.locale + '-local', digest=edited.hexdigest(), revision_of=slot.digest)
        if slot.variant in _LANGUAGE_LAYOUTS or _base_proof(slot):
            return slot if stock else replace(slot, digest=edited.hexdigest(), revision_of=slot.digest)
        locale = 'patch-local-' + source if source in _MARCO_LANGUAGES else slot.locale
        return replace(slot, locale=locale, digest=edited.hexdigest())


def _patch_language(source):
    from .kiri_reopen import layout
    variant = source.archive.config.get('variant')
    for locale, digest in _PATCH_LAYOUTS.items():
        if variant != f'plain-marco-patch-local-{locale}-v1':
            continue
        if (source.name != 'patch.xp3' or source.archive.codec_id != 'vn_kirikiri:xp3'
                or source.archive.version != '1.0.0' or any(not r.codec for r in source.rules)
                or set(source.archive.config) != {'variant'} or not source.sha256
                or source.sha256 in _MARCO.values() or layout(source.name, source.rules) != digest):
            raise GameAssetError('lineage', 'Expected the entire reviewed Marco revision plan')
        return locale
    return None


def _extended(slot):
    if slot.title == 'hashihime':
        return replace(slot, locale=slot.locale + '-names', stories=43)
    return replace(slot, locale=slot.locale + '-window', stories=slot.stories + 2)


def _language_file(root, paths, native, source, check, result):
    if len(paths) != 1:
        return None
    path, = paths.values()
    for entry in native.locale_inventory():
        if entry.path != path or entry.title not in ('hashihime', 'morgana', 'requiem') or not entry.stories:
            continue
        slot = _extended(entry)
        proof = _LANGUAGE_LAYOUTS.get(slot.variant)
        if not proof or proof[:2] != (path, slot.digest):
            continue
        local = _revision(root, slot, source, check, original=True)
        if not local:
            continue
        result.engine = 'KiriKiri'
        result.languages.add(entry.locale)
        if entry.locale != source:
            result.issues['language_variant' if source else 'source_language'] += 1
            return {}
        return {path: local}
    return None


def language_file(slot):
    proof = _LANGUAGE_LAYOUTS.get(slot.variant)
    return bool(proof and proof[:2] == (slot.path, slot.revision_of or slot.digest))


def local_variant(slot):
    return bool((language_file(slot) or _base_proof(slot)) and slot.revision_of and slot.revision_of != slot.digest)


def verify_layout(slot, rules):
    from .kiri_reopen import layout
    if (proof := _base_proof(slot)) and layout(slot.path, rules) != proof[1]:
        raise GameAssetError('lineage', 'Incomplete base image projection')
    if language_file(slot) and not _language_layout(slot.variant, slot.path, rules, _LANGUAGE_LAYOUTS[slot.variant][2]):
        raise GameAssetError('lineage', 'Incomplete language archive projection')


def original_slot(slot):
    if local_variant(slot):
        return replace(slot, digest=slot.revision_of, revision_of='', base_track='')
    return slot


def _restore_language(sources):
    restored = []
    for src in sources:
        name = src.archive.config.get('variant', '')
        if type(name) is not str or not name.startswith('local-plain-'):
            restored.append(src)
            continue
        if name in _BASE_LAYOUTS:
            restored.append(_restore_base(src, sources, _BASE_LAYOUTS[name]))
            continue
        stock = name.removeprefix('local-')
        proof = _LANGUAGE_LAYOUTS.get(stock)
        if (not proof or proof[0] != src.name or not src.sha256 or src.sha256 == proof[1]
                or src.archive.codec_id != 'vn_kirikiri:xp3' or src.archive.version != '1.0.0'
                or set(src.archive.config) != {'variant'} or any(not r.codec for r in src.rules)
                or not _language_layout(stock, src.name, src.rules, proof[2])):
            raise GameAssetError('lineage', 'Unexpected translated language archive')
        # Apply the same checks as the original edition after validating the exact
        # reviewed rule set. The actual plan retains the new SHA and local variant.
        restored.append(replace(src, sha256=proof[1], archive=replace(src.archive, config={'variant': stock})))
    return restored


def choose(root, paths, assets, source, check, result):
    """Select one locale and its shared base only. Never merge alternate stories."""
    native = assets.get_archive_codec('vn_kirikiri:xp3')
    if not callable(getattr(native, 'locale_inventory', None)):
        return None
    if set(paths.values()) == {'patch.xp3'}:
        for slot in native.locale_inventory():
            if slot.title == 'marco' and slot.locale == 'patch':
                revision = _revision(root, slot, source, check)
                if revision:
                    result.engine = 'KiriKiri'
                    result.languages.update(_MARCO_LANGUAGES)
                    if source not in _MARCO_LANGUAGES:
                        result.issues['language_variant' if source else 'source_language'] += 1
                        return {}
                    return {slot.path: revision}
        return None
    if 'data.xp3' not in paths:
        return _language_file(root, paths, native, source, check, result)
    for title in ('nora', 'marco'):
        selected = _scn_choice(root, paths, native, source, check, result, title)
        if selected is not None:
            return selected
    revision = _base_candidate(root, paths, native, source, check)
    if revision:
        base = original_slot(revision)
    else:
        with open_readonly(root, paths['data.xp3']) as stream:
            identity = dict(file_identity(stream))
            choices = [s for s in native.locale_inventory() if s.path == 'data.xp3' and s.size == identity['size']]
            if not choices:
                return None
            check()
            try:
                signature = native._native_metadata(_ReadOnlyStream(stream, MAX_ARCHIVE_BYTES),
                                                    variant=choices[0].variant)[2].hex()
            except GameAssetError as error:
                if error.code == 'cancelled':
                    raise
                return None
        matches = [s for s in choices if s.signature == signature]
        if len(matches) != 1:
            return None
        base = matches[0]
    result.engine = 'KiriKiri'
    layout = {s.path: s for s in native.locale_inventory() if s.title == base.title}
    archives = {p for p in paths.values() if p.casefold().endswith('.xp3')}
    editions = _scn_editions()
    if base.title in editions:
        expected, languages, _, ancillary = editions[base.title]
        if (archives != expected.keys() | ancillary or layout.keys() != expected.keys()
                or any(p.endswith(('.ks', '.tjs', '.scn')) for p in paths)):
            result.issues['ambiguous'] += 1
            return {}
        result.languages.update(languages)
        if source not in languages:
            result.issues['language_variant' if source else 'source_language'] += 1
            return {}
        if base.title == 'marco':
            patch = layout['patch.xp3']
            layout[patch.path] = _revision(root, patch, source, check) or patch
        if base.title == 'marco' or (base.title == 'nora' and base.digest ==
                                    '15a58e7da011206f584155f418831ec7b87af55c95b602e9b591034b19a6cd61'):
            layout['data.xp3'] = replace(base, locale='data-ui')
            if base.title == 'nora' and source == 'ja':
                # The single-track PSB contributes one reviewed subset only to JA.
                layout['data.xp3'] = replace(layout['data.xp3'], stories=125)
        return layout
    if archives != layout.keys() or any(p.endswith(('.ks', '.tjs')) for p in paths):
        result.issues['ambiguous'] += 1
        return {}
    result.languages.update(s.locale for s in layout.values() if s.locale != 'base')
    if source not in result.languages:
        result.issues['language_variant' if source else 'source_language'] += 1
        return {}
    selected = {p: s for p, s in layout.items() if s.locale in ('base', source)}
    if base.title == 'hashihime' and base.digest == _HASHIHIME_BASE:
        for path, slot in selected.items():
            if slot.locale == source and slot.digest == _HASHIHIME_UI.get(source):
                selected[path] = replace(slot, locale=source + '-names', stories=43)
    ui = _MORGANA_UI.get(base.title)
    if ui and ui.get('base') == (base.path, base.digest):
        for path, slot in selected.items():
            if slot.locale == source and ui.get(source) == (slot.path, slot.digest):
                window = _MORGANA_WINDOW.get(base.title, {})
                if window.get('base') == ui['base'] and window.get(source) == ui[source]:
                    selected[path] = replace(slot, locale=source + '-window', stories=slot.stories + 2)
                else:
                    selected[path] = replace(slot, locale=source + '-ui', stories=slot.stories + 1)
    for path, slot in selected.items():
        proof = _LANGUAGE_LAYOUTS.get(slot.variant)
        if proof and proof[:2] == (path, slot.digest):
            selected[path] = _revision(root, slot, source, check) or slot
    if revision:
        selected[base.path] = revision
    return selected


def _nameplate_rules(rules, code):
    # Script paths and original display-caption identities come from the
    # exact locale. Pin this projection on plan restoration as well.
    refs = []
    rest = []
    for rule in rules:
        if (not rule.codec or rule.codec.codec_id != 'vn_kirikiri:kag'
                or rule.codec.version != '1.0.0' or rule.excludes):
            raise GameAssetError('lineage', 'Expected literal Hashihime rules')
        if not rule.pattern.endswith('.ks') or rule.pattern == 'scenario/save.ks':
            rest.append(rule)
            continue
        config = dict(rule.codec.config)
        names = config.pop('speakers', ())
        if (config != {'variant': 'hashihime-plain-v1', 'encoding': 'utf-16-le'}
                or type(names) not in (tuple, list) or not 2 <= len(names) <= 25
                or any(type(n) is not str or not n or len(n) > 96 or '\0' in n for n in names)):
            raise GameAssetError('lineage', 'Invalid Hashihime nameplate configuration')
        refs.append('\0'.join((rule.pattern, *names)))
    if (len(refs) != 36 or len(rest) != 7 or not any(r.pattern == 'scenario/save.ks' for r in rest)
            or sha256('\0'.join(sorted(refs)).encode()).hexdigest() != _HASHIHIME_NAMES[code]):
        raise GameAssetError('lineage', 'Changed Hashihime display-name mapping')
    return rest


def stock_language(sources, ids):
    """Bind the language to the checked source, including restored local plans."""
    if not sources:
        return None
    has_display = any(r.kind == 'dialogue' and r.codec.config.get('variant') == kiri_stock._SEVEN_DISPLAY
                      for s in sources for r in s.rules)
    if has_display and (not ids & (kiri_stock.JA_IDS | kiri_stock.SEVEN_EN_IDS)
                        or ids & (kiri_stock.CHRONO_IDS - {'vn_kirikiri:kag'})):
        raise GameAssetError('lineage', 'Seven Days interface requires the corresponding dialogue branch')
    if ids & (kiri_stock.CHRONO_IDS - {'vn_kirikiri:kag'}):
        name, allowed, language = 'chrono', kiri_stock.CHRONO_IDS, 'en'
        rows = [(s.name, r) for s in sources for r in s.rules if r.kind == 'dialogue']
        extra = [(p, r) for p, r in rows if r.codec.config.get('mode') in ('script-effects', 'nameplates', 'chapter', 'script-flags')]
        if extra:
            chapters = any(r.codec.config.get('mode') == 'chapter' for _, r in extra)
            flags = any(r.codec.config.get('mode') == 'script-flags' for _, r in extra)
            routes = kiri_stock.CHRONO_NEW
            if flags:
                if not chapters:
                    raise GameAssetError('lineage', 'Expected Chrono chapter captions with the updated speaker routes')
                routes = routes | kiri_stock.CHRONO_FLAGS
            if chapters:
                routes = routes | set(kiri_stock.CHRONO_PAGES)
            if len(extra) != len(routes) or {r.pattern for _, r in extra} != routes:
                raise GameAssetError('lineage', 'Incomplete Chrono speaker caption routes')
            for path, rule in extra:
                expected = kiri_stock.chrono_display(rule.pattern, chapters=chapters, flags=flags)
                if (path != 'Data.xp3' or rule.excludes or rule.codec.codec_id != expected.codec_id
                        or rule.codec.config != expected.config):
                    raise GameAssetError('lineage', 'Unexpected speaker caption route')
        if any(r.codec.config.get('mode') in ('system-string-zh-cn', 'selection-menu')
               or r.pattern in kiri_stock.CHRONO_ZH and r.pattern != 'macro/systemstring.tjs'
               for _, r in rows):
            name, language = 'chrono-zh', 'zh-CN'
            if (len(rows) != len(kiri_stock.CHRONO_ZH)
                    or {r.pattern for _, r in rows} != set(kiri_stock.CHRONO_ZH)):
                raise GameAssetError('lineage', 'Incomplete Chinese extras or mixed story paths')
            for path, rule in rows:
                binding = kiri_stock.chrono_zh_binding(rule.pattern)
                if (path != 'Data.xp3' or rule.excludes or rule.codec.codec_id != binding.codec_id
                        or rule.codec.config != binding.config):
                    raise GameAssetError('lineage', 'Unexpected Chinese extra or speaker route')
    elif ids & (kiri_stock.JA_IDS - {'vn_kirikiri:seven-days-ja-paired-display'}):
        name, allowed, language = 'seven-ja', kiri_stock.JA_IDS, 'ja'
    elif ids & kiri_stock.SEVEN_EN_IDS:
        name, allowed, language = 'seven-en', kiri_stock.SEVEN_EN_IDS, 'en'
    else:
        return None
    # KAG is also used by other games. Never admit a generic script into
    # a Seven Days plan, or a UI projection from the opposite language.
    if name.startswith('seven-'):
        for source in sources:
            for rule in source.rules:
                if rule.kind != 'dialogue':
                    continue
                if rule.codec.codec_id != 'vn_kirikiri:kag':
                    if rule.codec.config.get('variant') == kiri_stock._SEVEN_DISPLAY:
                        raise GameAssetError('lineage', 'Unexpected Seven Days interface provider')
                    continue
                fields = kiri_stock._SEVEN_FIELDS.get(rule.pattern)
                surface = fields[1].get(name) if fields else None
                extended = kiri_stock.save_dialect(name, rule.pattern)
                if extended and rule.codec.config.get('dialect') == extended:
                    if rule.excludes:
                        raise GameAssetError('lineage', 'Unexpected exclusions for Seven Days save fields')
                    surface = extended
                if (source.name != 'data.xp3' or not surface or
                        dict(rule.codec.config) != {'variant': kiri_stock._SEVEN_DISPLAY, 'dialect': surface}):
                    raise GameAssetError('lineage', 'Unexpected Seven Days interface language or member')
        allowed = allowed | {'vn_kirikiri:kag'}
    if not ids <= allowed:
        raise GameAssetError('lineage', 'Mixed source languages or unrelated XP3 scripts')
    for s in sources:
        kiri_stock.validate(name, s.name, s.sha256)
    return language


def _nameplate_slots(sources):
    for source in sources:
        variant = source.archive.config.get('variant')
        pinned = (type(variant) is str and variant.startswith('plain-hashihime-')
                  and variant.endswith('-names-v1'))
        plates = [r for r in source.rules if r.codec and r.codec.config.get('variant') == 'hashihime-plain-v1'
                  and 'speakers' in r.codec.config]
        if (pinned != bool(plates) or any(r.kind != 'dialogue' for r in plates)
                or pinned and (set(source.archive.config) != {'variant'} or source.archive.version != '1.0.0')):
            raise GameAssetError('lineage', 'Expected the original Hashihime nameplate slot')


def localized_language(sources):
    if any(marco_art_revision(s.archive.config.get('variant')) for s in sources):
        return _marco_language(sources)
    if nora_labels(sources) or any(nora_revision(s.archive.config.get('variant')) for s in sources):
        return _nora_language(sources)
    sources = _restore_language(sources)
    _nameplate_slots(sources)
    for src in sources:
        variant = src.archive.config.get('variant', '')
        if any(r.codec and r.codec.config.get('dialect') == 'morgana-names-v1' for r in src.rules):
            pin = _LANGUAGE_LAYOUTS.get(variant) if type(variant) is str else None
            if (not pin or pin[:2] != (src.name, src.sha256) or set(src.archive.config) != {'variant'}
                    or src.archive.version != '1.0.0' or any(not r.codec for r in src.rules)
                    or not _language_layout(variant, src.name, src.rules, pin[2])):
                raise GameAssetError('lineage', 'Expected the complete original speaker-name projection')
    variants = [s.archive.config.get('variant', '') for s in sources]
    if any(type(name) is not str for name in variants):
        raise GameAssetError('lineage', 'Invalid XP3 source variant')
    for title, (expected, allowed, story, _) in _scn_editions().items():
        prefix = f'plain-{title}-'
        script = f'{title}-plain-v1'
        script_types = ((script, 'marco-ruby-v1') if title == 'marco'
                        else (script, 'nora-matched-ja-v1') if title == 'nora' else (script,))
        if not (any(v.startswith(prefix) for v in variants) or any(
                rule.codec.config.get('variant') in script_types for s in sources for rule in s.rules)):
            continue
        languages = set()
        for s, variant in zip(sources, variants):
            if title == 'marco' and (language := _patch_language(s)):
                languages.add(language)
                continue
            ui = s.name == 'data.xp3' and variant == f'plain-{title}-data-ui-v1'
            if (s.name not in expected or s.sha256 != expected[s.name]
                    or s.archive.codec_id != 'vn_kirikiri:xp3'
                    or (not ui and variant != prefix + s.name[:-4] + '-v1')):
                raise GameAssetError('lineage', 'Unexpected SCN source')
            for rule in s.rules:
                if rule.codec and rule.codec.config.get('variant') == 'nora-atlas-local-v1':
                    raise GameAssetError('lineage', 'Local Nora atlas outside a reviewed revision')
                if rule.codec and rule.codec.config.get('variant') in ('nora-ui-cursor-v1', 'marco-ui-cursor-v1'):
                    if (not ui or rule.codec.config['variant'] != f'{title}-ui-cursor-v1' or rule.kind != 'image'
                            or rule.codec.codec_id != 'vn_kirikiri:seven-days-psd-layer-rgba'):
                        raise GameAssetError('lineage', 'Unexpected cursor variant')
                if title == 'marco' and rule.codec and rule.codec.config.get('variant') in (
                        'marco-ui-cursor-v1', 'nora-atlas-v1', 'marco-ui-thumb-v1') and not ui:
                    raise GameAssetError('lineage', 'Unexpected Marco interface artwork')
                if rule.kind == 'dialogue':
                    cfg = rule.codec.config
                    if cfg.get('variant') == 'nora-matched-ja-v1':
                        digest = sha256(rule.pattern.encode('utf-8')).hexdigest()
                        if (title != 'nora' or not ui or cfg.get('locale') != 'ja' or rule.excludes
                                or digest != '8d6f519793ed254fc7819cfdffa1ee3813bf7db7cc79901933ef73ca038ca383'):
                            raise GameAssetError('lineage', 'Unexpected Nora single-track dialogue member')
                    if cfg.get('variant') == 'marco-ruby-v1':
                        digest = sha256(rule.pattern.encode('utf-8')).hexdigest()
                        if (title != 'marco' or cfg.get('locale') != 'ja' or rule.excludes
                                or digest != '3cf50ece573b5d81b8c2ed06afb5c63b1aa4a1877de8f19e291ec42447bb89e4'):
                            raise GameAssetError('lineage', 'Unexpected Marco ruby member')
                    if (s.name != story or rule.codec.codec_id != 'vn_kirikiri:kag'
                            or cfg.get('variant') not in script_types or cfg.get('locale') not in allowed):
                        raise GameAssetError('lineage', 'Unexpected SCN script')
                    languages.add(cfg['locale'])
        if (len(set(variants)) != len(variants) or len(languages) != 1
                or len({s.name for s in sources}) != len(sources)):
            raise GameAssetError('lineage', 'Expected one source language in SCN')
        return languages.pop()
    names = [name for name in variants if name.startswith(('plain-morgana-', 'plain-requiem-', 'plain-hashihime-'))]
    if not names:
        return None
    stories = [s for s in sources if any(r.kind == 'dialogue' for r in s.rules)]
    if len(names) != len(sources) or len(stories) != 1 or len(sources) > 2:
        raise GameAssetError('lineage', 'Expected one native language slot and optionally one base')
    variant = stories[0].archive.config['variant']
    prefix = variant.split('-', 2)[1]
    code = variant[len('plain-' + prefix + '-'):-3]
    if prefix in _MORGANA_UI and code.endswith(('-ui', '-window')):
        window = code.endswith('-window')
        code = code.rsplit('-', 1)[0]
        ui = (_MORGANA_WINDOW if window else _MORGANA_UI)[prefix]
        story = stories[0]
        if window and any(r.pattern == 'scenario/macro.ks' for r in story.rules):
            from .kiri_reopen import layout
            expected = _BASE_LAYOUTS.get(f'local-plain-{prefix}-base-{code}-v1')
            if (not expected or expected[0] != variant
                    or not any(r.pattern == 'scenario/macro.ks' and r.codec
                               and r.codec.config.get('dialect') == 'morgana-names-v1' for r in story.rules)
                    or any(s.archive.version != '1.0.0' or set(s.archive.config) != {'variant'}
                           or any(not r.codec for r in s.rules) or layout(s.name, s.rules) != expected[1]
                           for s in sources if s is not story)):
                raise GameAssetError('lineage', 'Expected the speaker-name layout and matching base artwork')
        if (ui.get(code) != (story.name, story.sha256) or code == 'base'
                or any(s.archive.codec_id != 'vn_kirikiri:xp3' or (s is not story
                       and (s.name, s.sha256) != ui['base']) for s in sources)):
            raise GameAssetError('lineage', 'Unknown history tooltip branch')
        prompts = [r for r in story.rules if r.pattern == 'system/MainWindow.tjs']
        if (len(prompts) != int(window) or (window and (prompts[0].kind != 'dialogue'
                or prompts[0].excludes or not prompts[0].codec
                or prompts[0].codec.codec_id != 'vn_kirikiri:kag'
                or prompts[0].codec.config.get('variant') != 'morgana-plain-v1'))):
            raise GameAssetError('lineage', 'Unexpected system prompt branch')
        hints = [r for r in story.rules if r.pattern == 'system/Override.tjs']
        if (len(hints) != 1 or hints[0].kind != 'dialogue' or hints[0].excludes
                or hints[0].codec.codec_id != 'vn_kirikiri:kag'
                or hints[0].codec.config.get('variant') != 'morgana-plain-v1'
                or not any(r.kind == 'dialogue' and r.pattern.endswith('.ks') for r in story.rules)):
            raise GameAssetError('lineage', 'Expected one native history tooltip and its scenarios')
    if prefix == 'hashihime' and code.endswith(('-ui', '-labels', '-names')):
        plates = code.endswith('-names')
        labels = plates or code.endswith('-labels')
        code = code.rsplit('-', 1)[0]
        if (code not in _HASHIHIME_UI or stories[0].sha256 != _HASHIHIME_UI[code]
                or stories[0].name != {'en': 'data_en.xp3', 'zh-CN': 'data_zh_hans.xp3',
                                       'zh-TW': 'data_zh_hant.xp3'}[code]
                or any(s.archive.codec_id != 'vn_kirikiri:xp3' or (s is not stories[0]
                       and (s.name != 'data.xp3' or s.sha256 != _HASHIHIME_BASE)) for s in sources)):
            raise GameAssetError('lineage', 'Unknown Hashihime interface branch')
        if labels:
            rules = [r for r in stories[0].rules if r.kind == 'dialogue']
            if plates:
                rules = _nameplate_rules(rules, code)
            menu = [r for r in rules if r.pattern.endswith('.tjs')]
            expected = {'system/Menus.tjs', 'system/Override.tjs', 'system/MainWindow.tjs',
                        'system/Terms.tjs', 'system/TermsDialog.tjs', 'system/YesNoDialog.tjs'}
            if (len(menu) != len(expected) or {r.pattern for r in menu} != expected
                    or any(r.excludes for r in menu) or not any(r.pattern.endswith('.ks') for r in rules)
                    or any(not r.codec or r.codec.codec_id != 'vn_kirikiri:kag'
                           or dict(r.codec.config) != {'variant': 'hashihime-plain-v1', 'encoding': 'utf-16-le',
                                                       'dialect': 'hashihime-labels-v1'} for r in rules)):
                raise GameAssetError('lineage', 'Expected explicit Hashihime interface and story bindings')
    if (not variant.endswith('-v1') or code not in ('ja', 'en', 'fr', 'it', 'pt-BR', 'ko', 'ru', 'zh-CN', 'zh-TW')
            or any(v not in (variant, f'plain-{prefix}-base-v1') for v in variants)
            or len(set(variants)) != len(variants)):
        raise GameAssetError('lineage', 'Unexpected native language combination')
    return code


def archive_spec(slot):
    if local_variant(slot) and _base_proof(slot):
        return Container('vn_kirikiri:xp3', {'variant': _base_key(slot, slot.base_track)})
    variant = 'local-' + slot.variant if local_variant(slot) else slot.variant
    return Container('vn_kirikiri:xp3', {'variant': variant})
