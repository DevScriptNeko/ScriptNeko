# SPDX-License-Identifier: GPL-3.0-only
"""Combine the existing Evenicle dictionary with the guarded messages."""

from collections.abc import Mapping
from hashlib import sha256
from scriptneko.sdk import Document, FormatError, Unit
from plugins.vn_alicesoft_system4 import joint_ain_codec as base
from .message import Ain6Messages
from .percent_policy import ANCHORS

FORMAT='resource_evenicle_msg1_percent:evenicle-joint-ain'
CONFIG={'variant': 'evenicle-steam-joint-msg1-protected-percent-v1'}
PROTECTED=frozenset(f'msg-{row:06d}' for row in ANCHORS)


class GuardedEvenicle:
    api_version=1
    format_id=FORMAT
    version='1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or config!=CONFIG:
            raise FormatError('config','Select exact Evenicle protected-percent support')

    def parse(self,raw,config):
        self.validate_config(config)
        old,_,_,message_cfg=base.EvenicleJointAin().collection(raw,base.CONFIG)
        guarded=Ain6Messages().parse(raw,message_cfg)
        # Source roles come from the original message opcode evidence. Only
        # the 20 newly admitted message slots alter the dictionary's order.
        dictionary=tuple(Unit(unit.key,unit.source,speaker=unit.speaker,order=order)
            for order,unit in enumerate((unit for unit in old.units if unit.key.startswith(base.STRING_PREFIX)),
                                        len(guarded.units)))
        return Document(FORMAT,raw,(*guarded.units,*dictionary),base.Snapshot(sha256(raw).digest()))

    def render(self,document,replacements,config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(replacements,Mapping):
            raise FormatError('snapshot','Expected the original Evenicle joint document')
        baseline=self.parse(document.raw,config)
        if baseline!=document or baseline.state!=document.state:
            raise FormatError('snapshot','The original Evenicle joint snapshot differs')
        targets=dict(replacements)
        known={unit.key for unit in baseline.units}
        if not targets.keys()<=known:
            raise FormatError('literal','Unknown Evenicle protected message key')
        parent=base.EvenicleJointAin()
        original=parent.parse(document.raw,base.CONFIG)
        core=parent.render(original,{key:value for key,value in targets.items() if key not in PROTECTED},base.CONFIG)
        cfg=base.message_config(base.locate(core))
        messages=Ain6Messages()
        output=messages.render(messages.parse(core,cfg),{key:value for key,value in targets.items() if key in PROTECTED},cfg)
        reopened=self.parse(output,config)
        if [(unit.key,unit.source,unit.speaker) for unit in reopened.units]!=[
                (unit.key,targets.get(unit.key,unit.source),unit.speaker) for unit in baseline.units]:
            raise FormatError('snapshot','Evenicle protected edits failed native reparse')
        return output


def setup(context):
    from .carrier import GuardedEveniclePackage

    context.register_format(GuardedEvenicle())
    context.register_package_codec(GuardedEveniclePackage())
    from .battle_log import BattleLog, BattleLogPackage
    context.register_format(BattleLog())
    context.register_package_codec(BattleLogPackage())
    from .actors import ScriptActors
    from .physical import BattleLog as PhysicalLog, BattleLogPackage as PhysicalPair
    context.register_format(ScriptActors())
    context.register_format(PhysicalLog())
    context.register_package_codec(PhysicalPair())
