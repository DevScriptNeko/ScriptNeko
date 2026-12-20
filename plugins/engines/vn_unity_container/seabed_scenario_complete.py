"""Scoped complete SeaBed scenario append budget; legacy variant stays bounded.

The original CAB plus all translated native UTF-16 objects exceeds the old
32MiB selected sample budget. The explicitly opted-in variant admits128MiB,
below the unchanged generic256MiB member limit. No format guard is widened.
SPDX-License-Identifier: GPL-3.0-only
"""

from .letter_xml_archive import SeaBedScenarioArchive


class SeaBedCompleteScenarioArchive(SeaBedScenarioArchive):
    codec_id = "vn_unity_container:seabed-complete-scenario-archive"
    variant = "seabed-unity2022-complete-scenario-128m-v1"
    max_archive = 128 * 1024**2
