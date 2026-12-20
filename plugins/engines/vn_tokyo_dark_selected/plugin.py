from .package import TokyoSelectedPackage
from .selected_format import SelectedXML

from .slot_package import TokyoSlotLabels, TokyoSlotPackage

from .short_png import CODEC, TokyoShortPng

from .audited_short_png import CODEC as AUDITED_PNG, TokyoAuditedShortPng

def setup(context):
    context.register_package_codec(TokyoSelectedPackage())
    context.register_format(SelectedXML())
    context.register_package_codec(TokyoSlotPackage())
    context.register_format(TokyoSlotLabels())
    context.register_image_codec(TokyoShortPng(CODEC))
    context.register_image_codec(TokyoAuditedShortPng(AUDITED_PNG))
