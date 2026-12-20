# SPDX-License-Identifier: GPL-3.0-only
"""Admit one short SeaBed ending donor after ordinary patch upload review."""

from contextlib import contextmanager
from pathlib import Path
from shutil import disk_usage
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_tokyo_babel_mpeg import trusted_tools
from scriptneko.adapters.wee1_mp4_contract import Slot
from scriptneko.adapters.wee1_prepared_movies import decode_verify, frames
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream

from . import seabed_ending_mp4 as route


SLOT=Slot(route.SIZE,route.PIN,((route.FIRST,route.STOP),),route.PICTURES,route.AUDIO,1440,1080,'1/30000')
DONOR_SLOT=Slot(route.DONOR_MAX,None,((0,route.STOP-route.FIRST),),route.STOP-route.FIRST,0,1440,1080,'1/30000')


def selection(plan, extras, current):
    candidates=[item for item in extras if item['path'].partition('/')[0].casefold()=='scriptneko-seabed']
    if not candidates:
        return None
    route.require(tuple(current())==route.PROFILE,'Select the exact optional SeaBed ending recipe','lineage')
    route.require(len(candidates)==1 and candidates[0]['path']==route.UPLOAD,'Select the one supported SeaBed ending GOP')
    upload,=candidates
    route.require(type(upload['size']) is int and 0<upload['size']<=route.DONOR_MAX,
                  'The SeaBed prepared ending must be a short GOP, at most 8 MiB','limit')
    matched=[(item['size'],item['sha256']) for item in plan['files'] if item['name']==item['path']==route.ENDING]
    route.require(matched==[(route.SIZE,route.PIN)],'The exact SeaBed loose ending source is missing','lineage')
    return upload


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, checkpoint):
    upload=selection(plan,extras,lambda:(profile['profile_id'],profile['version']))
    if upload is None:
        yield outputs,extras
        return
    baseline=[row for row in outputs if row['name']==route.ENDING]
    route.require(len(baseline)==1 and baseline[0]['size']==route.SIZE and baseline[0]['sha256']==route.PIN,
                  'The SeaBed prepared film would overwrite an independent native export','conflict')
    route.require(disk_usage(scratch).free>route.SIZE+2*route.DONOR_MAX,
                  'Insufficient temporary space for the SeaBed ending','limit')
    source,donor=originals[route.ENDING],upload['source']
    with TemporaryDirectory(dir=scratch,prefix='sn-seabed-ending-') as temporary, trusted_tools(checkpoint) as (decoder,_):
        room=Path(temporary)
        cooked=room/'localized-ed.mp4'
        with (open_readonly(source.parent,source.name,prevent_changes=True,writable_parents=True) as stock,
              open_readonly(donor.parent,donor.name,prevent_changes=True,writable_parents=True) as prepared):
            route.require(hash_stream(stock,route.SIZE,checkpoint)=={'size':route.SIZE,'sha256':route.PIN},
                          'The SeaBed ending is not the captured original','source_changed')
            route.require(hash_stream(prepared,route.DONOR_MAX,checkpoint)=={'size':upload['size'],'sha256':upload['sha256']},
                          'The short SeaBed ending upload changed','upload_changed')
            # A trusted offline decoder verifies the standalone uploaded frame clock
            # before and after the native splice. No input file is executed.
            authored=frames(decoder,donor,room/'donor.frames',DONOR_SLOT,checkpoint)
            route.require(all(int(row[1])==int(row[2])==index*1001 and int(row[3])==1001
                              for index,row in enumerate(authored)),'SeaBed donor clock must start at zero without B frames')
            with cooked.open('xb') as output:
                route.build(stock,prepared,output,checkpoint)
            with open_readonly(cooked.parent,cooked.name,prevent_changes=True,writable_parents=True) as receiver:
                decode_verify(decoder,source,cooked,room,SLOT,checkpoint)
                ready=hash_stream(receiver,route.SIZE+route.DONOR_MAX,checkpoint)
        merged=[(row | ready | {'path':cooked}) if row['name']==route.ENDING else row for row in outputs]
        yield merged,[row for row in extras if row is not upload]


@contextmanager
def after(previous, profile, plan, originals, scratch, checkpoint):
    with previous as (outputs,extras):
        with prepare(profile,plan,outputs,originals,extras,scratch,checkpoint) as merged:
            yield merged
