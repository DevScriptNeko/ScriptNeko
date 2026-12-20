"""Private exact SeaBed Unity2019.2 v20 transport, not a public format expansion.

SPDX-License-Identifier: GPL-3.0-only
Wire facts: AssetStudio d158e864b556b5970709c2a52e47944d53aa98a2,
SerializedFile.cs, MIT. Independently implemented shared transport already
handles v20 node hashes/reference types and lacks v21 dependency arrays.
No foreign implementation or game data is incorporated.
"""
from scriptneko.sdk import GameAssetError
from .serialized import SerializedArchiveCodec, VARIANT

UNITY = '2019.2.12f1'
REVIEWED_UNITY = (UNITY, '2019.2.14f1')
CONFIG = {'variant': VARIANT, 'unity_version': UNITY}


class SeaBedSerialized20(SerializedArchiveCodec):
    codec_id = 'vn_unity_container:seabed-private-serialized20'
    admitted_versions = (20,)

    @staticmethod
    def validate_config(config):
        SerializedArchiveCodec.validate_config(config)
        if config['unity_version'] not in REVIEWED_UNITY:
            raise GameAssetError('variant', 'SeaBed v20 requires one of the exact reviewed Unity2019.2.12f1/14f1 players')
