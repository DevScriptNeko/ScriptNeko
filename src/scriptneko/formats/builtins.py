"""Built-in adapters use the same registration contract as extensions."""

from .registry import FormatRegistry
from .json_format import JsonFormat
from .csv_format import CsvFormat
from .xml_format import XmlFormat
from .line_formats import ScFormat, UnityFormat
from .msg_format import MsgFormat
from .spreadsheet import SpreadsheetFormat


def default_registry():
    registry = FormatRegistry()
    for adapter in (
        JsonFormat(),
        CsvFormat(),
        XmlFormat(),
        ScFormat(),
        UnityFormat(),
        MsgFormat(),
        SpreadsheetFormat("xlsx"),
        SpreadsheetFormat("xls"),
        SpreadsheetFormat("ods"),
    ):
        registry.register(adapter)
    return registry
