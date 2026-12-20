"""Register independently implemented BGI native transport and literal subsets."""
from .archive import BgiArc20Codec
from .cbg_archive import BgiArc20Cbg1Codec
from .cbg1 import Cbg1ImageCodec
from .dsc_archive import BgiArc20Dsc1Codec
from .scenario import BgiScenario
from .literal_runs import BgiLiteralRuns
from .strict_line_feed import BgiStrictLineFeedRuns
from .cbg2_image import Cbg2PromotingImage, Cbg2StockColorAlphaImage
from .cbg_promotion_package import MakingCbgPromotionPackage, MakingCbgStockColorAlphaPackage


def setup(context):
    context.register_archive_codec(BgiArc20Codec())
    context.register_archive_codec(BgiArc20Cbg1Codec())
    context.register_archive_codec(BgiArc20Dsc1Codec())
    context.register_image_codec(Cbg1ImageCodec())
    context.register_image_codec(Cbg2PromotingImage())
    context.register_package_codec(MakingCbgPromotionPackage())
    context.register_image_codec(Cbg2StockColorAlphaImage())
    context.register_package_codec(MakingCbgStockColorAlphaPackage())
    context.register_format(BgiScenario())
    context.register_format(BgiLiteralRuns())
    from .fureraba_bold_header import FurerabaBoldHeaderRuns
    context.register_format(FurerabaBoldHeaderRuns())
    from .terminal_d606_private import FurerabaTerminalGlyphRuns
    context.register_format(FurerabaTerminalGlyphRuns())
    from .interior_d606_private import FurerabaInteriorGlyphRuns
    context.register_format(FurerabaInteriorGlyphRuns())
    from .terminal_d015_private import FurerabaTerminalPairRuns
    context.register_format(FurerabaTerminalPairRuns())
    from .fureraba_edge_d015 import FurerabaEdgePairRuns
    context.register_format(FurerabaEdgePairRuns())
    from .fureraba_extra_prologue import FurerabaExtraPrologueRuns
    context.register_format(FurerabaExtraPrologueRuns())
    from .fureraba_extra_route import FurerabaExtraRouteRuns
    context.register_format(FurerabaExtraRouteRuns())
    from .fureraba_fixed_punctuation import FurerabaFixedPunctuationRuns
    context.register_format(FurerabaFixedPunctuationRuns())
    from .fureraba_route_choices import FurerabaRouteChoices
    context.register_format(FurerabaRouteChoices())
    from .fureraba_story_choices import FurerabaStoryChoices
    context.register_format(FurerabaStoryChoices())
    from .fureraba_combined_text_scopes import FurerabaCombinedTextScopes
    context.register_format(FurerabaCombinedTextScopes())
    from .fureraba_locked_route_choice import FurerabaLockedRouteChoice
    context.register_format(FurerabaLockedRouteChoice())
    from .fureraba_window_caption import FurerabaWindowCaption
    context.register_format(FurerabaWindowCaption())
    context.register_format(BgiStrictLineFeedRuns())
    from .making_choice import MakingChoiceCodec
    context.register_format(MakingChoiceCodec())
    from .making_choice_glyph import MakingChoiceGlyphCodec
    context.register_format(MakingChoiceGlyphCodec())
    from .making_confirmation_format import MakingConfirmationText
    context.register_format(MakingConfirmationText())
    from .making_selecth import MakingSelectHeading
    context.register_format(MakingSelectHeading())
    from .making_native_pairs import MakingNativePairs
    context.register_format(MakingNativePairs())

    from .wonderful import Alpha,ImageArc,WonderfulScenario
    context.register_archive_codec(ImageArc())
    context.register_image_codec(Alpha())
    context.register_format(WonderfulScenario())
    from .wonderful_padded_arc import PaddedAlpha, PreservedCollisionArc
    context.register_archive_codec(PreservedCollisionArc())
    context.register_image_codec(PaddedAlpha())
    from .wonderful_bgr24_image import Bgr24Editor
    from .wonderful_bgr24_arc import Bgr24CollisionArc
    context.register_image_codec(Bgr24Editor())
    from .wonderful_gray8 import Gray8Editor
    from .wonderful_gray8_arc import Gray8CollisionArc
    context.register_image_codec(Gray8Editor())
    context.register_archive_codec(Gray8CollisionArc())
    from .wonderful_gray8_alias import MirroredGray8Arc
    context.register_archive_codec(MirroredGray8Arc())
    context.register_archive_codec(Bgr24CollisionArc())
    from .mixed_sprite_provider import MixedSpriteArchive,MixedSpriteImage
    context.register_archive_codec(MixedSpriteArchive())
    context.register_image_codec(MixedSpriteImage())
