from .long_png_stock import CODEC, TokyoOrdinaryStockPng

def setup(context):
    context.register_image_codec(TokyoOrdinaryStockPng(CODEC))
