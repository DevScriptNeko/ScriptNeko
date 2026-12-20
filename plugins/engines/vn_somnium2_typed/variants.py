# SPDX-License-Identifier: GPL-3.0-only
"""Verbatim source alternatives for five variable Talk operands. No canonical cast IDs."""
from hashlib import sha256
from .scene_choices import ScenePackage
from .typed_candidate import call, require, constant, load_code

FINGERPRINTS=(
    '2b5f1c3ff48aa3c07c3e3cf412ec1aa2a4c80cea4f85a44fdc99e1505dc7b168',
    '9be2e65621b4eb8491da9bf3ab492e1a760cff40fec5fcfee43a1e351f9a2bbf')
ROSTER='2a31bdeb00560abe7febc5569e20cc883cd667206da231ada5d6cdd7ac8e83aa'

def methods(blob,index):
    require(sha256(blob).hexdigest()==FINGERPRINTS[index])
    records=load_code(blob)
    require(len(records)==1)
    return next(iter(records.values()))['methods']

def flag_roles(blob):
    matches=[m for m in methods(blob,0).values() if len(m['codes'])==362]
    require(len(matches)==1)
    m=matches[0]
    c,v=m['codes'],m['values']
    value=lambda i:constant(v,c[i][1])
    require(not m['parameters'])
    require([(j,r[0],r[2]) for j,r in enumerate(c) if 27<=r[0]<=32]==
            [(7,29,314),(18,29,36),(35,27,36),(313,27,358)])
    require([j for j,r in enumerate(c) if r[0]==12 and r[2]==1]==[16,29])
    require(c[17][0]==2 and all(value(j)=='speaker' and c[j-1][0]==7 for j in (16,29)))
    roles=(value(15),value(28))
    rows=[]
    for i in (101,132,163,194):
        require(c[i-5][0]==3 and c[i-5][2:]==(1,-1) and value(i-5)=='speaker')
        receiver,pair,actor=call(c,v,i)
        require(receiver=='WinkPsync' and pair and actor is None)
        rows.append(pair)
    require(len(set(rows))==4)
    return rows,roles

def state_roles(blob):
    methods_by_name=methods(blob,1)
    m=methods_by_name['FlagCheck']
    c,v=m['codes'],m['values']
    value=lambda i:constant(v,c[i][1])
    require(len(c)==118 and not m['parameters'])
    labels=[]
    roles=[]
    states=[]
    for start,offset in ((5,777),(41,615)):
        require(c[start][0]==7 and c[start+1][0]==23 and c[start+1][2:]==(1,0) and value(start+1)=='IsState')
        require(c[start+2]==(29,-1,start+36,-1) and c[start+9]==(29,-1,start+30,-1))
        require(c[start+21][0]==23 and c[start+21][2:]==(0,0))
        state=value(start)
        name=value(start+21)
        require(type(state)==str and name.startswith(state+'_'))
        states.append(state)
        branch=methods_by_name[name]
        receiver,pair,role=call(branch['codes'],branch['values'],offset)
        require(receiver=='plain' and pair and role)
        labels.append(pair)
        roles.append(role)
    require(len(set(states))==2 and labels[0]==labels[1])
    return labels[:1],tuple(roles)

def conditional_roles(blobs):
    linked={}
    for index,(kind,reader) in enumerate((('flag',flag_roles),('state',state_roles))):
        rows,roles=reader(blobs[index])
        require(len(set(roles))==2 and all(type(r)==str and r==r.strip() and r.isprintable() and '|' not in r for r in roles))
        display='By '+kind+': '+' | '.join(roles)
        require(len(display)<=128)
        for pair in rows:
            require(pair not in linked)
            linked[pair]=display
    require(len(linked)==5)
    return linked

class ConditionalPackage(ScenePackage):
    codec_id='vn_somnium2_typed:scene-conditional-roles'
    def roster(self,code,signature):
        require(len(signature)==412 and sha256(b''.join(signature)).hexdigest()==ROSTER)
        indexes=[signature.index(bytes.fromhex(f)) for f in FINGERPRINTS]
        # The inherited roster caches only stable names. Build a separate
        # overlay for this pinned roster so one edition cannot affect another.
        if getattr(self,'_variable',None) is not None:
            return self._variable
        blocks=tuple(code)
        require(len(blocks)==len(signature))
        direct=super().roster(iter(blocks),signature)
        linked=conditional_roles([blocks[i] for i in indexes])
        chapters={s:dict(rows) for s,rows in direct.items()}
        for (scene,key),display in linked.items():
            require(scene in chapters and key not in chapters[scene])
            chapters[scene][key]=display
        self._variable=chapters
        return chapters
