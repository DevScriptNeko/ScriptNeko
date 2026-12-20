# SPDX-License-Identifier: GPL-3.0-only
from scriptneko.sdk import SingleFileArchiveCodec
from .correspondence import ElizaCorrespondence
from .packedfont_archive import PackedFontArchive, PackedFontPage
from .role_csv import RoleColumnLiterals
from .eliza_chapter_menu import ElizaChapterMenu
from .eliza_role_continuation import ElizaRoleContinuation
from .eliza_typed_continuation import ExactStateContinuations
from .eliza_visibility import ElizaVisibilityRoles
from .texture import Tex1002
from .ui_lookup import ElizaUiLookup
from .qualified_literal_cells import ExactElizaUiLiterals


def setup(context):
    context.register_archive_codec(SingleFileArchiveCodec('vn_zachtronics_text:loose', version='1.0.0'))
    context.register_format(RoleColumnLiterals())
    context.register_format(ElizaChapterMenu())
    context.register_format(ElizaRoleContinuation())
    context.register_format(ExactStateContinuations())
    context.register_format(ElizaVisibilityRoles())
    context.register_format(ElizaCorrespondence())
    context.register_format(ElizaUiLookup())
    context.register_format(ExactElizaUiLiterals())
    context.register_image_codec(Tex1002())
    context.register_archive_codec(PackedFontArchive())
    context.register_image_codec(PackedFontPage())
    from .eliza_cumulative_frja import ElizaCumulativeStory, ElizaCumulativeUi
    context.register_format(ElizaCumulativeStory())
    context.register_format(ElizaCumulativeUi())
    from .eliza_held_voice_recipe import ElizaCumulativeHeldVoiceStory
    context.register_format(ElizaCumulativeHeldVoiceStory())
