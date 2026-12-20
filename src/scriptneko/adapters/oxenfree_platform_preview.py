# SPDX-License-Identifier: GPL-3.0-only
"""Admit the native preview for the exact stock OXENFREE JPEG only."""

from hashlib import sha256

from scriptneko.paths import within
from scriptneko.sdk import GameAssetError


OWNER = 'profile_oxenfree_loose_platform_rasters'
PROFILE = (OWNER + ':windows-steam-388880-platform-images', '1.0.0')
PROVIDER = 'resource_oxenfree_platform_rasters'
REFERENCE = {'codec_id': PROVIDER + ':exact-rgb-raster', 'version': '1.0.0', 'config': {'name':'PSP2SessionImage.jpg'}}
PREFIX = 'OXENFREE_Data/StreamingAssets/'
STOCK = {
    PREFIX + 'SaveIcon.png': '3491113bd8f6dfbf9f90d713fa3d5dae326a616ada5d4adb3e45253627db5cb0',
    PREFIX + 'SaveIconVita.png': '30f2f5ecd6e9aa3ade08cd93720b63530eed62ee3be136bd736f2ebd57363fc1',
    PREFIX + 'PSP2SessionImage.jpg': '5b17f78872a739fa0a2274aded3c453bce09bd1115fc9deaceb81dcedda9c8ed',
}
FILES = {
    'plugin.py': '1fc7ffd099ff25cdb12d0ae26d9fa933ff6a107e492d2ff4259eda696e4c5d33',
    'plugin.json': 'c677bfca56dfd06b1e15786ffe88723dd6f57d5a4cc55de322f7b4a48e76ec14',
}


def qualified_oxenfree_platform_jpeg(runtime, workspace, reference):
    profile = workspace.manifest['profile']
    if ((profile['profile_id'], profile['version']) != PROFILE or reference != REFERENCE
            or workspace.native_context.source_locale != 'en'
            or {row['name']: row['sha256'] for row in profile['sources']} != STOCK):
        return None
    provider = runtime.plugins.records.get(PROVIDER)
    if not provider or not runtime.plugins.enabled(PROVIDER):
        return None
    try:
        if not runtime.game_assets.get_image_codec(reference['codec_id'], reference['version']).can_write:
            return None
        implementation = sha256()
        for name, pin in FILES.items():
            path = within(provider['path'], name)
            if not path.is_file() or path.stat().st_size > 128 * 1024:
                return None
            observed = sha256(path.read_bytes())
            if observed.hexdigest() != pin:
                return None
            implementation.update(observed.digest())
        return implementation.hexdigest()
    except (OSError, GameAssetError, ValueError):
        return None
