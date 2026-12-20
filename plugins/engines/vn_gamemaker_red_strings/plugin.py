from scriptneko.sdk import SingleFileArchiveCodec
from .table import LocalizedTable
from .japanese_pair import JapanesePair, EnglishPair
from .scene_pair import LinkedEnglishPair, LinkedJapanesePair
from .scene_table import SceneTable
from .preformat_literals import PreformatLiterals
from .preformat_pair import PreformatMarkerPair
from .native_text_group import NativeTextGroup, NativeDialogueChoiceGroup
from .native_dialogue_choices import CachedDialogueChoices, RawDialogueChoices
from .native_literal_views import NativeUteLiterals, NativeLinkedTableLiterals
from .native_story_archive import NativeStoryAndAtlasArchive
from .native_reviewed_ui_archive import NativeReviewedUiAndAtlasArchive
from .strg_display_literals import StrgDisplayLiterals
from .native_four_caption_archive import NativeFourCaptionUiAndAtlasArchive
from .native_testing_captions import NativeTestingCaptions

from .native_name_display_package import NativeNameDisplayPackage
from .native_name_aliases import NativeNameAliases
from .native_name_protected_table import NativeNameProtectedTable
from .native_name_raw_dialogue import NativeNameRawDialogue
from .cached_continuations import CachedNameContinuations
from .cached_position_continuations import CachedPositionNameContinuations

def setup(context):
    context.register_format(LocalizedTable())
    context.register_format(SceneTable())
    context.register_archive_codec(SingleFileArchiveCodec('vn_gamemaker_red_strings:loose'))
    context.register_package_codec(JapanesePair())
    context.register_package_codec(EnglishPair())
    context.register_package_codec(LinkedEnglishPair())
    context.register_package_codec(LinkedJapanesePair())
    context.register_format(PreformatLiterals())
    context.register_package_codec(PreformatMarkerPair())
    host = context.host
    cancellation = (lambda: host.invocation.cancellation.check()) if host is not None else None
    context.register_package_codec(NativeTextGroup(cancellation))
    context.register_package_codec(NativeDialogueChoiceGroup(cancellation))
    context.register_format(CachedDialogueChoices())
    context.register_format(RawDialogueChoices())
    context.register_archive_codec(NativeStoryAndAtlasArchive(cancellation))
    context.register_archive_codec(NativeReviewedUiAndAtlasArchive(cancellation))
    context.register_archive_codec(NativeFourCaptionUiAndAtlasArchive(cancellation))
    context.register_format(StrgDisplayLiterals())
    context.register_format(NativeTestingCaptions())
    context.register_format(NativeUteLiterals())
    context.register_format(NativeLinkedTableLiterals())
    context.register_package_codec(NativeNameDisplayPackage(cancellation))
    context.register_format(NativeNameAliases())
    context.register_format(NativeNameProtectedTable())
    context.register_format(NativeNameRawDialogue())
    context.register_format(CachedNameContinuations())
    context.register_format(CachedPositionNameContinuations())
