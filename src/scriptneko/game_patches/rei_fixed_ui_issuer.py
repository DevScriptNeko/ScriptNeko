# SPDX-License-Identifier: GPL-3.0-only
"""C/X-only Rei label issuer; authenticated native export is independently re-rendered."""

from hashlib import sha256
from io import BytesIO

from scriptneko.sdk import FormatError

from . import delta, shifted_stock_delta
from .errors import PatchError


ASSET = 'HigurashiEp09_Data/sharedassets0.assets'
SIZE = 2589108
STOCK = '72356dd1e8752a2a96bdd9baf6dc08674b9971ee5d23bf4b4d2c28cacc4c9179'
FORMAT = 'vn_rei_fixed_ui:fixed-ui'
PROFILES = {f'profile_higurashi_rei_fixed_ui:steam-1941110-{lang}-fixed-ui':lang for lang in ('en','ja')}


def selected(profile):
    return PROFILES.get(profile.get('profile_id')) if profile.get('version')=='1.0.0' else None


def validate(plan,outputs,extras,formats):
    original = dict(name=ASSET,path=ASSET,size=SIZE,sha256=STOCK)
    if plan.get('files')!=[original] or len(outputs)!=1 or outputs[0].get('size')!=SIZE or extras or formats is None:
        raise PatchError('invalid_outputs')


def write(item,source,target,output,formats,language,checkpoint,progress):
    check = checkpoint or (lambda:None)
    check()
    stock,revised = source.read(SIZE+1),target.read(SIZE+1)
    original_hash,revised_hash = sha256(stock).hexdigest(),sha256(revised).hexdigest()
    if (len(stock),original_hash)!=(SIZE,STOCK):
        raise PatchError('source_changed')
    if len(revised)!=SIZE or revised_hash!=item['output']['sha256']:
        raise PatchError('output_changed')
    codec = formats.get(FORMAT)
    config = {'carrier':ASSET,'locale':language}
    try:
        original, edited = codec.parse(stock,config), codec.parse(revised,config)
        targets = {unit.key:unit.source for unit in edited.units}
        if len(targets)!=34 or codec.render(original,targets,config)!=revised:
            raise PatchError('output_changed')
    except FormatError as error:
        raise PatchError('output_changed') from error
    copies = [(position,position,delta.BLOCK) for position in range(0,SIZE-delta.BLOCK+1,delta.BLOCK)
              if stock[position:position+delta.BLOCK]==revised[position:position+delta.BLOCK]]
    result = shifted_stock_delta.encode(BytesIO(stock),BytesIO(revised),output,SIZE,SIZE,copies,check)
    if progress:
        progress(SIZE)
    return result
