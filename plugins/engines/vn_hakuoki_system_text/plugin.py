from .system import SystemText

def setup(context):
    context.register_format(SystemText())
