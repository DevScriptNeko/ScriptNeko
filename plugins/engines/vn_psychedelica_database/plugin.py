from .codec import SystemText
from .combined import DatabaseText


def setup(context):
    context.register_format(SystemText(4))
    context.register_format(SystemText(7))
    context.register_format(DatabaseText(4))
    context.register_format(DatabaseText(7))
