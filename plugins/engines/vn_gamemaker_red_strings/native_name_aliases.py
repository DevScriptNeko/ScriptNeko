# SPDX-License-Identifier: GPL-3.0-only
"""Unregistered exact-source display-caption projection and native value model.

Keys are the actual immutable NAME/canonical source literals. They never replace
NAME arguments, actor IDs or native percent-name control rows.
"""
from collections import defaultdict
from dataclasses import dataclass
from hashlib import sha256
import json
import re
from scriptneko.sdk import Document, Unit, FormatError
from .native_safety import configuration, mapping, same
from .preformat_literals import plain

ID='vn_gamemaker_red_strings:source-name-display-aliases'
VARIANT='red-strings-exact-source-name-display-aliases-v1'
MAGIC=b'SNNAMEALIAS\x01\n'
MAX_BYTES=256*1024
LOCALES=('en','ja','pt','zh','de','es','fr','ru')


def fail(code,message):raise FormatError(code,message)


def native_value(value):
    return value.replace('¬23','#').replace('¬22','"').replace('¬3B',';').replace('’',"'")


def allowed(value):
    return plain(value) and value==value.strip() and len(value)<=256 and '’' not in value


def encode_value(value):
    if not allowed(value):fail('literal','Name caption contains unsupported controls, escapes or normalized apostrophe')
    encoded=value.replace('"','¬22').replace(';','¬3B')
    if native_value(encoded)!=value:fail('encoding','Native extra-dictionary decoding changes the name target')
    return encoded


def dump(data):
    return MAGIC+json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf8')+b'\n'


def stable_key(original):return 'name-caption-'+sha256(original.encode('utf8')).hexdigest()


def project(canonical_names,cached_names,aliases,*,locale,control_digest,cached_digest):
    originals=set(canonical_names.values())|set(cached_names)
    if set(aliases)-originals:fail('alias','Unknown native display alias key')
    rows=[{'key':stable_key(label),'original':label,'value':aliases.get(label,label),
           'canonical_name_keys':sorted(k for k,v in canonical_names.items() if v==label),
           'cached_occurrences':cached_names.get(label,0)} for label in sorted(originals)]
    result=dump({'schema_version':1,'source_locale':locale,'control_rows_sha256':control_digest,
                 'cached_NAME_sha256':cached_digest,'rows':rows})
    NativeNameAliases().parse(result,{'variant':VARIANT})
    return result


@dataclass(frozen=True)
class State:
    encoded_metadata: bytes


class NativeNameAliases:
    api_version,version,format_id=1,'1.0.0',ID

    @staticmethod
    def validate_config(config):
        try:value=configuration(config)
        except ValueError:fail('config','Unstable display-name alias configuration')
        if value!={'variant':VARIANT}:fail('config','Select the exact-source display-name alias variant')

    @staticmethod
    def metadata(data):
        return {**data,'rows':[{k:v for k,v in row.items() if k!='value'} for row in data['rows']]}

    @staticmethod
    def check_case_groups(rows):
        # The pinned original has distinct GosT/Gost source captions. Keep both
        # source identities; conservatively reject divergent translations of
        # case-colliding map keys rather than assume a runner comparison policy.
        groups=defaultdict(list)
        for row in rows:groups[row['original'].casefold()].append(row)
        for group in groups.values():
            if len(group)>1 and any(row['value']!=row['original'] for row in group):
                if len({row['value'] for row in group})!=1:
                    fail('alias_conflict','Case-colliding original caption keys require the same explicit display target')

    def data(self,raw):
        if type(raw) is not bytes or not len(MAGIC)<len(raw)<=MAX_BYTES or not raw.startswith(MAGIC):
            fail('limit','Expected bounded private name-caption projection')
        try:data=json.loads(raw[len(MAGIC):])
        except (ValueError,UnicodeError,RecursionError):fail('layout','Invalid native name-caption projection')
        if (type(data) is not dict or set(data)!={'schema_version','source_locale','control_rows_sha256','cached_NAME_sha256','rows'}
                or type(data['schema_version']) is not int or data['schema_version']!=1 or data['source_locale'] not in LOCALES
                or any(type(data[k]) is not str or re.fullmatch('[0-9a-f]{64}',data[k]) is None for k in ('control_rows_sha256','cached_NAME_sha256'))
                or type(data['rows']) is not list or not 1<=len(data['rows'])<=64):
            fail('metadata','Unsupported native name-caption metadata')
        originals=[]
        for row in data['rows']:
            if (type(row) is not dict or set(row)!={'key','original','value','canonical_name_keys','cached_occurrences'}
                    or type(row['original']) is not str or not allowed(row['original'])
                    or row['key']!=stable_key(row['original']) or not allowed(row['value'])
                    or type(row['cached_occurrences']) is not int or not 0<=row['cached_occurrences']<=100000
                    or type(row['canonical_name_keys']) is not list
                    or any(type(k) is not str or re.fullmatch(r'%name_[A-Za-z0-9_]+%',k) is None for k in row['canonical_name_keys'])
                    or row['canonical_name_keys']!=sorted(set(row['canonical_name_keys']))):
                fail('metadata','Invalid source name-caption identity or target')
            originals.append(row['original'])
        if originals!=sorted(set(originals)) or dump(data)!=raw:fail('layout','Name-caption projection is not unique and canonical')
        self.check_case_groups(data['rows'])
        return data

    def parse(self,raw,config):
        self.validate_config(config);data=self.data(raw)
        return Document(ID,raw,tuple(Unit(r['key'],r['value'],order=i) for i,r in enumerate(data['rows'])),
                        State(dump(self.metadata(data))))

    def render(self,document,replacements,config):
        if type(document) is not Document:fail('snapshot','Expected original name-caption document')
        before=self.parse(document.raw,config)
        if not same(document,before):fail('snapshot','Name-caption source metadata changed')
        try:changes=mapping(replacements,64)
        except ValueError:fail('mapping','Unstable name-caption targets')
        if set(changes)-{u.key for u in before.units}:fail('unit','Unknown native name-caption key')
        data=self.data(document.raw)
        for row in data['rows']:
            if row['key'] in changes:row['value']=changes[row['key']]
            encode_value(row['value'])
        result=dump(data);after=self.parse(result,config)
        if after.state!=before.state or not same(document,before):fail('snapshot','Name target changed source identity/control metadata')
        return result

    def aliases(self,raw,config):
        self.validate_config(config)
        return {r['original']:r['value'] for r in self.data(raw)['rows'] if r['value']!=r['original']}

    def native_rows(self,raw,config,*,newline='\r\n'):
        if newline not in ('\n','\r\n'):fail('encoding','Unsupported extra-table line ending')
        aliases=self.aliases(raw,config)
        return ''.join(k+'\t'+encode_value(v)+newline for k,v in sorted(aliases.items())).encode('utf8')
