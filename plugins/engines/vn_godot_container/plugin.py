# SPDX-License-Identifier: GPL-3.0-only
from .batch_archive import GodotBatchArchiveCodec
from .image import LoaderFirstGST2ImageCodec
from .optimized_translation import UntilThenOptimizedTranslation
from .shared_media import register_shared_media

from scriptneko.sdk import Cancellation

from .until_then_s3tc import UntilThenS3TC
from .until_then_webp_la8 import UntilThenWebpLA8, UntilThenWebpUnitMip
from .until_then_webp_large import UntilThenLargeWebp


def setup(context):
    host = context.host
    cancellation = Cancellation(lambda: host.invocation.cancellation.requested) if host is not None else None
    checkpoint = cancellation.check if cancellation is not None else None
    context.register_archive_codec(GodotBatchArchiveCodec(cancellation))
    context.register_image_codec(LoaderFirstGST2ImageCodec(checkpoint))
    context.register_format(UntilThenOptimizedTranslation(checkpoint))
    register_shared_media(context)
    context.register_image_codec(UntilThenS3TC(cancellation))
    for image in (UntilThenWebpLA8, UntilThenWebpUnitMip, UntilThenLargeWebp):
        context.register_image_codec(image(checkpoint))

    from .until_icon import UntilThenWindowsIcon
    context.register_image_codec(UntilThenWindowsIcon())
    from .until_embedded import EmbeddedRGBA
    context.register_image_codec(EmbeddedRGBA())
