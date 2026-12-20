from .window_caption_sdk import CaptionAndIcons, CaptionText


def setup(context):
    context.register_archive_codec(CaptionAndIcons())
    context.register_format(CaptionText())
