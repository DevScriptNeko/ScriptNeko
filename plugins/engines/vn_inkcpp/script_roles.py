# SPDX-License-Identifier: GPL-3.0-only
"""Separate a direct script key with no indexed scene anchor from any in-scene alias."""
from dataclasses import replace
from .scene_roles import LocalRoles,signature
from .script_scope import UNANCHORED

class ScriptRoles(LocalRoles):
    def parse(self,raw,value):
        doc=super().parse(raw,value)
        layout,spans=doc.state
        if not any(s.role=='unresolved_bubble' for s in spans):return doc
        scene=UNANCHORED.get(signature(doc))
        if not scene:return doc
        units=[]
        marked=[]
        for unit,span in zip(doc.units,spans,strict=True):
            if span.role=='unresolved_bubble':
                key=span.prefix.partition('(')[0].strip()
                unit=replace(unit,speaker='ink://script-roles/'+scene+'/'+key)
                span=replace(span,role='script_role')
            units.append(unit)
            marked.append(span)
        return replace(doc,units=tuple(units),state=(layout,tuple(marked)))

