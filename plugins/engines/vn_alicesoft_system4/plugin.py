# SPDX-License-Identifier: GPL-3.0-only
from scriptneko.sdk import SingleFileArchiveCodec

from .afa2 import Afa2Archive
from .ain6 import Ain6Messages
from .evenicle_pact_ui import EveniclePactUI
from .evenicle_fna_atlas import EvenicleFontAtlas
from .evenicle_extf_battle import EvenicleExtfBattleSpeech
from .evenicle_battle_actors_union import EvenicleBattleActorText as EvenicleAliasActorText
from .evenicle_battle_actors_union import EvenicleBattleActors as EvenicleAliasActors
from .flat_qnt import FlatQnt
from .webp import System4Webp

from .map_archive import EvenicleMapArchive
from .map_raster import EvenicleMapRaster

from .joint_ain_codec import EvenicleJointAin
from .joint_ain_package import EvenicleJointPackage

def setup(context):
    context.register_format(EvenicleJointAin())
    context.register_package_codec(EvenicleJointPackage())
    context.register_archive_codec(EvenicleMapArchive())
    context.register_image_codec(EvenicleMapRaster())
    context.register_archive_codec(Afa2Archive())
    context.register_archive_codec(SingleFileArchiveCodec('vn_alicesoft_system4:loose', version='1.0.0'))
    context.register_format(Ain6Messages())
    context.register_format(EveniclePactUI())
    context.register_format(EvenicleExtfBattleSpeech())
    context.register_format(EvenicleAliasActorText())
    context.register_package_codec(EvenicleAliasActors())
    context.register_image_codec(System4Webp())
    context.register_image_codec(FlatQnt())
    context.register_image_codec(EvenicleFontAtlas())
