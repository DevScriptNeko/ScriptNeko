# SPDX-License-Identifier: GPL-3.0-only
"""Expose exact NORCO English mirror and format-preserving Messenger fields."""

from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import re

from scriptneko.sdk import Document, FormatError, Unit

from .freeze import mapping
from .norco_expanded_resource_scope import APPROVED
from .norco_resource_bundle import NorcoResourceBundle, NorcoResourcePackage, RESOURCE_OBJECTS
from .norco_resource_labels import is_plain, labels
from .simple_textasset import decode, encode
from .snapshot import same
from .yarn_bundle import pack, unpack


FORMAT = 'vn_unity_container:norco-yarn-and-authored-resource-controls'
PACKAGE = 'vn_unity_container:norco-native-english-authored-resource-controls'
AMOUNT = re.compile(r'\$[1-9][0-9]{0,2}(?:,[0-9]{3})+\.[0-9]{2}')


def identity(value):
    return sha256(value.encode('utf-8')).hexdigest()


@dataclass(frozen=True, slots=True)
class Extra:
    key: str
    source: str
    slots: tuple
    role: str


@dataclass(frozen=True, slots=True)
class State:
    prior: Document
    extras: tuple


def checked_fields(assets, approved):
    seen=defaultdict(list)
    for member,raw in assets.items():
        for ordinal,row in enumerate(labels(decode(raw).text)):
            reference=identity(row.key)
            if reference in approved['mirrors'] or reference in approved['medical']:
                seen[reference].append(((member,ordinal),row))
    fields=[]
    for key,slots in sorted(approved['mirrors'].items()):
        observed=sorted(seen[key],key=lambda item:item[0])
        if [list(slot) for slot,_ in observed]!=slots or len({row.value for _,row in observed})!=1:
            raise FormatError('projection','Exact NORCO Resource mirrors changed ownership or disagree')
        fields.append(Extra('mirror-'+key,observed[0][1].value.strip(),tuple(slot for slot,_ in observed),'mirror'))
    for key,policy in sorted(approved['medical'].items()):
        observed=seen[key]
        if len(observed)!=1 or list(observed[0][0])!=policy['slot']:
            raise FormatError('projection','Exact NORCO Messenger Resource changed ownership')
        slot,row=observed[0]
        sender,separator,body=row.value.partition(': ')
        if not separator or body.count(': ') or identity(sender)!=policy['sender']:
            raise FormatError('projection','Exact NORCO Messenger sender delimiter changed')
        amounts=list(AMOUNT.finditer(body))
        if len(amounts)!=1 or body.count('$')!=1 or identity(amounts[0][0])!=policy['amount']:
            raise FormatError('projection','Exact NORCO Messenger price token changed')
        left,right=amounts[0].span()
        body_at=row.start+len(sender)+len(separator)
        for role,start,end in (('opening',body_at,body_at+left),('closing',body_at+right,row.end)):
            fields.append(Extra('medical-'+role+'-'+key,decode(assets[slot[0]]).text[start:end].strip(),
                                ((slot[0],start,end),),role))
    return tuple(fields)


def edits_for(document, updates, approved):
    assets={member:raw for member,raw in unpack(document) if member in RESOURCE_OBJECTS}
    fields=checked_fields(assets,approved)
    plans=defaultdict(list)
    for field in fields:
        if field.key not in updates:
            continue
        new=updates[field.key]
        if (not is_plain(new) or new.strip()!=new or not any(char.isalpha() for char in new)
                or len(new.encode('utf-8'))>4096 or (field.role!='mirror' and ':' in new)):
            raise FormatError('controls','Preserve exact NORCO Resource separators and price tokens')
        if field.role=='mirror':
            slots=[]
            for member,ordinal in field.slots:
                row=labels(decode(assets[member]).text)[ordinal]
                slots.append((member,row.start,row.end))
        else:
            slots=field.slots
        for member,start,end in slots:
            native=decode(assets[member]).text[start:end]
            lead=len(native)-len(native.lstrip())
            tail=len(native.rstrip())
            plans[member].append((start,end,native[:lead]+new+native[tail:]))
    return plans


class NorcoExpandedResources(NorcoResourceBundle):
    format_id = FORMAT

    def __init__(self):
        self.older=NorcoResourceBundle()
        self.approved=APPROVED
        if (self.approved.keys()!={'mirrors','medical'} or len(self.approved['mirrors'])!=8
                or len(self.approved['medical'])!=9 or self.approved['mirrors'].keys() & self.approved['medical'].keys()):
            raise FormatError('config','Invalid bounded NORCO Resource policy')

    def parse(self, raw, config):
        old=self.older.parse(raw,config)
        assets={member:body for member,body in unpack(raw) if member in RESOURCE_OBJECTS}
        extra=checked_fields(assets,self.approved)
        units=old.units+tuple(Unit(field.key,field.source,order=order)
                              for order,field in enumerate(extra,len(old.units)))
        return Document(FORMAT,raw,units,State(old,extra),old.diagnostics)

    def render(self, document, translations, config):
        if type(document) is not Document or type(document.raw) is not bytes:
            raise FormatError('snapshot','Expected the inspected NORCO native Resource document')
        baseline=self.parse(document.raw,config)
        if not same(document,baseline):
            raise FormatError('snapshot','NORCO native Resource projection changed')
        try:
            updates=mapping(translations)
        except ValueError as error:
            raise FormatError('mapping','Invalid NORCO Resource translations') from error
        if any(type(value) is not str for value in updates.values()):
            raise FormatError('mapping','NORCO Resource translations must be strings')
        if updates.keys()-{unit.key for unit in baseline.units}:
            raise FormatError('unknown_unit','Edit only qualified NORCO dialogue and Resource values')
        extra_keys={field.key for field in baseline.state.extras}
        older=self.older.render(baseline.state.prior,{key:value for key,value in updates.items() if key not in extra_keys},config)
        changes=edits_for(older,{key:value for key,value in updates.items() if key in extra_keys},self.approved)
        revised=[]
        for key,body in unpack(older):
            if key in changes:
                native=decode(body)
                text=native.text
                for start,end,value in sorted(changes[key],reverse=True):
                    text=text[:start]+value+text[end:]
                body=encode(native,text)
            revised.append((key,body))
        packed=pack(tuple(revised))
        fresh=self.parse(packed,config)
        if [(u.key,u.source,u.speaker) for u in fresh.units]!=[
                (u.key,updates.get(u.key,u.source),u.speaker) for u in baseline.units]:
            raise FormatError('projection','NORCO Resource edits changed a protected type or speaker')
        return packed


class NorcoExpandedResourcesPackage(NorcoResourcePackage):
    codec_id = PACKAGE

    def __init__(self,cancellation=None):
        super().__init__(cancellation)
        self.format=NorcoExpandedResources()


# SPDX-License-Identifier: GPL-3.0-only
# Staging suffix for the exact English Resource controls projection.


CALLER_FORMAT = 'vn_unity_container:norco-yarn-and-reviewed-display-controls'
CALLER_PACKAGE = 'vn_unity_container:norco-native-english-reviewed-display-controls'
CALLER_SLOTS = {'013d6fd3ff33f7fb5f0521f8d9967f3d082d6f009d48ba5e20828bd8c626e57c': ('object-000204',
                                                                      10,
                                                                      '8f91f21be821e995e6f3e21160abeea233396227b63f5d2342d5d1a63980a7b7'),
 '02aafefe0ba322e7721859b1640d44c6ee1e404de77c0036c332c2b591a1c8ae': ('object-000165',
                                                                      0,
                                                                      '41c75942fa237836474bbbba2c63efd753e9166f305851d619a2dba711b6e091'),
 '05ea518c94a61d156e3af0c1c6d427d00bdbb34040f747e53835a3c03ce8e2ec': ('object-000314',
                                                                      28,
                                                                      'a32028b1d2ba5a0eee129feea11a1207beef719ee2b41389a6ded978a4ed5633'),
 '1829b58deb6920badafdf2f108d4cabb57d4afe2395e01a7374659f476e1fe0f': ('object-000150',
                                                                      51,
                                                                      '0999137d0b5c5ee9379b0c5cfa1d0541dc0dcc5ab9c1d370c71cef5352e18d19'),
 '1fc2b6397deae1f8573dda18138c9c3549e2f95c0c780539962f9686ee099713': ('object-000190',
                                                                      16,
                                                                      '553abefdf7c0fcbd59e5ddfb85d2162a896ec49d3d608f8e404983540018f517'),
 '22a81cdcb9fdb835fdc4b68f493ea52ffc1f6da1451ccedb1aa01e5d8864a2d0': ('object-000243',
                                                                      0,
                                                                      '8f63742d053ba848bdfea087e9cb7934a4353e5f16e312838db6468870a4dd19'),
 '48bf49b94f1f418916cd0f70a6b2527fb590cfe0b221e6f6bfa8cf6e15ed7338': ('object-000343',
                                                                      3,
                                                                      '734097d85ad698512e869afbbd61c7fe61e14f6cb14045775c3b0eac64ed662a'),
 '4a2560196ccdd1c64b38bfe0e593bf68a01cf5f10d13c5da4316ab2f14f78dfb': ('object-000243',
                                                                      4,
                                                                      '13ea61eb33b41e9e0e06d3aeff9c89da83e3e6d13ce123506f6d96e4950b71b8'),
 '514f0ae851031eba726a80c219eafc48154efcca809baea2bb4f8c3ec966f27c': ('object-000150',
                                                                      50,
                                                                      '51ccd58694b5ad00014c537c7d7e017b93e0682e3703c1de4041c856006d6fbe'),
 '61fc093ac4e7ff8ef7a42d76c46606d530cee2514061ba346eed401526567ce7': ('object-000243',
                                                                      3,
                                                                      '13ea61eb33b41e9e0e06d3aeff9c89da83e3e6d13ce123506f6d96e4950b71b8'),
 '66a7ae71c5971ac43b0507aaa72edc59e25889e4c9d51cfea110990ca12092cd': ('object-000205',
                                                                      62,
                                                                      'aa9c977fcd275f87135c1874663c150c9f91a6abf98789dbc98df19f77e59ca2'),
 '68cf6a335f2ea9e2dc8325f5fd1e8529aa779b315ff3ac9d6fe2764a6d1f27d6': ('object-000343',
                                                                      8,
                                                                      '734097d85ad698512e869afbbd61c7fe61e14f6cb14045775c3b0eac64ed662a'),
 '7b37de03cd9701cbfbf71844db5b7e05b012dc66bdd0b17cf00ba9a606a274ae': ('object-000150',
                                                                      54,
                                                                      'aa9c977fcd275f87135c1874663c150c9f91a6abf98789dbc98df19f77e59ca2'),
 '8614cb9bc16734fbc791a10805f1e8b9fbae997d366fc7a59588600dfde03e16': ('object-000176',
                                                                      2,
                                                                      '52a8ef32a73f7391e9a8b6e77458951803f0e2070818d2cf2215b87d70609289'),
 '8bc738c17a75945acc3a34cc6a834c0bbfdd14a7e55f56c545b29a46dca76907': ('object-000314',
                                                                      32,
                                                                      'cbd26baf2f056f7906875a8fdb16949a1d200e9a4242464f8211f4ad7002c00f'),
 '91f8df0200ad297a61b98c87b67ce93291895bcf8bd2cf9e8cfc344906a246b2': ('object-000176',
                                                                      10,
                                                                      '734097d85ad698512e869afbbd61c7fe61e14f6cb14045775c3b0eac64ed662a'),
 '9824df28ed46ad4c7e4385ce26f562e08b98d02275793a21c5f4e03214585ea9': ('object-000175',
                                                                      7,
                                                                      'aa9c977fcd275f87135c1874663c150c9f91a6abf98789dbc98df19f77e59ca2'),
 '99251cf9bba8860906a1ca7e3a0546ef1fd2a4cd3f89e52e25b0e590e531f212': ('object-000216',
                                                                      3,
                                                                      '8f91f21be821e995e6f3e21160abeea233396227b63f5d2342d5d1a63980a7b7'),
 'b1e5ee2760cd42cc2ab762743fbbdbddeed11d8aa4a90548ddc8900471ce4374': ('object-000225',
                                                                      5,
                                                                      '5eebc4f8ba8c97f67607984144dfd62da45545855b178c226f7ec4f07b65d0ba'),
 'bd800779f34ae1a7f730b901f8de7d9575bdb0630a2677259c39456c05547498': ('object-000316',
                                                                      3,
                                                                      '1e7135195493a4280f99bebb56291ad9aa081a86cc0d9e685c5883047c3b2720'),
 'd85dfb8eaa33a17fc4b64aa35f6f6b6f25c4e6778c4657b623b273c7d9187cbb': ('object-000150',
                                                                      53,
                                                                      'eda01fe4f8a5213d3aa463b7a61f7ff2030b403b16fa385b491d20fd6fd55dde'),
 'dee2c014910539561af86973d697585177d711877289ddd58fb7e97b297b7596': ('object-000276',
                                                                      12,
                                                                      '734097d85ad698512e869afbbd61c7fe61e14f6cb14045775c3b0eac64ed662a'),
 'df1f2db1329f7629f23ed3c046136fe88d4b06b4d13b16dab78a7bc6915a960e': ('object-000300',
                                                                      25,
                                                                      'ffc68e8e3adf17b7a4f45d1af164c2ac044b0a20d09c1f3f5246539edf7b2c7a'),
 'e6f45b5770a0083686ab8f28dff66acf1d92e215c03002cdc9bdd139ed85936b': ('object-000316',
                                                                      6,
                                                                      '7d77fcd9723444d3fc30319cbc6bfe41dfcb6aa5cbf4d03842eae3796667f7b6'),
 'ebf60a6581a7de63b876a5ec4a615e566a0757f795bd664b09910f43b7deffa1': ('object-000176',
                                                                      11,
                                                                      '734097d85ad698512e869afbbd61c7fe61e14f6cb14045775c3b0eac64ed662a')}
DUPLICATE_SLOTS = ('10378ba3a9f3aff7cdc68a71933aeb0df93f8ab2497b09b0b76eb735393b5746',
 (('object-000294',
   30,
   '4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945'),
  ('object-000411',
   38,
   '4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945')))
DISPLAY_TOKENS = re.compile(
    r'<(?:/?(?:b|br)|/(?:color|size)|(?:color|size)=[^<>\r\n]+)>|\\n|<-|->|[#"$]'
    r'|[0-9][0-9,.]*|\{[^{}\r\n]+\}|[\[\]]'
)


def display_fingerprint(value):
    import json

    return identity(json.dumps(DISPLAY_TOKENS.findall(value)))


def reviewed_display_fields(entries):
    observed = defaultdict(list)
    shared_key,shared_slots = DUPLICATE_SLOTS
    for member,body in entries:
        if member not in RESOURCE_OBJECTS:
            continue
        for ordinal,row in enumerate(labels(decode(body).text)):
            key = identity(row.key)
            if key in CALLER_SLOTS or key == shared_key:
                observed[key].append((member,ordinal,row))
    fields = []
    for key,(owner,position,pin) in CALLER_SLOTS.items():
        matches = observed[key]
        if len(matches) != 1:
            raise FormatError('projection', 'NORCO reviewed display row lost its unique native key')
        member,ordinal,row = matches[0]
        if (member,ordinal) != (owner,position) or display_fingerprint(row.value) != pin:
            raise FormatError('projection', 'NORCO reviewed display row changed ownership or controls')
        fields.append(Extra('display-'+key,row.value.strip(),((member,row.start,row.end),),'display'))
    duplicates = sorted(observed[shared_key],key=lambda item:(item[0],item[1]))
    if [(member,ordinal,display_fingerprint(row.value)) for member,ordinal,row in duplicates] != list(shared_slots):
        raise FormatError('projection', 'NORCO authored duplicate label slots changed')
    for member,ordinal,row in duplicates:
        key = 'display-'+shared_key+'-'+member+'-'+str(ordinal)
        fields.append(Extra(key,row.value.strip(),((member,row.start,row.end),),'display'))
    return tuple(fields)


class NorcoCallerResources(NorcoExpandedResources):
    format_id = CALLER_FORMAT

    def __init__(self):
        self.older = NorcoExpandedResources()
        if len(CALLER_SLOTS) != 25 or len(DUPLICATE_SLOTS) != 2 or len(DUPLICATE_SLOTS[1]) != 2:
            raise FormatError('config', 'Register the 25 reviewed NORCO English display controls')

    def parse(self, raw, config):
        prior = self.older.parse(raw,config)
        fields = reviewed_display_fields(unpack(raw))
        units = prior.units + tuple(Unit(field.key,field.source,order=order)
                                    for order,field in enumerate(fields,len(prior.units)))
        return Document(self.format_id,raw,units,State(prior,fields),prior.diagnostics)

    def render(self, document, translations, config):
        if type(document) is not Document or type(document.raw) is not bytes:
            raise FormatError('snapshot', 'Expected the inspected NORCO display document')
        baseline = self.parse(document.raw,config)
        if not same(document,baseline):
            raise FormatError('snapshot', 'NORCO display source snapshot changed')
        try:
            updates = mapping(translations)
        except ValueError as error:
            raise FormatError('mapping', 'Invalid NORCO display translations') from error
        if updates.keys()-{unit.key for unit in baseline.units}:
            raise FormatError('unknown_unit', 'Edit only qualified NORCO dialogue or display labels')
        if not updates:
            return baseline.raw
        display_keys = {field.key for field in baseline.state.extras}
        inherited = {key:value for key,value in updates.items() if key not in display_keys}
        previous = self.older.render(baseline.state.prior,inherited,config)
        entries = unpack(previous)
        changes = defaultdict(list)
        for field in reviewed_display_fields(entries):
            if field.key not in updates:
                continue
            value = updates[field.key]
            if (type(value) is not str or value != value.strip() or len(value.encode('utf-8')) > 4096
                    or not is_plain(DISPLAY_TOKENS.sub('',value)) or not any(c.isalpha() for c in value)
                    or DISPLAY_TOKENS.findall(value) != DISPLAY_TOKENS.findall(field.source)):
                raise FormatError('controls', 'Keep the existing NORCO formatting tokens, separators and numbers')
            (member,start,end), = field.slots
            changes[member].append((start,end,value))
        rebuilt = []
        for member,body in entries:
            if member in changes:
                native = decode(body)
                text = native.text
                for start,end,value in sorted(changes[member],reverse=True):
                    original = text[start:end]
                    lead = len(original)-len(original.lstrip())
                    tail = len(original.rstrip())
                    text = text[:start]+original[:lead]+value+original[tail:]+text[end:]
                body = encode(native,text)
            rebuilt.append((member,body))
        result = pack(tuple(rebuilt))
        reopened = self.parse(result,config)
        if [(unit.key,unit.source,unit.speaker) for unit in reopened.units] != [
                (unit.key,updates.get(unit.key,unit.source),unit.speaker) for unit in baseline.units]:
            raise FormatError('projection', 'NORCO display projection or speaker association changed')
        return result


class NorcoCallerResourcesPackage(NorcoExpandedResourcesPackage):
    codec_id = CALLER_PACKAGE

    def __init__(self, cancellation=None):
        super().__init__(cancellation)
        self.format = NorcoCallerResources()


# SPDX-License-Identifier: GPL-3.0-only
# Scoped suffix for the exact loose NORCO save logo.

from struct import pack as pack_png_integer
from zlib import crc32

from scriptneko.sdk import GameAssetError, RasterImageCodec


class NorcoSaveIcon(RasterImageCodec):
    codec_id = 'vn_unity_container:norco-loose-save-icon'
    version = '1.0.0'
    _size = 68095
    _ceiling = 128 * 1024
    _end = bytes.fromhex('0000000049454e44ae426082')

    def __init__(self):
        super().__init__(self.codec_id,version=self.version)

    def validate_config(self, config):
        super().validate_config(config)
        if config['format']!='png':
            raise GameAssetError('config', 'Select the original NORCO save icon PNG')

    def decode(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or not self._size<=len(raw)<self._ceiling:
            raise GameAssetError('limit', 'NORCO save icon is outside the qualified PNG byte extents')
        document = super().decode(raw,config)
        if len(document.frames)!=1 or (document.frames[0].width,document.frames[0].height)!=(228,128):
            raise GameAssetError('geometry', 'Retain the original 228 by 128 NORCO save icon dimensions')
        return document

    def encode(self, document, replacements, config):
        self.validate_config(config)
        packed = super().encode(document,replacements,config)
        if packed==document.raw:
            return packed
        if not packed.endswith(self._end) or len(packed)>=self._ceiling:
            raise GameAssetError('limit', 'Rebuilt NORCO save icon is outside the native PNG transport bound')
        if len(packed)<=self._size:
            # Private ancillary PNG data keeps the existing stock delta usable for small transparent images.
            missing = max(self._size+1-len(packed),12)
            payload = b'npAd'+bytes(missing-12)
            chunk = pack_png_integer('>I',len(payload)-4)+payload+pack_png_integer('>I',crc32(payload))
            packed = packed[:-len(self._end)]+chunk+self._end
        return packed


# SPDX-License-Identifier: GPL-3.0-only
"""Detached, exact NORCO scene label codec for plain TextMeshPro text."""

from dataclasses import dataclass
from hashlib import sha256
from struct import pack as pack_scene_word, unpack_from as unpack_scene_word
from unicodedata import category

from .freeze import configuration, mapping
from .snapshot import same
from scriptneko.sdk import Document, FormatError, Unit


SCENE_VARIANT = 'norco-textmeshpro-scene-literals-v1'
SCENE_MAX_TEXT_BYTES = 4096
SCENE_OFFSET, SCENE_TAIL = 88, 408
SCENE_STOCK_SLOTS = {'level129-30': ('fbd1dbf91597734640b4a601121d3935f200172ffe5605642191686cf8c4f513', '1cf696e1603fa7d42f15909cf4c754becf12eda030dc0c786a4967298722682e'), 'level19-1216': ('e81e0ee2a8465ae9d710ddefc11595195fedaa92257920a6aac9370c50c9b281', '9c8ea86f1f36b3f06f192c2d893baa8db65840ab057a699ae4ea9e84538962ee'), 'level19-1217': ('b687f6054922ffb4fff1a373ad85ef1c1aefc063666cf064ebb223414e461ac8', '9c8ea86f1f36b3f06f192c2d893baa8db65840ab057a699ae4ea9e84538962ee'), 'level19-1024': ('ff68e9ebd1a02a2e3680c1f375cdf149845a23e342463f670e64db32e7250ef6', '55e94e871ab549dc97a0942d3e48701e6713965dc41411cf2e11f5b5c045c91b'), 'level19-1227': ('0a9ce1103eb1c1c84602803d0ec57d28ff9837e4563b279fb2505d1736d2e93a', '9c8ea86f1f36b3f06f192c2d893baa8db65840ab057a699ae4ea9e84538962ee'), 'level19-1023': ('23686159b5255df8bfef02d0751e5185c72d6716fe88f58068f585a3e9150343', '55e94e871ab549dc97a0942d3e48701e6713965dc41411cf2e11f5b5c045c91b'), 'level19-995': ('6e2b24284b3f44957fe46b36f406f96d6f0e8724c20b820b3300fc3dccb17354', '9c8ea86f1f36b3f06f192c2d893baa8db65840ab057a699ae4ea9e84538962ee'), 'level19-997': ('af2500ac5af930fe1f0498936e1f2316eb89f11405e4b970493a9657f1fe9a73', '9c8ea86f1f36b3f06f192c2d893baa8db65840ab057a699ae4ea9e84538962ee'), 'level19-998': ('dd84064c9347cdde75e0a10e800b2bb4162d6247708b4056942b3f6c6567c9af', '9c8ea86f1f36b3f06f192c2d893baa8db65840ab057a699ae4ea9e84538962ee'), 'level19-999': ('11e3d73a0fd6bf1bb335939050d9ee525d4f746cde3e32d5f54f7669cedfc7d5', '9c8ea86f1f36b3f06f192c2d893baa8db65840ab057a699ae4ea9e84538962ee'), 'level19-1000': ('7bbdaaf103db2837d7e6b219fa3f9fbad3f5892fbf355834cb035606c30bf25c', '9c8ea86f1f36b3f06f192c2d893baa8db65840ab057a699ae4ea9e84538962ee'), 'level19-1003': ('730d39331b777e65030d261fb8ac420ba4dcd575b5bee4982d172c41736c4e05', '9c8ea86f1f36b3f06f192c2d893baa8db65840ab057a699ae4ea9e84538962ee'), 'level19-1208': ('6d24946b9fc01b7650516e607b62d3d18d1158ba36e914921dc274e231b360ec', '9c8ea86f1f36b3f06f192c2d893baa8db65840ab057a699ae4ea9e84538962ee'), 'level19-1209': ('40a7d41720ec9c114f1b48cbf325a0c0b4ffc8a0d4efe6739dda5c64bf81b411', '9c8ea86f1f36b3f06f192c2d893baa8db65840ab057a699ae4ea9e84538962ee'), 'level19-1210': ('ab960c252ca25fe0ecae655061f0d8614fa524715f0876522d84b93eef3d66e5', '9c8ea86f1f36b3f06f192c2d893baa8db65840ab057a699ae4ea9e84538962ee'), 'level19-1211': ('e773fd95acea491b64e2cad72fb8f25fb84801656aedbc95a96e0dfe60bed87a', '9c8ea86f1f36b3f06f192c2d893baa8db65840ab057a699ae4ea9e84538962ee'), 'level19-1212': ('cbbf427c7c206844f97df6cc74125954a4438aac99978a17db6c787bc99e0e45', '9c8ea86f1f36b3f06f192c2d893baa8db65840ab057a699ae4ea9e84538962ee'), 'level19-1213': ('a97e08e22dc3cb564c27d83e2216057a2a7a364f4ccd2cc87ff0009ba2a58313', '9c8ea86f1f36b3f06f192c2d893baa8db65840ab057a699ae4ea9e84538962ee'), 'level19-1215': ('ae66cb789e2d95758f1284edb4cab644326250012bd060a272230d12062da72a', '9c8ea86f1f36b3f06f192c2d893baa8db65840ab057a699ae4ea9e84538962ee')}


def scene_literal_bytes(value):
    if (type(value) is not str or not value.strip() or len(value) > SCENE_MAX_TEXT_BYTES
            or any(char in '<>{}[]%@#\\' or category(char) in {'Cc', 'Cf', 'Cs', 'Zl', 'Zp'} for char in value)):
        raise FormatError('literal', 'Enter one plain line without markup, controls, or line breaks')
    raw = value.encode('utf-8')
    if len(raw) > SCENE_MAX_TEXT_BYTES:
        raise FormatError('limit', 'The native scene label cannot exceed 4096 UTF-8 bytes')
    return raw


@dataclass(frozen=True)
class SceneState:
    slot: str
    header: bytes
    tail: bytes


class NorcoSceneLiterals:
    api_version, version = 1, '1.0.0'
    format_id = 'vn_unity_container:norco-scene-literals'

    @staticmethod
    def validate_config(config):
        try:
            config = configuration(config)
        except ValueError as error:
            raise FormatError('config', 'Select a reviewed NORCO scene label') from error
        if (set(config) != {'variant', 'slot'} or config['variant'] != SCENE_VARIANT
                or type(config['slot']) is not str or config['slot'] not in SCENE_STOCK_SLOTS):
            raise FormatError('config', 'Select a reviewed NORCO scene label')

    def parse(self, raw, config):
        self.validate_config(config)
        slot = config['slot']
        if type(raw) is not bytes or not SCENE_OFFSET + 4 + SCENE_TAIL < len(raw) <= SCENE_OFFSET + 4 + SCENE_MAX_TEXT_BYTES + SCENE_TAIL + 3:
            raise FormatError('bounds', 'Native scene label exceeds the reviewed object shape')
        size = unpack_scene_word('<I', raw, SCENE_OFFSET)[0]
        end = SCENE_OFFSET + 4 + size
        aligned = (end + 3) & ~3
        if not 0 < size <= SCENE_MAX_TEXT_BYTES or len(raw) != aligned + SCENE_TAIL or any(raw[end:aligned]):
            raise FormatError('bounds', 'Native scene label length or alignment is damaged')
        header, tail = raw[:SCENE_OFFSET], raw[aligned:]
        if (sha256(header).hexdigest(), sha256(tail).hexdigest()) != SCENE_STOCK_SLOTS[slot]:
            raise FormatError('identity', 'Native scene owner, font settings, or render metadata changed')
        try:
            value = raw[SCENE_OFFSET + 4:end].decode('utf-8')
        except UnicodeDecodeError as error:
            raise FormatError('literal', 'Native scene label is not UTF-8') from error
        scene_literal_bytes(value)
        return Document(self.format_id, raw, (Unit(slot, value, order=0),), SceneState(slot, header, tail))

    def render(self, document, translations, config):
        if type(document) is not Document:
            raise FormatError('snapshot', 'Use the native scene label snapshot')
        baseline = self.parse(document.raw, config)
        if not same(document, baseline):
            raise FormatError('snapshot', 'Native scene label snapshot changed')
        try:
            edits = mapping(translations, 1)
        except ValueError as error:
            raise FormatError('mapping', 'Select the exact editable scene label') from error
        state = baseline.state
        if set(edits) - {state.slot}:
            raise FormatError('identity', 'Only the reviewed native scene label can be edited')
        if not edits:
            return baseline.raw
        value = edits[state.slot]
        text = scene_literal_bytes(value)
        revised = state.header + pack_scene_word('<I', len(text)) + text + bytes(-len(text) % 4) + state.tail
        reopened = self.parse(revised, config)
        if reopened.state != state or reopened.units[0].source != value:
            raise FormatError('snapshot', 'Native scene label or render metadata changed during serialization')
        return revised
