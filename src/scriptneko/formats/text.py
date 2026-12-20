"""Strict decoding and byte-preserving BOM/newline conventions."""

import codecs
from dataclasses import dataclass
from .contracts import FormatError


@dataclass(frozen=True)
class Text:
    content: str
    encoding: str
    bom: bytes = b""

    @classmethod
    def decode(cls, raw, config):
        encoding = config.get("encoding", "utf-8")
        bom = b""
        for marker, codec in (
            (codecs.BOM_UTF32_LE, "utf-32-le"),
            (codecs.BOM_UTF32_BE, "utf-32-be"),
            (codecs.BOM_UTF8, "utf-8"),
            (codecs.BOM_UTF16_LE, "utf-16-le"),
            (codecs.BOM_UTF16_BE, "utf-16-be"),
        ):
            if raw.startswith(marker):
                bom, encoding = marker, codec
                break
        if not bom and encoding.lower().replace("_", "-") == "utf-8-sig":
            encoding = "utf-8"  # codec must not introduce a BOM absent in input
        try:
            return cls(raw[len(bom) :].decode(encoding), encoding, bom)
        except (UnicodeError, LookupError) as exc:
            raise FormatError(
                "encoding", "Input cannot be decoded with the selected encoding"
            ) from exc

    @property
    def newline(self):
        return (
            "\r\n" if "\r\n" in self.content else "\r" if "\r" in self.content else "\n"
        )

    def encode(self, content):
        try:
            return self.bom + content.encode(self.encoding)
        except UnicodeError as exc:
            raise FormatError(
                "encoding", "Translation is not representable in the document encoding"
            ) from exc
