# SPDX-License-Identifier: GPL-3.0-only
"""Stock-only packaging for the exact existing short Dal Segno MES sources."""
from hashlib import sha256
import json
from pathlib import Path

from scriptneko.game_patches import short_resize_stock_delta as resize, short_stock_delta as equal
from scriptneko.game_patches.errors import PatchError


PROFILES = {('vn_dal_segno_base_crm:en-native-paired-mpeg-opening-qa', '1.6.0'),
            ('vn_dal_segno_base_crm:en-native-prepared-mpeg-title-windows', '1.7.0'),
            ('vn_dal_segno_base_crm:en-native-unified-static', '1.8.0')}
SCOPE = 'adc5e47833641e57d7bfe6e6d1ad0f133669a2dccada50d400dd1cbcb77d55ba'
SCOPE_BYTES = Path(__file__).with_name('dal_segno_mes_scope.json').read_bytes()
if sha256(SCOPE_BYTES).hexdigest() != SCOPE:
    raise ValueError('Dal Segno MES source witness changed')
STOCK = json.loads(SCOPE_BYTES)
if len(STOCK)!=288:
    raise ValueError('Dal Segno MES source roster changed')


def requires(profile,name,path):
    return ((profile.get('profile_id'),profile.get('version')) in PROFILES
            and (name.casefold().endswith('.mes') or path.casefold().endswith('.mes')))


def wanted(profile,plan,outputs):
    for row in plan['files']:
        if requires(profile,row['name'],row['path']):
            output=outputs[row['name']]
            original={key:row[key] for key in ('size','sha256')}
            target={key:output[key] for key in ('size','sha256')}
            if select(profile,row['name'],row['path'],original,target) is not None:
                return True
    return False


def select(profile,name,path,original,target):
    if not requires(profile,name,path):
        return None
    if name!=path or STOCK.get(name)!=[original['size'],original['sha256']]:
        raise PatchError('source_changed')
    if original==target:
        return None
    old,new=original['size'],target['size']
    if type(new) is not int:
        raise PatchError('invalid_outputs')
    if old==new and 0<new<65536:
        return equal.ALGORITHM
    if resize.valid_sizes(old,new):
        return resize.ALGORITHM
    raise PatchError('limit')


def check_stream(stream,evidence,code):
    stream.seek(0)
    data=stream.read(evidence['size']+1)
    if len(data)!=evidence['size'] or sha256(data).hexdigest()!=evidence['sha256']:
        raise PatchError(code)
    return data


def write(profile,item,original,revised,destination,checkpoint=None,progress=None):
    source,target=item['original'],item['output']
    selected=select(profile,item['name'],item['path'],source,target)
    if selected is None or selected!=item['payload']['algorithm']:
        raise PatchError('invalid_outputs')
    check=checkpoint or (lambda:None)
    check()
    original_bytes=check_stream(original,source,'source_changed')
    edited_bytes=check_stream(revised,target,'output_changed')
    dialect=resize if selected==resize.ALGORITHM else equal
    payload=dialect.encode(original_bytes,edited_bytes)
    check()
    if destination.write(payload)!=len(payload):
        raise PatchError('invalid_outputs')
    if progress:
        progress(target['size'])
    return {'original_sha256':source['sha256'],'output_sha256':target['sha256'],'literal_bytes':0}
