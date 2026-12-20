# SPDX-License-Identifier: GPL-3.0-only
"""Paired exact stock Japanese SCP and world interface FPAC."""

from pathlib import PurePosixPath

from .world_package import TrailsWorldStoryPackage


class TrailsJapaneseWorldStoryPackage(TrailsWorldStoryPackage):
    codec_id = 'vn_falcom_trails:sky-first-japanese-story-world-ui'
    variant = 'trails-sky-ja-world-ui-v1'
    script_path = 'pac/steam/script.pac'
    tables_path = 'pac/steam/table.pac'
    names_member = 'table/t_name.tbl'
    source_locale = 'ja'

    @classmethod
    def member_settings(cls, archive, member):
        if archive == cls.script_path and member.startswith('script/') and member.endswith('.dat'):
            return {'variant': 'scp'}
        if archive != cls.tables_path:
            return None
        if member == 'table/t_active_voice.tbl':
            return {'variant': 'active-voice'}
        label = PurePosixPath(member).name
        if member == f'table/{label}' and label in cls.ui_adapter.schemas:
            return {'variant': cls.ui_adapter.variant, 'member': label}
        return None
