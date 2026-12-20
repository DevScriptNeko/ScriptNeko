# SPDX-License-Identifier: GPL-3.0-only
"""Static base glyph slots from Seven Days Japanese. Annotation text remains independent."""
from dataclasses import replace
from collections.abc import Mapping
from unicodedata import category
import re
from .seven_days_static_literals import unwrap,invalid
from .seven_days_linked_japanese import signature, LinkedJapanese
from .seven_days_boundary_literals import BoundaryJapanese, SHAPES

class MaskedBoundary(BoundaryJapanese):
    shapes={**SHAPES, 'a418debf4ab3b53dd3063e587b0a241af8f61dfdb03ce359b00a2a20052d07a8':
        [(8502,8504,'ruby','2436d61336cfb0823238d6778ad247405a799dfefd1ea5818ee9851c96c2c2c9')]}

class MaskedLinks(LinkedJapanese):
    def base(self,config):
        path, codec, original, links=super().base(config)
        if isinstance(codec,BoundaryJapanese):
            codec=MaskedBoundary()
        return path,codec,original,links
from .seven_days_japanese_empty_ruby import ANCHOR
from scriptneko.sdk import Unit, Document
PAT=re.compile(r'\[(?:ruby text=([^ \t\[\]\r\n]*)|eruby text=([^ \t\[\]\r\n]+) str=([^ \t\[\]\r\n]+))\]')
def allowed(value,n):
    return type(value)==str and len(value)==n and 1<=n<=128 and all(
        ord(ch)<=65535 and (category(ch)[0] in 'LN' or ch in '●々') for ch in value)

def frame(m,start,end):
    if m[3] and (start,end)!=m.span(3):
        return m.string[m.start(3):start]+m.string[end:m.end(3)]
    return None

def slots(lines):
    for i,line in enumerate(lines):
        if line.lstrip().startswith(('*',';','@','[setsel ')):continue
        for num,m in enumerate(PAT.finditer(line)):
            if m[3] is not None:
                start,end=m.span(3)
                width=end-start
                kind='eruby'
            elif PAT.match(line,m.end()):continue
            else:
                start=m.end()
                end=start+1
                width=1
                kind='ruby'
            if kind=='eruby' and width==4 and (category(line[start]),category(line[start+2]),category(line[end-1]))==('Ps','Pf','Pe'):
                start+=1
                end=start+1
                width=1
            if not allowed(line[start:end],width):invalid()
            yield i,num,kind,start,end,m

def repack(raw,path,lines):
    base=unwrap(raw,path)
    return raw[:len(raw)-len(base)]+b'\xff\xfe'+''.join(lines).encode('utf-16-le')

class Glyphs:
    api_version=1
    format_id='vn_kirikiri:seven-days-ja-annotated-glyphs'
    version='1.0.0'
    can_write=True
    def __init__(self,path,codec,config,layout):
        self.path,self.codec,self.config,self.layout=path,codec,config,layout

    def project(self,raw,values=None):
        data=unwrap(raw,self.path)
        if not data.startswith(b'\xff\xfe'):invalid()
        lines=data[2:].decode('utf-16-le').splitlines(keepends=True)
        layout=[]
        entries=[]
        for i,num,kind,start,end,m in slots(lines):
            key=f'line-{i+1}-ja-{kind}-base-{num}'
            layout.append((i,num,kind,end-start,m[1],m[2],frame(m,start,end)))
            original=lines[i][start:end]
            entries.append((i,key,original))
            if values is None:
                value=ANCHOR[-1] if m[1]=='' else '字'*(end-start)
            else:value=values[key]
            if not allowed(value,end-start):invalid()
            lines[i]=lines[i][:start]+value+lines[i][end:]
        if signature(layout)!=self.layout:invalid()
        return repack(raw,self.path,lines),entries

    def parse(self,raw):
        data, entries=self.project(raw)
        before=self.codec.parse(data,self.config)
        index={}
        for u in before.units:
            number=int(u.key.split('-')[1])-1
            if index.setdefault(number,u.speaker)!=u.speaker:invalid()
        units=list(before.units)
        for i,key,word in entries:
            if i not in index:invalid()
            units.append(Unit(key,word,speaker=index[i],order=len(units)))
        return Document(self.format_id,raw,tuple(units),before)

    def render(self,doc,changes):
        if type(doc)!=Document or not isinstance(changes,Mapping):invalid()
        snapshot=self.parse(doc.raw)
        if snapshot!=doc or snapshot.state!=doc.state:invalid()
        units=tuple(replace(u,source=changes.get(u.key,u.source)) for u in snapshot.units)
        if changes.keys()-{u.key for u in units}:invalid()
        before=snapshot.state
        controls={u.key:u.source for u in units[len(before.units):]}
        for u in snapshot.units[len(before.units):]:
            if not allowed(controls[u.key],len(u.source)):invalid()
        edited=self.codec.render(before,{k:v for k,v in changes.items() if k not in controls},self.config)
        out,_=self.project(edited,controls)
        if self.parse(out).units!=units:invalid()
        return out




from .seven_days_linked_japanese import LinkedPackage
from .seven_days_japanese_choice_cohort import JapaneseChoiceCohort
from .seven_days_japanese_ruby_context import SevenDaysJapaneseRubyContextExactAnchors, ANCHOR_CONFIG
from .scenario import MAX_UNITS
from scriptneko.sdk import FormatError

CODECS={x.format_id:x for x in (MaskedLinks,BoundaryJapanese,JapaneseChoiceCohort,SevenDaysJapaneseRubyContextExactAnchors)}
LAYOUTS={'f22f2f83f21d69d4c749c3f80fa49e428dac63ef370ed89ac95051b0e3fe9c88': ('vn_kirikiri:seven-days-ja-choice-cohort', 'f942eafd087658f308b0c1c7c73372709f1b06bc442381234b8857e78dd888a0'), 'a2e494d98eb2bf87ce984944e726d3c5a3fed022afe894e943f736463d062c14': ('vn_kirikiri:seven-days-ja-verified-speakers', '801ad7503e62dfef078ebf845ec141b0ca9d5cdfe062d974318afd2fea4a3d02'), '9fd54cdbc9671226a175923d1274faa3d2728587b0f32be5b2aa7a44709a7962': ('vn_kirikiri:seven-days-ja-verified-speakers', '334b784a2682b8905d67bf00faf24592db8da28507c77fc70dfe29330455a7be'), 'a5b844edf2a66ce1c0523232147deb9eb8ec1e9d200fc73deb45be2c3443d73c': ('vn_kirikiri:seven-days-ja-verified-speakers', '14448c65e1ebc5eb1818418f8ea55e5fe4395d2db41860bcccb48c4566e6178c'), 'b32f72031503aabbc051ff6f7c6a4d77a5a8027e97860202505830e2a9f90c22': ('vn_kirikiri:seven-days-ja-verified-speakers', '6b1310ee141567c250c6990e1aa80b81dd43800dac92fca23800667c870993b0'), 'e919273364bb205f4f3ac165ac1510bfce636546a6f538cd74a7652cd9990082': ('vn_kirikiri:seven-days-ja-verified-speakers', '4dcfb155614f5a48b7e131d09292ec0e299cb246b92574464150d9228b7ca557'), '63f56490a54087ea298430939961cfed65e0c9c832dcb4d09552d00dfa7c79a4': ('vn_kirikiri:seven-days-ja-choice-cohort', '43ff7e9e90495dbf72477d6ecf4f6ec93df43a0e74b40c8df94ed102c4f827fe'), '8e88f586abe75aa940d8ed2e78366374923680b7dc947482d22d225f7d96868e': ('vn_kirikiri:seven-days-ja-verified-speakers', '8ab24ab8e2ec120e382913080fbaecc543ea48268094f226608c6097a84de3d9'), 'e9429085951771edd07bf747faec21b98d8a8bf7e41f731dc28dc6dfe063c54e': ('vn_kirikiri:seven-days-ja-verified-speakers', '58f3297e5e081647a97a0799a945224865e4952c0b4c0a58fa2edb5c73578082'), 'a418debf4ab3b53dd3063e587b0a241af8f61dfdb03ce359b00a2a20052d07a8': ('vn_kirikiri:seven-days-ja-verified-speakers', 'aac3c4100c04a0c3b3667ddf4cb22ba35c16b6ede750e2cd8d1f9e1ab4818d0e'), '34981ef3aa13208880ba430cd721f6a7c942dd2e37b7835bb9f34a2a36dd8c56': ('vn_kirikiri:seven-days-ja-choice-cohort', 'eedec0b736cfca9632095bf6f8f46900351b5a17292d65da82ef813938121f98'), '196a7391383746920f3b8e37e58043f8ab96536321d96df967e14af714e5e6c0': ('vn_kirikiri:seven-days-ja-verified-speakers', '6b70eff28fbf1f387619e3029a732d41ba9aca9026e1f90ea4949708ce2bef12'), 'dda7f849121cb6da621c2c2d9d1f638cab356a4556370953bd4d9b4138aa4ea0': ('vn_kirikiri:seven-days-ja-verified-speakers', 'c96965437b7103b66a87d924560bcd5a1cd1732a771dfd273cf512d02dc23834'), '72c4a88d25f6ce689674b15e6e85c15d27bd7a47352e74887839323d84e0b999': ('vn_kirikiri:seven-days-ja-verified-speakers', '6231eafb02a24a962b17947d1ea5fe19eb7394f06019020f8152c63446c56881'), '20fe6d415f63b3750fce922614b00ad2b0afdb5ee101fba3de36cd565333920d': ('vn_kirikiri:seven-days-ja-verified-speakers', '6e8a2444f3864cdaa1d9ca9335ac163023adf7ef9289b5f7e6f7e0dd2dd2ecb6'), '9ad09f1f863f19b30ffecb32cf654dffa53daf4a5c45c80999058f2b32e551d0': ('vn_kirikiri:seven-days-ja-choice-cohort', '30bb032fe9fe5ca6c99aa73ce211a42a203cda9968890fdb35f25bd67871059e'), '517307b0f20854d842eb1805f5b8ebcbb62f2bd46600fed22ea8e8286f02d22f': ('vn_kirikiri:seven-days-ja-verified-speakers', '125ebb2ef1dbbcc4d51b0afb3a15ea63e4a10b2294993ac71e5f0c7f61f73dd9'), '17f364ece385aa6ee19d191b056fa709dde3b30d91ac1b23fc633fdd0bcd7fa1': ('vn_kirikiri:seven-days-ja-verified-speakers', '746e0507821d6282aea409e476126b62f648e7be91058c2d618d39c76af41ad6'), '18e4907c8a6252bf0d7377f37b12a5d39fdf2d55792c3fc4d4ec1d5ed59718ea': ('vn_kirikiri:seven-days-ja-verified-speakers', '776f5ecc2a44e2424ca0aa5808bbad53bcdf383df319c506b95b457fd3aa6d88'), '207d2fb9de99285d35749b602aeeec7c8a9b98f8551e170f60c4ee8f4fc0eaed': ('vn_kirikiri:seven-days-ja-verified-speakers', '5c84cc7a6243316daeb0b2205683e6b9720f4a0993dfd3fc3dfbaa10f0bb0978'), 'cb94b917b93475d413662f0075505fab27799f8dd91fd572db814f7b5e402041': ('vn_kirikiri:seven-days-ja-verified-speakers', '8a5b570a73ae40e138dab3ec595dbd4da95a22e76a4928122ecef954ea7abcc2'), 'e20e45fbdc0de8a17c3abd1cb43f2f42d0fccf51ce85867e4b5d6e83e7a10bad': ('vn_kirikiri:seven-days-ja-verified-speakers', 'fe5e3621e65c36b7fd93178e760be8b93f609d79a41deaa71c10ae64b077df1e'), '1bff77643c93fe506a17aa7946d4855134dd1585ad333a9b0036c40d96eb0787': ('vn_kirikiri:seven-days-ja-paired-ruby-context-exact-anchors', '7986a04f1f9e3bab419a27f8c498b06ddd8d55af0c705a8fbde70d03a925bd4c'), '49e72e4d0c5b305ce4b52a24ca8b4613d36b453204a7c752cd20c39a5e6a86c0': ('vn_kirikiri:seven-days-ja-paired-ruby-context-exact-anchors', 'a00df292bf1000f7b8a1759e2df57d152842e041272590d02e64f84a5c955d67'), 'd651882a88691a0559f81a2ca8d872ed52cf21ff803efb39d153c37283d4376d': ('vn_kirikiri:seven-days-ja-verified-speakers', '45fafa6c12bf4844b6aa816ebb0858bb5dd6e8233946b12e7cc34c2ff221e33d'), '6d928e70f28b5923328fc4b62fa6ace66233662433ebe582cc781478581cad9f': ('vn_kirikiri:seven-days-ja-verified-speakers', 'ff5f1dc629611b2f4753c1a2e1914b59fc4d6e1c64fae55e6b865a803aacffef'), 'c58c94ff234051508425228e5e221fad24586dad1f76f5e56c79cf95d7b4c086': ('vn_kirikiri:seven-days-ja-boundary-literals', '307efbeb9e5ce85dc30bf9ecabb21b6ca94be5239bf4cbf84714ff990c1a7535')}

class Annotated:
    format_id=Glyphs.format_id
    api_version=1
    can_write=True
    version='1.0.0'

    def validate_config(self,config):
        if not isinstance(config,Mapping) or set(config)!={'scenario'} or type(config['scenario'])!=str or signature(config['scenario']) not in LAYOUTS:
            invalid()

    def scoped(self,config):
        self.validate_config(config)
        path=config['scenario']
        name,layout=LAYOUTS[signature(path)]
        codec=CODECS[name]()
        return Glyphs(path,codec,ANCHOR_CONFIG if name==SevenDaysJapaneseRubyContextExactAnchors.format_id else config,layout)

    def parse(self,raw,config):
        if type(raw)!=bytes:invalid()
        try:
            doc=self.scoped(config).parse(raw)
        except (UnicodeError,IndexError,KeyError,ValueError) as exc:
            raise FormatError('syntax','Invalid annotated script') from exc
        if len(doc.units)>MAX_UNITS or len(doc.units)!=len({u.key for u in doc.units}):invalid()
        return doc

    def render(self,document,translations,config):
        if type(document)!=Document or self.parse(document.raw,config)!=document:invalid()
        return self.scoped(config).render(document,translations)

class AnnotatedPackage(LinkedPackage):
    codec_id='vn_kirikiri:seven-days-ja-annotated-glyphs-package'

    def scenario_codec(self,path):
        if signature(path) in LAYOUTS:return Annotated()
        return super().scenario_codec(path)

