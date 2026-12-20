# SPDX-License-Identifier: GPL-3.0-only
from .paired import PairedScene
from .display import DisplayArchive, DisplayScene
from .voice86 import VoiceArchive, VoiceScene


def setup(context):
    context.register_archive_codec(VoiceArchive())
    context.register_format(VoiceScene())
    context.register_archive_codec(DisplayArchive())
    context.register_format(DisplayScene())
    context.register_format(PairedScene())
