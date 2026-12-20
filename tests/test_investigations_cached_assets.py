# SPDX-License-Identifier: GPL-3.0-only
from tests import test_investigations_all_assets as fixtures
from plugins.vn_unity_container.investigations_cached_assets import InvestigationsCachedAllAssets


class CachedCompleteMixedNativeGroup(fixtures.CompleteMixedNativeGroup):
    # Reuse the actual normal SDK mixed text/image/catalogue fixture, including
    # byte-exact no-op, positive/zero native CRCs and all four readonly loaders.
    package_type=InvestigationsCachedAllAssets
