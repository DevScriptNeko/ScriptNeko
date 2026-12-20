# SPDX-License-Identifier: GPL-3.0-only
"""Native message format for bounded compact package intermediates."""
from dataclasses import dataclass
from struct import unpack_from
from scriptneko.sdk import Document,FormatError,GameAssetError
from .investigations_compact import compress,decompress,HEADER,MAGIC
from .investigations_qualified_text import InvestigationsQualifiedText,VARIANT as NATIVE,MAX_BYTES
from .freeze import configuration,mapping
from .snapshot import same

VARIANT='investigations-collection-compact-message-text-v1'


@dataclass(frozen=True)
class Snapshot:
    document:Document


class InvestigationsCompactText:
    api_version,version=1,'1.0.0'
    format_id='vn_unity_container:investigations-compact-text'

    def __init__(self):self.inner=InvestigationsQualifiedText()

    @staticmethod
    def config(config):
        try:safe=configuration(config)
        except ValueError as error:raise FormatError('config','Invalid compact message configuration') from error
        if set(safe)!={'variant','game'} or safe['variant']!=VARIANT or safe['game'] not in ('gk1','gk2'):
            raise FormatError('config','Select the exact compact Collection message variant')
        return safe

    def validate_config(self,config):self.config(config)

    def parse(self,raw,config):
        safe=self.config(config)
        if (type(raw) is not bytes or not HEADER<len(raw)<=MAX_BYTES+65536 or raw[:8]!=MAGIC
                or not 1<=unpack_from('<Q',raw,8)[0]<=MAX_BYTES):
            raise FormatError('limit','Compact message exceeds its native eight MiB decompression budget')
        try:body=decompress(raw)
        except GameAssetError as error:raise FormatError(error.code,str(error)) from error
        inner=self.inner.parse(body,{'variant':NATIVE,'game':safe['game']})
        return Document(self.format_id,raw,inner.units,Snapshot(inner))

    def render(self,document,translations,config):
        safe=self.config(config)
        if type(document) is not Document or document.format_id!=self.format_id:
            raise FormatError('snapshot','Expected the original compact message document')
        baseline=self.parse(document.raw,safe)
        if not same(document,baseline):raise FormatError('snapshot','Compact message source snapshot changed')
        try:targets=mapping(translations,100000)
        except ValueError as error:raise FormatError('mapping','Invalid compact message replacements') from error
        if not same(document,baseline):raise FormatError('snapshot','Compact message changed during caller callbacks')
        rendered=self.inner.render(baseline.state.document,targets,{'variant':NATIVE,'game':safe['game']})
        if not same(document,baseline):raise FormatError('snapshot','Compact message changed during native rendering')
        return document.raw if rendered==baseline.state.document.raw else compress(rendered)
