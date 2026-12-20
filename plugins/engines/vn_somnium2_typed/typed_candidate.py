# SPDX-License-Identifier: GPL-3.0-only
"""Standalone additive Somnium 2 typed-call prototype. No registration."""
from collections import defaultdict, Counter
from hashlib import sha256
from .psync_code import constant, SCENE_KEY
from .somnium2 import load_code
from .somnium2_mixed import Somnium2MixedPackage
from scriptneko.sdk import GameAssetError

RECEIVERS=frozenset(('WinkPsync','AiSight','Phone','Monitor','AiSightLarge'))
ROSTER_PIN='a943b0373ad99067731d96e57cfc377874584f766671f519f8b4eafc99c379fc'
def require(ok):
    if not ok: raise GameAssetError('variant','The captured Somnium 2 script roster or typed call shape changed')

def call(c,v,i):
    op,callee,n,mode=c[i]
    if op not in (22,23) or constant(v,callee)!='Talk':return
    require(n==2 and mode==0 and i>=4+(op==22))
    end=i
    recv='plain'
    if op==22:
        end-=1
        word=c[end]
        require(word[0]==2 and word[2:]==(-1,-1))
        recv=constant(v,word[1])
        require(type(recv)==str and recv in RECEIVERS)
    actor,separator,label,args=c[end-4:end]
    require(separator==(1,-1,-1,-1) and label[0]==7 and label[2:]==(-1,-1) and args==(18,-1,2,-1))
    value=constant(v,label[1])
    if not (type(value)==str and SCENE_KEY.fullmatch(value)):
        require(op==23)
        return 'unmapped_direct',None,None
    if actor[0]==3:
        require(recv=='WinkPsync' and actor[2:]==(1,-1) and constant(v,actor[1])=='speaker')
        return recv, SCENE_KEY.fullmatch(value).groups(),None
    require(actor[0]==7 and actor[2:]==(-1,-1))
    name=constant(v,actor[1])
    if not (type(name)==str and 1<=len(name.strip())<=80 and name.isprintable()):
        require(op==23)
        return 'unmapped_direct',None,None
    return recv, SCENE_KEY.fullmatch(value).groups(),name.strip()

def inspect_calls(blobs,check=lambda:None):
    direct=defaultdict(set)
    typed=defaultdict(set)
    unsure=set()
    counts=Counter()
    for raw in blobs:
        for record in load_code(raw).values():
            check()
            for method in record['methods'].values():
                c,v=method['codes'],method['values']
                for i,(op,*_) in enumerate(c):
                    if op not in (22,23):continue
                    row=call(c,v,i)
                    if row is None:continue
                    recv,key,actor=row
                    if key is None:
                        counts[recv]+=1
                    elif actor is None:
                        unsure.add(key)
                        counts['local']+=1
                    else:
                        counts[recv]+=1
                        dest=direct if recv=='plain' else typed
                        dest[key].add(actor)
    return direct,typed,unsure,counts

class Candidate(Somnium2MixedPackage):
    codec_id='vn_somnium2_typed:somnium2-typed-native-actors-private'
    def roster(self,code,signature):
        with self.lock:
            if self.cache is not None and self.cache[0]==signature:return self.cache[1]
            require(len(signature)==412 and sha256(b''.join(signature)).hexdigest()=='2a31bdeb00560abe7febc5569e20cc883cd667206da231ada5d6cdd7ac8e83aa')
            direct,typed,unsure,counts=inspect_calls(code,self.check)
            require(counts['plain']+counts['unmapped_direct']==30165)
            require(counts==Counter(plain=counts['plain'],unmapped_direct=counts['unmapped_direct'],WinkPsync=455,AiSight=247,Phone=84,Monitor=62,AiSightLarge=17,local=4))
            require(not (direct.keys()&typed.keys()) and not unsure.intersection(typed.keys()|direct.keys()))
            chapters=defaultdict(dict)
            for (scene,key),names in (direct|typed).items():
                if len(names)==1:chapters[scene][key]=next(iter(names))
            self.cache=signature,chapters
            return chapters

