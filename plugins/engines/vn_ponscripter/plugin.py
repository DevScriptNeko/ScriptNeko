"""Engine codecs only. Edition profiles live in independent JSON packages."""
from scriptneko.sdk import RasterImageCodec, SingleFileArchiveCodec

from .archive import NSAArchiveCodec, SARArchiveCodec
from .compressed import NSACompressedBitmapCodec
from .nbz_archive import NSANBZArchiveCodec
from .scenario import UminekoWHScenario
from .narcissu_scenario import PlainPonscripterLiterals
from .counted_tail_bmp import CountedTailBMPCodec

from .opaque_stored import NSAStoredBytesCodec
from .advisory_bmp import AdvisoryBMPCodec
from .wide_indexed_png import WideIndexedPNGCodec
from .ciconia_scenario import CiconiaXor84Scenario
from .ciconia_display_cues import CiconiaDisplayCues
from .ciconia_ui import CiconiaStoryAndReviewedUi
from .answer_arcs_marked_prefix import AnswerArcsMarkedPrefix
from .answer_arcs_exact_menus import AnswerArcsExactMenus


def setup(context):
    context.register_archive_codec(NSAArchiveCodec())
    context.register_archive_codec(SARArchiveCodec())
    context.register_archive_codec(NSACompressedBitmapCodec())
    context.register_archive_codec(NSANBZArchiveCodec())
    context.register_archive_codec(SingleFileArchiveCodec('vn_ponscripter:loose', version='1.0.0'))
    context.register_format(UminekoWHScenario())
    context.register_format(AnswerArcsMarkedPrefix())
    context.register_format(AnswerArcsExactMenus())
    context.register_format(PlainPonscripterLiterals())
    context.register_image_codec(RasterImageCodec('vn_ponscripter:raster', version='1.0.0'))
    context.register_image_codec(CountedTailBMPCodec())
    context.register_archive_codec(NSAStoredBytesCodec())
    context.register_image_codec(AdvisoryBMPCodec())
    context.register_image_codec(WideIndexedPNGCodec())
    context.register_format(CiconiaXor84Scenario())
    context.register_format(CiconiaDisplayCues())
    context.register_format(CiconiaStoryAndReviewedUi())
