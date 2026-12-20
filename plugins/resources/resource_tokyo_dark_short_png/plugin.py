from .resize_png_provider import CODEC, TokyoResizePng

def setup(context):
    context.register_image_codec(TokyoResizePng(CODEC))
