# SPDX-License-Identifier: GPL-3.0-only
"""Register the format and package for installed OneShot desktop resources."""
from .internal_labels import InternalDesktopLabels
from .native_ui import NativeDesktopResources
from .printable_note import PrintableNoteTemplate


def setup(context):
    context.register_format(InternalDesktopLabels())
    context.register_format(PrintableNoteTemplate())
    context.register_package_codec(NativeDesktopResources())
