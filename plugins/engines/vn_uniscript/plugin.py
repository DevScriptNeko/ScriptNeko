from .cast_story_document import BustafellowsCastStoryPackage, BustafellowsStoryAndNames
from .format import BustafellowsText
from .package import BustafellowsPackage
from .telop import BustafellowsTelop


def setup(context):
    context.register_format(BustafellowsText())
    context.register_format(BustafellowsTelop())
    context.register_package_codec(BustafellowsPackage())
    context.register_format(BustafellowsStoryAndNames())
    context.register_package_codec(BustafellowsCastStoryPackage())
