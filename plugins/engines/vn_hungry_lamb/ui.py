# SPDX-License-Identifier: GPL-3.0-only
"""Explicit English columns of five local tab-separated Unity TextAssets."""
from scriptneko.sdk import Document, Unit, FormatError
from plugins.vn_unity_container.tina_book import BookReader
from plugins.vn_unity_container.freeze import configuration, mapping
from .dialogue import TOKENS,require,pack

ID='vn_hungry_lamb:ui'
NAMES={889:'UAP_InternalLocalization',224:'AdvErrorMsg',225:'SystemText',226:'ErrorMsg',228:'ExampleText'}
COUNTS=dict(zip(NAMES.values(),(46,18,40,31,25)))
HEAD=('Key','Japanese','English')
UAP=('LANGUAGE','English','German','French','Spanish')

class UI:
    api_version=1
    format_id=ID
    version='1.0.0'

    def validate_config(self,config):
        try:
            cfg=dict(configuration(config))
        except ValueError as exc:
            raise FormatError('config','Expected a known UI table') from exc
        require(set(cfg)=={'table'} and cfg['table'] in COUNTS)

    def parse(self,raw,config):
        self.validate_config(config)
        table=config['table']
        require(type(raw) is bytes and 32<=len(raw)<=1024**2)
        reader=BookReader(raw)
        reader.position=0
        require(reader.string().text==table)
        script=reader.string()
        require(reader.position==len(raw))
        lines=script.text.splitlines(keepends=True)
        header=tuple(lines[0].lstrip('\ufeff').rstrip('\r\n').split('\t'))
        require(header==(UAP if table==NAMES[889] else HEAD))
        result=[]
        offsets=[]
        for idx,line in enumerate(lines[1:],1):
            values=line.rstrip('\r\n').split('\t')
            if not any(v.strip() for v in values):continue
            extra=len(values)==4 and header==HEAD and not values[2] and values[3].strip()
            require(len(values)==len(header) or extra)
            col=3 if extra else header.index('English')
            if not values[col].strip():continue
            require(values[0].strip())
            # Extra-column labels are kept in column 4. Never shift a tab.
            prefix='overflow' if extra else 'english'
            result.append(Unit(f'{prefix}-{idx:03}',values[col],order=len(result)))
            offsets.append((idx,col))
        require(len(result)==COUNTS[table])
        return Document(ID,raw,tuple(result),(script.start,tuple(lines),tuple(offsets)))

    def render(self,document,translations,config):
        require(type(document) is Document)
        fresh=self.parse(document.raw,config)
        require(fresh==document)
        try:
            targets=mapping(translations,64)
        except ValueError as exc:
            raise FormatError('targets','Unexpected UI translation map') from exc
        require(set(targets)<={u.key for u in fresh.units})
        start,rows,offsets=fresh.state
        lines=list(rows)
        for unit,(i,col) in zip(fresh.units,offsets,strict=True):
            original=unit.source
            value=targets.get(unit.key,original)
            if value==original:continue
            require(type(value) is str and value.strip() and len(value)<=4096 and value.isprintable())
            require(TOKENS.findall(value)==TOKENS.findall(original))
            line=lines[i]
            body=line.rstrip('\r\n')
            cells=body.split('\t')
            cells[col]=value
            lines[i]='\t'.join(cells)+line[len(body):]
        result=document.raw[:start]+pack(''.join(lines))
        reread=self.parse(result,config)
        require([(u.key,u.source) for u in reread.units]==[(u.key,targets.get(u.key,u.source)) for u in fresh.units])
        return result
