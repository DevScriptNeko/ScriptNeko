"""Register the HFA transport and the separate, opt-in CTD text codec."""
from .archive import HunexHfaCodec
from .ctd import CtdScript


def setup(context):
    context.register_archive_codec(HunexHfaCodec())
    context.register_format(CtdScript())
