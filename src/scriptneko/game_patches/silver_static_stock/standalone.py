# SPDX-License-Identifier: GPL-3.0-only

"""Verify native managed and standalone Unity stock before encoding a delta."""

from plugins.vn_unity_container import silver_case_managed_ui as native
from plugins.vn_unity_container.silver_case_ui_package import MAX_OBJECT
from scriptneko.game_patches import silver_case_managed_delta as managed_delta
from scriptneko.game_patches.delta import ALGORITHM
from scriptneko.game_patches.reader import require

from . import loose_level_ui_wire


class ManagedTransport:
    carrier = native.CARRIER
    stock = {'size':native.STOCK_SIZE,'sha256':native.STOCK_SHA}

    def validate(self,row,original,target):
        require(row['name']==row['path']==self.carrier and original==self.stock,'source_changed')
        require(original['size']<=target['size']<=native.MAX_NATIVE,'output_changed')

    @staticmethod
    def algorithm(original,target):
        return ALGORITHM

    @staticmethod
    def write(item,original,target,destination,checkpoint,report):
        require(item['payload']['algorithm']==ALGORITHM,'invalid_outputs')
        return managed_delta.encode_silver_case_managed_delta(original,target,destination,
            original_size=item['original']['size'],output_size=item['output']['size'],checkpoint=checkpoint,progress=report)


class StandaloneLevel:
    def __init__(self,source):
        self.carrier = source['name']
        self.config = source['config']
        self.fields = source['fields']
        self.stock = {'size':source['size'],'sha256':source['sha256']}

    def validate(self,row,original,target):
        require(row['name']==row['path']==self.carrier and original==self.stock,'source_changed')
        require(original['size']<=target['size']<=original['size']+len(self.fields)*(MAX_OBJECT+7),'output_changed')

    @staticmethod
    def algorithm(original,target):
        return loose_level_ui_wire.arithmetic(original,target)

    def write(self,item,original,target,destination,checkpoint,report):
        require(item['payload']['algorithm']==self.algorithm(item['original'],item['output']),'invalid_outputs')
        result = loose_level_ui_wire.write(original,target,destination,item['original'],item['output'],
                                            self.config,self.fields,checkpoint or (lambda:None))
        report(item['output']['size'])
        return result
