# SPDX-License-Identifier: GPL-3.0-only
"""Analogue Korean RPT display targets and locally recovered speaker aliases."""

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
import json
from struct import Struct
from string import printable

from scriptneko.sdk import Document, FormatError, Unit

from .compiled import _controls

ID = "vn_renpy_container:analogue-korean-rpt"
CONFIG = {"variant":"analogue-korean-rpt-v1"}
ENVELOPE = b"SN-ANALOGUE-KO\0"
U32 = Struct("<I")
MAX_NATIVE = 1024**2
MAX_CONTEXT = 256 * 1024
MAX_ROWS = 3014
MAX_TEXT = 8192


@dataclass(frozen=True, slots=True)
class Row:
    key: str
    marker: str
    value: str
    number: int


def bail(code, message):
    raise FormatError(code,message)


def separate(raw):
    offset=len(ENVELOPE)
    if type(raw) is not bytes or not raw.startswith(ENVELOPE) or len(raw) <= offset+4:
        bail("variant","Expected source-projected Analogue Korean RPT")
    size,=U32.unpack_from(raw,offset)
    start=offset+4
    stop=start+size
    if not 2 <= size <= MAX_CONTEXT or not 1 <= len(raw)-stop <= MAX_NATIVE:
        bail("bounds","Analogue Korean RPT source context exceeds its byte budget")
    try:
        labels=json.loads(raw[start:stop].decode("ascii"))
    except (UnicodeError,ValueError):
        bail("variant","Malformed Analogue Korean RPT context")
    if type(labels) is not dict or len(labels)>MAX_ROWS or any(
        len(k)!=64 or any(c not in "0123456789abcdef" for c in k)
        or type(v) is not str or not (v.isascii() and v.replace("_","").isalnum() and len(v)<=32)
        for k,v in labels.items()
    ):
        bail("variant","Invalid Analogue Korean RPT source actor data")
    return raw[:stop],raw[stop:],labels


def unquote(value):
    return value.replace("\\n","\n").replace("\\\\","\\")


def read_pairs(raw):
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_NATIVE:
        bail("bounds","Analogue Korean RPT text exceeds its byte budget")
    try:
        lines=tuple(b.decode("utf8") for b in raw.splitlines(keepends=True))
    except UnicodeError:
        bail("encoding","Analogue Korean RPT requires UTF-8")
    rows=[]
    keys=set()
    pending=None
    for i,line in enumerate(lines):
        text=line.rstrip()
        if not text or text.startswith("#"):
            continue
        if line.count("\n")>1 or ("\r" in line and not line.endswith("\r\n")) or text[:2] not in ('<"','>"','^"'):
            bail("variant","Analogue Korean RPT has unqualified physical rows")
        value=unquote(text[2:])
        if len(value)>MAX_TEXT:
            bail("bounds","Analogue Korean RPT field exceeds its display budget")
        if text[0]=="<":
            if pending is not None or not value:
                bail("variant","Analogue Korean RPT lookup key lacks its paired target")
            pending=value
        else:
            if pending is None or pending in keys or len(rows)>=MAX_ROWS:
                bail("variant","Analogue Korean RPT target lacks its unique lookup key")
            keys.add(pending)
            rows.append(Row(pending,text[0],value,i))
            pending=None
    if pending is not None or len(rows)!=MAX_ROWS:
        bail("variant","Analogue Korean RPT has an unqualified row count")
    return lines,tuple(rows)


def projection(rows,labels,visible):
    units=[]
    for i,r in enumerate(rows):
        value=visible(r)
        control=_controls(value)
        if control is not None and control[1] and "\\" not in value:
            key=sha256(r.key.encode("utf8")).hexdigest()
            units.append(Unit(f"rpt-{i+1:05d}",value,speaker=labels.get(key),order=i))
    return tuple(units)


class AnalogueKoreanRpt:
    api_version=1
    format_id=ID
    version="1.0.0"

    selector = CONFIG

    def validate_config(self,config):
        if not isinstance(config,Mapping) or dict(config)!=self.selector:
            bail("config","Select the exact Analogue Korean RPT variant")

    @staticmethod
    def suffix(row):
        return ""

    def visible(self,row):
        suffix=self.suffix(row)
        if suffix:
            if not row.value.endswith(suffix):
                bail("controls","The pinned Korean RPT suffix must remain exact")
            return row.value[:-len(suffix)]
        return row.value

    def parse(self,raw,config):
        self.validate_config(config)
        prefix,native,labels=separate(raw)
        lines,rows=read_pairs(native)
        return Document(self.format_id,raw,projection(rows,labels,self.visible),(prefix,lines,rows))

    def render(self,document,translations,config):
        if type(document) is not Document or not isinstance(translations,Mapping):
            bail("contract","Expected a parsed Analogue Korean RPT and translation mapping")
        original=self.parse(document.raw,config)
        if original!=document or original.state!=document.state:
            bail("snapshot","Analogue Korean RPT differs from native projection")
        if set(translations)-{unit.key for unit in original.units}:
            bail("key","Unselected Analogue Korean RPT target")
        prefix,source,rows=original.state
        lines=list(source)
        for unit in original.units:
            value=translations.get(unit.key,unit.source)
            if value==unit.source:
                continue
            row=rows[unit.order]
            if (type(value) is not str or not value or len(value)>MAX_TEXT or value!=value.rstrip()
                    or "\\" in value or _controls(value)!=_controls(unit.source)):
                bail("controls","Preserve Analogue Korean RPT display controls")
            # The custom ^ loader individually wraps non-ASCII codepoints.
            # An introduced wrapped control or untested character case is outside
            # this first exact writer. Existing authored non-ASCII keeps order.
            if row.marker=="^" and tuple(c for c in value if c not in printable)!=tuple(
                c for c in unit.source if c not in printable
            ):
                bail("controls","Preserve the original wrapped glyph sequence")
            ending="\r\n" if lines[row.number].endswith("\r\n") else "\n" if lines[row.number].endswith("\n") else ""
            lines[row.number]=row.marker+'"'+(value+self.suffix(row)).replace("\n","\\n")+ending
        if lines==list(source):
            return original.raw
        try:
            result=prefix+"".join(lines).encode("utf8")
        except UnicodeError:
            bail("encoding","Invalid Analogue Korean RPT target Unicode")
        checked=self.parse(result,config)
        if tuple((u.key,u.source,u.speaker) for u in checked.units)!=tuple(
            (u.key,translations.get(u.key,u.source),u.speaker) for u in original.units
        ):
            bail("projection","Analogue Korean RPT edits changed unit identity")
        return result



# The exact hashes bind suffix treatment to the qualified source lookup keys.
# The four native percentage values remain literal and the last control byte
# stays opaque. A blank alpha-zero label has no visible text to project.
EXTRA_ID = 'vn_renpy_container:analogue-korean-rpt-extra-targets'
EXTRA_CONFIG = {'variant': 'analogue-korean-rpt-extra-targets-v2'}
PINNED_SUFFIXES = {
    "be6c009958b8cb6fdedc7d85c7cc53659fa1b969fbb3c6d705cb86291ac8e2b1": ("^", " 0.1%"),
    "9d3e2ca0da7cdc67ada0cf310fa6d3bbd0d06055b3170767099572f30681bc92": ("^", " 20%"),
    "bc6c2fa3fcd506f13c419ced7d9751c8b564690a41b7e21e6c0d993586656c38": (">", " 0%"),
    "ab890f6d85b689fe78a723791739f767d74878a5d84335eddb19ca8b74a0e27b": (">", " 0%"),
    "f45dab995373b49412e83e86f64b399552d1f06670da985dce02703d7699fe47": (">", "\x12"),
}


class AnalogueKoreanExtendedRpt(AnalogueKoreanRpt):
    format_id=EXTRA_ID
    selector=EXTRA_CONFIG

    @staticmethod
    def suffix(row):
        pair=PINNED_SUFFIXES.get(sha256(row.key.encode("utf-8")).hexdigest())
        if pair is None:
            return ""
        marker,suffix=pair
        if row.marker!=marker:
            bail("controls","The pinned Korean RPT marker differs")
        return suffix
