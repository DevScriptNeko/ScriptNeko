# SPDX-License-Identifier: GPL-3.0-only
"""Separate, staged NekoNovel system localization codecs."""
from scriptneko.sdk import SingleFileArchiveCodec
from .localization_xml import NKLocalizationXML
from .cursor import NKCursorImage
from .scene_plus import NKScenePlus
from .message_box import NKMessageBox
from .direct_counter import NKGalleryPageLabel
from .jpeg_png import NKLosslessJpeg
from .spooled_archive import NKSpooledArchive
from .lucy_pe_resources import PEPictureArchive
from .caffeine_pe_png import CaffeinePeIconPng
from .pe_dib import PEIconCursorDIB
from .nightshade_shell_dib import NightshadeShellDIB

from .indexed_pe_icon import IndexedPEIcon

from .macos_icns import CiconiaMacIcon


from .clockwork_icon import ClockworkIcon
from .clockwork_shell import ClockworkEditDialog, ClockworkShellArchive


def setup(context):
    context.register_archive_codec(ClockworkShellArchive())
    context.register_format(ClockworkEditDialog())
    context.register_image_codec(ClockworkIcon())
    context.register_archive_codec(SingleFileArchiveCodec('vn_nknoevl_extra:loose'))
    context.register_format(NKLocalizationXML())
    context.register_format(NKScenePlus())
    context.register_image_codec(NKCursorImage())
    context.register_format(NKMessageBox())
    context.register_format(NKGalleryPageLabel())
    context.register_image_codec(NKLosslessJpeg())
    context.register_archive_codec(NKSpooledArchive())
    context.register_archive_codec(PEPictureArchive())
    context.register_image_codec(CaffeinePeIconPng())
    context.register_image_codec(PEIconCursorDIB())
    context.register_image_codec(NightshadeShellDIB())
    context.register_image_codec(IndexedPEIcon())
    context.register_image_codec(CiconiaMacIcon())
