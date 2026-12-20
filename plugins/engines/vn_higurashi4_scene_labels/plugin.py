from .combined import Combined, MenuLabel


def setup(context):
    context.register_package_codec(Combined())
    context.register_format(MenuLabel())
