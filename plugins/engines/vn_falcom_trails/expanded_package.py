# SPDX-License-Identifier: GPL-3.0-only
"""Opt-in English source package with the second, expanded UI scope."""

from pathlib import PurePosixPath

from . import extended_ui, package, ui_wire


class TrailsExpandedStoryPackage(package.TrailsStoryPackage):
    codec_id = 'vn_falcom_trails:sky-first-english-story-expanded-ui'
    variant = 'trails-sky-en-expanded-ui-v1'
    ui_adapter = extended_ui.TrailsExtendedUiFormat

    @classmethod
    def member_settings(cls, archive, member):
        label = PurePosixPath(member).name
        if archive == package.TABLES and member == f'table_en/{label}' and label in cls.ui_adapter.schemas:
            return {'variant': cls.ui_adapter.variant, 'member': label}
        return package.qualified_member(archive, member)

    @classmethod
    def project_rows(cls, raw, config):
        if config['variant'] == cls.ui_adapter.variant:
            member = config['member']
            rows = ui_wire.display_fields(raw, member, schemas=cls.ui_adapter.schemas)
            return tuple((row.key, row.source, None) for row in rows)
        return package.TrailsStoryPackage.project_rows(raw, config)

    @classmethod
    def format_adapter(cls, config):
        if config['variant'] == cls.ui_adapter.variant:
            return cls.ui_adapter()
        return package.TrailsStoryPackage.format_adapter(config)
