from .direct_ui import MusicusDirectUseArchive, MusicusDirectUseUi

def setup(context):
    host = context.host
    check = (lambda: host.invocation.cancellation.check()) if host is not None else (lambda: None)
    context.register_archive_codec(MusicusDirectUseArchive(check))
    context.register_format(MusicusDirectUseUi())
