# SPDX-License-Identifier: GPL-3.0-only
"""Compare host dependencies with the exact source of a frozen companion.

The reviewed installers predate the application's extra directory
lease helper (unused by their source) and the last one or four loading GIF
records in the application's asset inventory. The optional builds retain
the previous progress UI, strings and code-only PatchError. The primary
installer also carries repair details and the matching restore messages.
The older bundles also embed the previous journal implementation and build
script. LMRR has its own native module verified by its binding instead.
Keep both sides pinned, including each build's precise inventory.
These comparisons concern source identity only. They do not replace
any receipt, archive, manifest, executable or notice checks.
"""

# Literal data so offline verification need not import code from a release.
# Each value is (size in bytes, SHA-256).
SOURCE_PINS = {
    'src/scriptneko/game_application/native.py': {
        'host': (50650, 'caf56f85b32217895ad10b57803b790a941bd1f43bb669c9d017eac450acee0d'),
        'frozen': (45361, '20dd2536fd1c47b31de5b7adfbec8dc75ef56b76509868f4769dfca50e7fb2b7'),
    },
    'tools/build_game_patcher.py': {
        'host': (21066, 'fdbeeeee13c76f3d43684c2bcee91ab72968ab39cff872e137936a7614d26415'),
        'frozen': (18086, '32d50bbeb4c281520b24000fdb2000dcf1d5baf978283ed7af5825ac67141d39'),
    },
    'src/scriptneko/game_patches/errors.py': {
        'host': (254, '7b2e594481425d9956a03b788f2b360664c1a6b64ea08961a126b44fe9010c54'),
        'frozen': (189, 'bebf546c7e9e2e49868c269cb5798e7ff5c302264e67757ee4782e01d93b48c2'),
    },
    'src/scriptneko/game_patches/runtime_strings.py': {
        'host': (11864, '687f18495bbbb7a65783b9a0c7554fe5b5522d32aee43f4f5e800648b139cec1'),
        'frozen': (10739, '4fdd8b9723503b367f9547f2855584d4dae4af8f9eb3cac0fc0314a7c7164cd4'),
    },
    'src/scriptneko/game_patches/runtime_gui.py': {
        'host': (27287, 'f7c7e7b99feda0f0c21c7572b616df65a5028f615ff054afb92fbbf9e6ae1160'),
        'frozen': (24950, 'f00cefa2528f4d1d841fb670053eee7d5650e556b2fecc9963de4d3ccca00a5a'),
    },
    'src/scriptneko/game_library/paths.py': {
        'host': (24798, '71defa89e56d9d9446b4440c0143228fddc43e435e8d94c5c668e84d4a81d2da'),
        'frozen': (23702, '911d6c18cb9fd3e30d023d5939283583ac9fc352c2f588c257ade8a7b823423a'),
    },
    'docs/licenses/assets.json': {
        'host': (15125, 'a7d335458fa72a860b713a1443039b562fc3e83abb2bf73c1173cb4fdb870454'),
        'before_gifs': (12617, '3b36bab4787dadeefeeacb20643df6f5add7ccfcfe8b248ddff9971ddb723824'),
        'three_gifs': (14461, '4c35d7103d5465854506eccb4b4c51ed2df29f2e26842ab5a0eabf66658eaca5'),
    },
}

# Source fingerprint from the bound build receipt -> frozen asset revision.
COMPANION_ASSETS = {
    'c1e2ee8fe34930955fe13c8d675f22154c6c04d2d3ed99995939866519ac0674': 'three_gifs',  # Distant
    'f22587b19a06720571b97d619cf5cccabf12d2117247adf8522e1a07bb6027a3': 'three_gifs',  # Clockwork
    '01c9f3167e60c7aeff60ae55a193ac785a87b84dd0e0fe65848360c1c1948dd9': 'three_gifs',  # Bustafellows
    'f50a2d654f4e67505905b542f4c768e90a6843c32134710a5fce0b176aefdb33': 'before_gifs',  # Chrono
    '12f0c8a861b1fc0155de5909e2d745258d93e5170e68e88dd0cecdf1264cca11': 'three_gifs',  # Short resize
    '5ad6d67eb8b8d346733fe3b69c2e47a37a707fcf27673ac0c2681a86c120b22b': 'three_gifs',  # NORCO
    'dfccc4f63e7ab3b5d2b100c011a9539c18d17e0614f42f6933deb0af26a7622d': 'three_gifs',  # Nightshade
    'a485bff263c35aea68bb70914e38c5e588c6807edbfa7e59268cb2374cb19973': 'before_gifs',  # LMRR
}


def source_matches(name, frozen, host, fingerprint):
    """Check size and digest records computed from the actual file bytes."""
    pins = SOURCE_PINS.get(name)
    if pins is None or fingerprint not in COMPANION_ASSETS:
        return frozen == host
    revision = COMPANION_ASSETS[fingerprint] if name == 'docs/licenses/assets.json' else 'frozen'
    size, digest = pins[revision]
    host_size, host_digest = pins['host']
    return (frozen == {'size': size, 'sha256': digest}
            and host == {'size': host_size, 'sha256': host_digest})
