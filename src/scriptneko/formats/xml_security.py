"""Bound untrusted XML before constructing or recursively walking any DOM."""
from xml.parsers import expat

from .contracts import FormatError

MAX_XML_BYTES = 32 * 1024 * 1024
MAX_XML_LEVELS = 128
MAX_XML_ELEMENTS = 2_000_000


def validate_xml(raw, *, dtd_code='xml_security', malformed_code='xml'):
    """The event parser does not fetch resources or expand declared entities.

    Call with bytes or an already decoded string, before ElementTree/minidom.
    Callers retain their format-specific diagnostic codes; policy is shared.
    """
    if len(raw) > MAX_XML_BYTES:
        raise FormatError('limit', 'XML exceeds the 32 MiB input limit')
    depth = nodes = 0
    parser = expat.ParserCreate()

    def start(_name, _attrs):
        nonlocal depth, nodes
        depth, nodes = depth + 1, nodes + 1
        if depth > MAX_XML_LEVELS or nodes > MAX_XML_ELEMENTS:
            raise FormatError('limit', 'XML exceeds 128 levels or 2000000 elements')

    def end(_name):
        nonlocal depth
        depth -= 1

    def forbid_declaration(*_args):
        raise FormatError(dtd_code, 'XML DTDs and declared entities are unsupported')

    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.StartDoctypeDeclHandler = forbid_declaration
    parser.EntityDeclHandler = forbid_declaration
    parser.ExternalEntityRefHandler = forbid_declaration
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    try:
        parser.Parse(raw, True)
    except FormatError:
        raise
    except (expat.ExpatError, ValueError) as error:
        raise FormatError(malformed_code, 'Malformed XML document') from error
