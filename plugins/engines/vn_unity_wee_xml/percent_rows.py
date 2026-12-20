# SPDX-License-Identifier: GPL-3.0-only
"""WEE HD route literals with original numeric-percent labels preserved."""
from collections.abc import Mapping
import re

from scriptneko.sdk import Cancellation, Document, FormatError, Unit

from . import wee_xml
from .route_rows import WeeHdLocaleRows
from .textasset_v17 import decode, encode

ID = "vn_unity_wee_xml:hd-numeric-percent-rows"
CONFIG = {"variant":"wee-hd-locale-numeric-percent-rows-v1"}
PERCENT = re.compile(r"(?<![\w%])([0-9]+(?:[.,][0-9]+)?)([ \u00a0\u202f]?)%(?![%\w])")


def tokens(value):
    if type(value) is not str or value.lstrip().startswith(("*",";")):
        return None
    if not wee_xml.plain(value.replace("%", "P")):
        return None
    parts = tuple(PERCENT.findall(value))
    return parts if len(parts)==value.count("%") else None


def parse_rows(native, check):
    normalized, locale, settings = WeeHdLocaleRows.normalize(native)
    current=decode(normalized)
    raw=current.text.encode("utf8")
    admit=(lambda s:wee_xml.plain(s) or tokens(s) is not None) if locale.locale in ("en","fr") else wee_xml.plain
    try:
        rows=wee_xml.parse(raw,settings["language"],check,admit=admit)
    except wee_xml.InvalidXML as error:
        raise FormatError("xml","Unsupported WEE HD XML grammar") from error
    return locale, rows


class WeeHdNumericPercentRows:
    api_version=1
    format_id=ID
    version="1.0.0"

    def __init__(self,cancellation=None):
        self.cancellation=cancellation if cancellation is not None else Cancellation()

    def parse_with_cancellation(self, raw, config, cancellation):
        return type(self)(cancellation).parse(raw,config)

    def render_with_cancellation(self, document, translations, config, cancellation):
        return type(self)(cancellation).render(document,translations,config)

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config)!=CONFIG:
            raise FormatError("config","Select the exact WEE HD numeric percent variant")

    def parse(self,raw,config):
        self.validate_config(config)
        self.cancellation.check()
        witness,rows=parse_rows(raw,self.cancellation.check)
        units=tuple(Unit(row.key,row.value,speaker=row.speaker,order=i) for i,row in enumerate(rows))
        return Document(ID,raw,units,(witness,rows))

    def render(self,document,translations,config):
        self.validate_config(config)
        if type(document) is not Document or not isinstance(translations,Mapping):
            raise FormatError("contract","Expected an original WEE HD XML document and replacement mapping")
        source=self.parse(document.raw,config)
        if source!=document or source.state!=document.state:
            raise FormatError("snapshot","WEE HD original XML projection differs")
        if set(translations)-{unit.key for unit in source.units}:
            raise FormatError("key","Replacement does not name an editable WEE HD row")
        native=decode(source.raw)
        # EN and FR markers have equal byte length, so normalizing FR to EN for
        # the strict, legacy XML parser does not disturb any selected byte span.
        xml=native.text.encode("utf8")
        witness,rows=source.state
        pieces,cursor,total=[],0,0
        for row in rows:
            self.cancellation.check()
            target=translations.get(row.key,row.value)
            if target==row.value:
                continue
            previous = tokens(row.value) if "%" in row.value else ()
            new = tokens(target)
            if new is None or new != previous or (new and witness.locale == "ja"):
                raise FormatError("controls","Preserve all original numeric percentages and their spacing")
            try:
                text=target.replace("&","&amp;").encode("utf8")
            except UnicodeError as error:
                raise FormatError("encoding","WEE HD replacement requires valid UTF-8") from error
            pieces.extend((xml[cursor:row.start],text))
            total+=len(text)
            if total>wee_xml.MAX_XML:
                raise FormatError("limit","WEE HD replacements exceed the native byte budget")
            cursor=row.end
        if not pieces:
            return source.raw
        pieces.append(xml[cursor:])
        rebuilt=b"".join(pieces)
        if len(rebuilt)>wee_xml.MAX_XML:
            raise FormatError("limit","WEE HD rebuilt XML exceeds the native byte budget")
        result=encode(native,rebuilt.decode("utf8"))
        fresh=self.parse(result,config)
        if tuple((u.key,u.source,u.speaker) for u in fresh.units)!=tuple(
            (u.key,translations.get(u.key,u.source),u.speaker) for u in source.units
        ):
            raise FormatError("projection","Replacement altered WEE HD row identity")
        return result

