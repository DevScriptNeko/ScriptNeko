from .dialogue_packed import HesePackedSpeakerDialogue
from .dialogue import HeseDialogue
from .hesl import HeslArchive
from .hgtc import HgtcBgra
from .hpb import HpbGraphics
from .compact_package import CompactHuneX
from .ui_dialogue import HeseUiTables
from .ui_name_labels import HeseNameEntryLabels
from .hgtc_growth import HgtcGrowingRgba
from .hfnt import HfntPal4
from scriptneko.sdk import SingleFileArchiveCodec
def setup(context):
    context.register_archive_codec(HeslArchive())
    context.register_package_codec(HpbGraphics())
    context.register_format(HeseDialogue())
    context.register_format(HesePackedSpeakerDialogue())
    context.register_image_codec(HgtcBgra())
    context.register_package_codec(CompactHuneX())
    context.register_archive_codec(SingleFileArchiveCodec('vn_hunex_pc:edition-witness'))
    context.register_format(HeseUiTables())
    context.register_format(HeseNameEntryLabels())
    context.register_image_codec(HgtcGrowingRgba())
    context.register_image_codec(HfntPal4())
