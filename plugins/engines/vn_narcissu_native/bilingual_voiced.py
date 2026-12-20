# SPDX-License-Identifier: GPL-3.0-only
"""Static, exact bilingual voice cues for the pinned Narcissu script."""
from dataclasses import replace
from scriptneko.sdk import FormatError
from ._caret import _VOICE
from .exact_narrator_cues import ExactNarratorCues

FORMAT='vn_narcissu_native:bilingual-voiced-passages'
# Original active command and target line in English and Japanese. The
# installed language branches use the same recording for each pair.
COMMON=(
    ('0/setsumi_0434',36690,36692,35885,35886),
    ('0/setsumi_0435',36702,36704,35896,35897),
    ('1/himeko-0001',37438,37440,3118,3119),
    ('1/himeko-0002',37444,37446,3123,3124),
    ('1/himeko-0091',39382,39384,4660,4661),
    ('1/himeko-0092',39388,39390,4665,4666),
    ('1/himeko-0093',39394,39397,4670,4671),
    ('1/himeko-0094',39401,39403,4675,4676),
    ('1/himeko-0129',40314,40316,5405,5406),
    ('1/himeko-0130',40320,40322,5410,5411),
    ('1/himeko-0131',40327,40329,5416,5417),
    ('1/himeko-0132',40333,40335,5421,5422),
    ('1/himeko-0203',41932,41934,6766,6767),
    ('1/himeko-0204',41938,41940,6771,6772),
    ('1/himeko-0001',42356,42358,7114,7115),
)
# One side already has a verified role in v1.5. The other side uses the
# same active recording. A disabled command is never used as a witness.
PAIRED=(('0/setsumi_0204',57431,57435,18150,18153),
        ('4/onnanoko_0105',60035,60037,20063,20064))
LABELS={'en':{'0':'Setsumi Sakura','1':'Himeko Shinohara','4':'Onna no ko (little girl)'},
        'ja':{'0':'セツミ','1':'姫子','4':'女の子'}}


def check(condition):
    if not condition:
        raise FormatError('metadata','Narcissu active bilingual recording or role changed')


def cue(lines,stem,command,target):
    row=lines[command-1]
    match=_VOICE.fullmatch(row)
    check(match and match['channel']==stem[0] and row.split('"')[1].replace('\\','/').lower()=='w2/'+stem+'.ogg')
    check(all(not x.strip() or x.lstrip().startswith(';') for x in lines[command:target-1]))


class BilingualVoicedPassages:
    api_version=1
    version='1.0.0'
    format_id=FORMAT

    def parse(self,raw,config):
        doc=ExactNarratorCues().parse(raw,config)
        locale=config['source_locale']
        lines=raw.decode('utf-8-sig').splitlines()
        # Verify the authored role labels in the playback and log branches.
        # Channels 2, 3 and the generic channel 4 cannot serve as names.
        for channel,name,handle in (('0','セツミ','setsumi'),('1','姫子','himeko')):
            for first in (1255,1296,1468):
                idx=first-1+2*int(channel)
                check(lines[idx].strip()==';'+name)
                check('channel == '+channel+' ' in lines[idx+1])
                if first==1255:
                    check('voicevol %sys_vol_'+handle+' ' in lines[idx+1])
        selected={}
        baseline={u.key:u.speaker for u in doc.units}
        for stem,ec,et,jc,jt in COMMON+PAIRED:
            cue(lines,stem,ec,et)
            cue(lines,stem,jc,jt)
            key=f'line-{et}-control-0' if locale=='en' else f'line-{jt}-control-1'
            expected=LABELS[locale][stem[0]]
            check(key in baseline)
            if (stem,ec,et,jc,jt) in PAIRED and ((locale=='en')==(stem[0]=='4')):
                check(baseline[key]==expected)
                continue
            check(baseline[key] is None)
            selected[key]=expected
        check(len(selected)==16)
        units=tuple(replace(u,speaker=selected[u.key]) if u.key in selected else u for u in doc.units)
        return replace(doc,format_id=FORMAT,units=units)

    def render(self,document,targets,config):
        parent=ExactNarratorCues()
        check(self.parse(document.raw,config)==document)
        return parent.render(parent.parse(document.raw,config),targets,config)
