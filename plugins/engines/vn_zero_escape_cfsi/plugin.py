from scriptneko.sdk import RasterImageCodec

from .archive import CfsiArchive
from .bft_bitmap import ZtdBftBitmap
from .dds import ZtdDds
from .dialogue import ZtdSubtitles
from .english_ui_mo import ZtdEnglishUi
from .ja_cfsi import CfsiJapaneseArchive
from .extended_archive import CfsiExtendedActorArchive
from .flow_fallback import CfsiFlowFallbackArchive, ZtdFlowFallback
from .rtz_named import ZtdNamedRtz
from .negative_actor_archive import CfsiNegativeLiteralActorArchive
from .negative_ja import CfsiNegativeJapaneseActorArchive, ZtdNegativeJapaneseActorLiterals


def setup(context):
    context.register_archive_codec(CfsiArchive())
    context.register_archive_codec(CfsiFlowFallbackArchive())
    from .flow_fallback import CfsiQuestActors
    context.register_archive_codec(CfsiQuestActors())
    from .flow_fallback import CfsiConditionalActors
    context.register_archive_codec(CfsiConditionalActors())
    from .source_slots import CfsiSourceSlots
    context.register_archive_codec(CfsiSourceSlots())
    context.register_format(ZtdFlowFallback())
    context.register_archive_codec(CfsiJapaneseArchive())
    context.register_archive_codec(CfsiExtendedActorArchive())
    context.register_archive_codec(CfsiNegativeLiteralActorArchive())
    context.register_archive_codec(CfsiNegativeJapaneseActorArchive())
    context.register_format(ZtdNegativeJapaneseActorLiterals())
    context.register_format(ZtdSubtitles())
    context.register_format(ZtdEnglishUi())
    context.register_format(ZtdNamedRtz())
    context.register_image_codec(ZtdDds())
    context.register_image_codec(ZtdBftBitmap())
    context.register_image_codec(RasterImageCodec('vn_zero_escape_cfsi:png', version='1.0.0'))
