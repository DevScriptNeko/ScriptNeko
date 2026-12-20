"""Public SDK registration only. SPDX-License-Identifier: GPL-3.0-only"""
from scriptneko.sdk import RasterImageCodec
from .archive import AsarArchiveCodec
from .scenario import TyranoScenario
from .apng import NativeApngImage
from .jpeg_png import ElectronJpegPng
from .loader_package import QualifiedChromiumLoaderPackage
from .native_lines import TyranoNativeLines
from .english_ui import TyranoEnglishUi
from .terminal_else import TyranoTerminalElseUi
from .gif_png import ChromiumGifPng
from .mamiya_shell import MamiyaIconImage, MamiyaLauncherArchive


def setup(context):
    context.register_archive_codec(AsarArchiveCodec())
    context.register_archive_codec(MamiyaLauncherArchive())
    context.register_image_codec(MamiyaIconImage())
    context.register_format(TyranoScenario())
    context.register_format(TyranoNativeLines())
    context.register_format(TyranoEnglishUi())
    context.register_format(TyranoTerminalElseUi())
    context.register_image_codec(RasterImageCodec("vn_tyrano_electron:png", version="1.0.0"))
    context.register_image_codec(RasterImageCodec("vn_tyrano_electron:jpeg", version="1.0.0"))
    context.register_image_codec(NativeApngImage())
    context.register_image_codec(ElectronJpegPng())
    context.register_image_codec(ChromiumGifPng())
    context.register_package_codec(QualifiedChromiumLoaderPackage())
