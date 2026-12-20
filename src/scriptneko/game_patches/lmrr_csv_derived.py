# SPDX-License-Identifier: GPL-3.0-only
"""Typed receiver route for exact English CSV-only local reconstruction."""
from gzip import GzipFile
import json
from pathlib import PurePosixPath
import re
from struct import unpack
import zlib

from scriptneko.game_patches import delta, short_stock_delta
from scriptneko.game_patches.errors import PatchError

from . import lmrr_csv_native as n


RUNTIME = '1.14.0'
PROFILE = 'profile_love_money_english_fallback_supplement:windows-steam-615530-english-key-repair-and-empty-value'
STOCK = n.STOCK
CATALOG = n.CATALOG
MAX_WIRE = n.EDIT_SIZE_LIMIT
ALGORITHMS = {n.CATALOG:delta.ALGORITHM,n.SIDECAR:short_stock_delta.ALGORITHM}
require = n.require


def identity(pair):
    size,digest = pair
    return {'size':size,'sha256':digest}


def active(manifest):
    return manifest['runtime_version'] == RUNTIME


def extra_path(manifest):
    extra,=manifest['extras']
    return extra['path']


def validate(manifest):
    profile=manifest['profile']
    require((profile['profile_id'],profile['profile_version'])==(PROFILE,'1.0.0'))
    files=manifest['files']
    require(len(files)==len(STOCK) and {row['path'] for row in files}==STOCK.keys())
    for item in files:
        path=item['path']
        require(item['name']==path and item['original']==n.stock_identity(path))
        algorithm=ALGORITHMS.get(path)
        payload=item['payload']
        if algorithm is None:
            require(payload is None and item['output']==item['original'])
        else:
            require(payload is not None and payload['algorithm']==algorithm and item['output']!=item['original'])
            require(item['output']['size']==32 if path==n.SIDECAR else
                    STOCK[n.CATALOG][0]<item['output']['size']<=n.CATALOG_LIMIT)
    extras=manifest.get('extras',[])
    require(len(extras)==1)
    item,=extras
    path = item['path']
    basename = PurePosixPath(path).name
    require(re.fullmatch('[a-f0-9]{32}\\.bundle',basename) is not None and
            path==n.target_path(basename[:-7]) and path not in STOCK)
    require(item['stock_source']==n.OLD_BUNDLE and n.OLD_CAB[0]<item['output']['size']<=n.BUNDLE_LIMIT)
    require(0<item['payload']['size']<=MAX_WIRE)


def encode_values(values):
    n.validate_values(values)
    serialized=json.dumps({'schema_version':1,'values':values}, ensure_ascii=False, sort_keys=True,
                          separators=(',',':'),allow_nan=False).encode('utf-8')
    require(0<len(serialized)<=MAX_WIRE,'invalid_payload')
    return serialized


def decode_values(raw):
    from scriptneko.game_patches.reader import strict_json

    require(0<len(raw)<=MAX_WIRE,'invalid_payload')
    data=strict_json(raw)
    require(type(data) is dict and data.keys()=={'schema_version','values'} and type(data['schema_version']) is int
            and data['schema_version']==1,'invalid_payload')
    require(encode_values(data['values'])==raw,'invalid_payload')
    return data['values']


def count_wire(wire, original_size, output_size, checkpoint=None):
    """Prove bounded C/X-only companion transport before the standard decoder."""
    totals = {'C':0,'X':0,'A':0}
    written = 0

    def read_exact(compressed, count):
        raw=compressed.read(count)
        require(len(raw)==count,'invalid_payload')
        return raw

    try:
        with GzipFile(fileobj=wire, mode='rb') as encoded:
            require(read_exact(encoded,8)==delta.MAGIC and
                    unpack('<QQ',read_exact(encoded,16))==(original_size,output_size),'invalid_payload')
            for _ in range(2*(output_size//delta.BLOCK+1)+output_size//delta.CHUNK+3):
                if checkpoint:
                    checkpoint()
                opcode=read_exact(encoded,1)
                if opcode==b'E':
                    require(written==output_size and not encoded.read(1),'invalid_payload')
                    return totals
                require(opcode in (b'C',b'X'),'invalid_payload')
                offset,size=unpack('<QI',read_exact(encoded,12))
                require((size==delta.BLOCK if opcode==b'C' else delta.BLOCK<=size<=delta.CHUNK)
                        and offset+size<=original_size and written+size<=output_size,'invalid_payload')
                if opcode==b'X':
                    read_exact(encoded,size)
                totals[opcode.decode()]+=size
                written+=size
    except (OSError, EOFError, zlib.error) as error:
        raise PatchError('invalid_payload') from error
    finally:
        wire.seek(0)
    raise PatchError('invalid_payload')


def reconstruct(original, wire, output, manifest, peer_stock, checkpoint):
    """Validate all three derived outputs against the same editor values before writes."""
    values=decode_values(wire.read(MAX_WIRE+1))
    physical=original.read(STOCK[n.OLD_BUNDLE][0]+1)
    name,bundle,catalogue,sidecar,_=n.render(physical,peer_stock[n.CATALOG],peer_stock[n.SIDECAR],values,checkpoint)
    extra,=manifest['extras']
    require(name==extra['path'] and n.identity(bundle)==extra['output'],'output_mismatch')
    outputs={item['path']:item['output'] for item in manifest['files']}
    require(n.identity(catalogue)==outputs[n.CATALOG] and n.identity(sidecar)==outputs[n.SIDECAR],
            'output_mismatch')
    for part in n.chunked(bundle,65536):
        if checkpoint:
            checkpoint()
        require(output.write(part)==len(part),'filesystem_error')
    return extra['output']
