# SPDX-License-Identifier: GPL-3.0-only
from scriptneko.sdk import SingleFileArchiveCodec
from .dal_segno_crm_archive import SpriteArchive
from .dal_segno_crm_image import IndependentSprite
from .nightshade_bitmap_font import NightshadeBitmapFont
from .ending_pck import EndingPck
from .image import CrxImageCodec
from .mes import DalSegnoMes, DalSegnoSourceUiAndChoices, NightshadeMes, NightshadeMesChoices, NightshadeMesMenu


from .mes import NightshadePolishChoices, NightshadePolishMenu


from .name_box_view import NightshadeNameBoxes


def setup(context):
    host = context.host
    checkpoint = (lambda: host.invocation.cancellation.check()) if host is not None else None
    context.register_format(NightshadeMes())
    context.register_format(NightshadeNameBoxes())
    context.register_format(NightshadeMesChoices())
    context.register_format(NightshadeMesMenu())
    context.register_format(NightshadePolishChoices())
    context.register_format(NightshadePolishMenu())
    context.register_format(DalSegnoMes())
    context.register_format(DalSegnoSourceUiAndChoices())
    context.register_archive_codec(SingleFileArchiveCodec('vn_circus_crx:loose', version='1.0.0'))
    context.register_archive_codec(EndingPck(checkpoint or (lambda: None)))
    context.register_archive_codec(SpriteArchive(checkpoint or (lambda: None)))
    context.register_image_codec(IndependentSprite(checkpoint or (lambda: None)))
    context.register_image_codec(CrxImageCodec(checkpoint))
    context.register_image_codec(NightshadeBitmapFont(checkpoint or (lambda: None)))
