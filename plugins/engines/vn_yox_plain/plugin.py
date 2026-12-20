# SPDX-License-Identifier: GPL-3.0-only

from scriptneko.sdk import RasterImageCodec

from .archive import YoxArchive
from .cast_sce import MusicusCastSce
from .cast_display_sce import MusicusCastDisplaySce
from .fixed_ui import MusicusFixedUi, MusicusFixedUiArchive
from .modal_ui import MusicusModalUi, MusicusModalUiArchive
from .sce import MusicusSce
from .voice_settings import MusicusVoiceSettings, MusicusVoiceSettingsArchive

from .voice_routines import MusicusGraphicsVoiceSce
from .musicus_ending_original import MusicusEndingOriginal


def setup(context):
    host = context.host
    check = (lambda: host.invocation.cancellation.check()) if host is not None else (lambda: None)
    context.register_archive_codec(YoxArchive(check))
    context.register_format(MusicusSce())
    context.register_image_codec(RasterImageCodec('vn_yox_plain:bmp'))
    context.register_archive_codec(MusicusVoiceSettingsArchive(check))
    context.register_format(MusicusVoiceSettings())
    context.register_format(MusicusCastSce())
    context.register_format(MusicusFixedUi())
    context.register_archive_codec(MusicusFixedUiArchive(check))
    context.register_format(MusicusModalUi())
    context.register_archive_codec(MusicusModalUiArchive(check))
    context.register_format(MusicusGraphicsVoiceSce())
    context.register_format(MusicusCastDisplaySce())
    context.register_archive_codec(MusicusEndingOriginal(check))
    from .mob_roles import NarratedRoles
    context.register_format(NarratedRoles())
    from .source_roles import SourceRoles
    context.register_format(SourceRoles())
