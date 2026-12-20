# SPDX-License-Identifier: GPL-3.0-only
"""Combine the validated resource and scene stock writers for one Silver Case profile."""

from scriptneko.game_patches.delta import ALGORITHM
from scriptneko.game_patches.oxenfree_sharedassets7_stock import encode
from scriptneko.game_patches.reader import require

from scriptneko.game_patches.silver_scene_cubemap_stock import other

from . import joint_resource_wire
from plugins.vn_silver_case_face_names.joint_face_resources import ASSET, SIDECAR


RESOURCE = frozenset((ASSET,SIDECAR))


class CumulativePatchTransport:
    canonical_resource_outputs = staticmethod(joint_resource_wire.canonical_resource_outputs)

    def __init__(self,config,stock,context,*,scene,profile,managed=None,standalone=()):
        require(stock.keys()==RESOURCE,'invalid_outputs')
        self.config,self.stock,self.context = config,stock,context
        self.scene,self.profile = scene,profile
        self.FILES = scene.FILES | stock
        handlers = tuple(standalone) if managed is None else (managed,*standalone)
        self.standalone = {handler.carrier:handler for handler in handlers}
        require(len(self.standalone)==len(handlers) and not self.FILES.keys() & self.standalone.keys(),'invalid_outputs')

    @staticmethod
    def other(name):
        return other(name)

    def selected(self,profile,plan,outputs,extras):
        if (profile.get('profile_id'),profile.get('version'))!=self.profile:
            return False
        found = {row['name']:row for row in plan['files']}
        require(not extras and len(found)==len(plan['files']) and found.keys()==outputs.keys(),'invalid_outputs')
        for name,row in found.items():
            original = {key:row[key] for key in ('size','sha256')}
            target = {key:outputs[name][key] for key in original}
            if self.is_standalone(row):
                self.standalone[name].validate(row,original,target)
                continue
            if name not in self.FILES:
                require(original==target,'invalid_outputs')
                continue
            require(row['path']==name and self.other(name) in found,'invalid_outputs')
            require(original==self.FILES[name],'source_changed')
            require(target['size']>=original['size'],'output_changed')
            if name.endswith('.resS') and original!=target:
                peer = self.other(name)
                require(outputs[peer]['size']>found[peer]['size'],'output_changed')
        return True

    def needs_short(self,plan,outputs):
        chosen = {'files':[row for row in plan['files'] if row['name'] in self.scene.FILES]}
        return self.scene.needs_short(chosen,outputs) or self.standalone_needs(plan,outputs,'sn-short-resize-stock-xor-gzip-v1')

    def needs_midblock(self,plan,outputs):
        return self.scene.needs_midblock(plan,outputs) or self.standalone_needs(plan,outputs,'sn-midblock-growth-stock-xor-gzip-v1')

    def standalone_needs(self,plan,outputs,dialect):
        for row in plan['files']:
            name = row['name']
            if name in self.standalone:
                original = {key:row[key] for key in ('size','sha256')}
                target = {key:outputs[name][key] for key in original}
                if self.algorithm(name,original,target)==dialect:
                    return True
        return False

    def is_standalone(self,item):
        return item['name'] in self.standalone

    def write_standalone(self,item,original,target,destination,checkpoint,report):
        handler = self.standalone[item['name']]
        handler.validate(item,item['original'],item['output'])
        return handler.write(item,original,target,destination,checkpoint,report)

    def algorithm(self,name,original,result):
        if name in RESOURCE:
            require(original==self.stock[name],'source_changed')
            return ALGORITHM
        if name in self.scene.FILES:
            return self.scene.algorithm(name,original,result)
        if name in self.standalone:
            return self.standalone[name].algorithm(original,result)
        require(original==result,'invalid_outputs')
        return ALGORITHM

    def write(self,profile,item,original,target,companion,companion_target,companion_output,destination,checkpoint=None):
        name = item['name']
        require((profile.get('profile_id'),profile.get('version'))==self.profile,'invalid_outputs')
        if name not in RESOURCE:
            alias = profile|{'profile_id':self.scene.PROFILE[0],'version':self.scene.PROFILE[1]}
            return self.scene.write(alias,item,original,target,companion,companion_target,companion_output,destination,checkpoint)
        require(item['original']==self.stock[name] and item['name']==item['path'],'source_changed')
        require(item['payload']['algorithm']==ALGORITHM,'invalid_outputs')
        peer = self.other(name)
        native,revised = {name:original,peer:companion},{name:target,peer:companion_target}
        check = checkpoint or (lambda:None)
        actual,spans = self.canonical_resource_outputs(
            native,revised,self.config,self.stock,context=self.context,check=check)
        require(actual[name]==item['output'] and actual[peer]==companion_output,'output_changed')
        return encode(original,target,destination,self.stock[name],actual[name],spans[name],check)
