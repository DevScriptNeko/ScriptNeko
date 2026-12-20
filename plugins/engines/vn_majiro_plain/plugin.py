# SPDX-License-Identifier: GPL-3.0-only
from .archive import MajiroV3
from .image import MajiroImage


def setup(context):
    host = context.host
    check = (lambda: host.invocation.cancellation.check()) if host else (lambda: None)
    context.register_archive_codec(MajiroV3(check))
    context.register_image_codec(MajiroImage(check))
