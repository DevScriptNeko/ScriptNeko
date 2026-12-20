# SPDX-License-Identifier: GPL-3.0-only
"""Exact authored previous-role spans across qualified location and agitation cues."""
from dataclasses import replace
from scriptneko.sdk import FormatError
from .csv_wire import rows
from .eliza_role_continuation import ElizaRoleContinuation, SAFE_CONTROLS


BOUNDARIES=(
    ('Change Location',1600,1631,1632,1639,'Narrator'),
    ('Change Location',3558,3571,3572,3578,'Evelyn'),
    ('Change Location',4264,4270,4271,4279,'Evelyn'),
    ('Change Location',6186,6215,6217,6223,'Evelyn'),
    ('Start Agitation',999,1004,1005,1011,'Gabriel'),
    ('Start Agitation',1121,1133,1135,1139,'Maya'),
    ('Start Agitation',2249,2253,2254,2263,'Hariman'),
    ('Start Agitation',2903,2910,2911,2916,'Hariman'),
)

def key(ordinal):
    return f'row-{ordinal:06d}'

class ExactStateContinuations(ElizaRoleContinuation):
    format_id='vn_zachtronics_text:eliza-typed-location-agitation'

    def parse(self,raw,settings):
        found=super().parse(raw,settings)
        commands={ordinal:cells[0].value for ordinal,cells in rows(found.state.text)}
        current={unit.key:unit for unit in found.units}
        selected={}
        for command,seed,event,first,last,role in BOUNDARIES:
            if commands.get(seed)!=role or current.get(key(seed)) is None or current[key(seed)].speaker!=role:
                raise FormatError('identity','The exact previous actor seed differs.')
            if commands.get(event)!=command or any(
                commands.get(ordinal) not in SAFE_CONTROLS|{''}
                for ordinal in range(seed+1,last+1) if ordinal!=event
            ):
                raise FormatError('identity','A different command intervenes in the exact actor span.')
            for ordinal in range(first,last+1):
                unit=current.get(key(ordinal))
                if commands.get(ordinal)!='' or unit is None or unit.speaker is not None:
                    raise FormatError('identity','An exact blank source role row differs.')
                selected[unit.key]=role
        units=tuple(replace(unit,speaker=selected[unit.key]) if unit.key in selected else unit
                    for unit in found.units)
        return replace(found,units=units)
