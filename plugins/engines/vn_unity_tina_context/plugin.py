from .format import TinaContextFormat

def setup(ctx):
    ctx.register_format(TinaContextFormat())
