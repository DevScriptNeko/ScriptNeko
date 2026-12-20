"""XML recipe selection with comments, namespaces and inline elements retained."""

from collections import Counter
import re
from xml.dom import Node, minidom
from xml.etree import ElementTree as ET
from .contracts import Document, FormatError, Unit
from .text import Text
from .recipes import validate_xml_config
from .xml_security import MAX_XML_BYTES, validate_xml


def elements(node):
    for child in node.childNodes:
        if child.nodeType == Node.ELEMENT_NODE:
            yield child
            yield from elements(child)


def inner(node):
    mixed = any(c.nodeType == Node.ELEMENT_NODE for c in node.childNodes)
    return "".join(
        c.toxml()
        if mixed
        else c.data
        if c.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE)
        else ""
        for c in node.childNodes
    )


def namespace_scope(node):
    """Declarations visible at a node, with the nearest binding taking priority."""
    scope = {}
    while node is not None:
        if node.nodeType == Node.ELEMENT_NODE:
            for name, value in node.attributes.items():
                if name == "xmlns" or name.startswith("xmlns:"):
                    scope.setdefault(name, value)
        node = node.parentNode
    return scope


def inline_signature(node):
    # Namespace declarations describe scope, not translatable tag attributes.
    return Counter(
        (element.namespaceURI, element.localName, tuple(sorted(
            ((attr.namespaceURI or "", attr.localName, attr.value)
             for attr in element.attributes.values()
             if attr.name != "xmlns" and not attr.name.startswith("xmlns:"))
        )))
        for element in elements(node)
    )


class XmlFormat:
    api_version = 1
    format_id = "xml"

    def parse(self, raw, config):
        validate_xml_config(config)
        if len(raw) > MAX_XML_BYTES:
            raise FormatError('limit', 'XML exceeds the 32 MiB input limit')
        text = Text.decode(raw, config)
        validate_xml(text.content, dtd_code='xml_dtd')
        try:
            tree = ET.fromstring(text.content)
            dom = minidom.parseString(text.content)
        except Exception as exc:
            raise FormatError("xml", "Malformed XML document") from exc
        mapping = dict(zip(tree.iter(), elements(dom)))
        namespaces = config.get("namespace_map", {})
        base = config.get("base_unit_xpath")
        identity = config['id_source']
        source_path = config['source_path']
        if not all((base, identity, source_path)):
            raise FormatError(
                "recipe", "XML requires base_unit_xpath, id_source and source_path"
            )
        units, references = [], {}
        try:
            selected = tree.findall(base, namespaces)
            for row in selected:
                key_node = (
                    None if identity.startswith("@") else row.find(identity, namespaces)
                )
                key = (
                    row.get(identity[1:])
                    if identity.startswith("@")
                    else (key_node.text if key_node is not None else None)
                )
                source = row.find(source_path, namespaces)
                if source is None:
                    continue
                if not key:
                    raise FormatError("key", "XML unit has no ID")
                if key in references:
                    raise FormatError("duplicate_key", "Duplicate XML unit ID", key)
                target = row.find(config.get("target_path", "target"), namespaces)

                def field(path):
                    if not path:
                        return None
                    if path.startswith("@"):
                        return row.get(path[1:])
                    node = row.find(path, namespaces)
                    return node.text if node is not None else None

                gender = next(
                    (
                        v
                        for query in config.get(
                            "gender_xpath_queries", [config.get("gender_path")]
                        )
                        if (v := field(query))
                    ),
                    "unknown",
                )
                gender = config.get("gender_map", {}).get(
                    gender.lower(),
                    {"m": "M", "male": "M", "f": "F", "female": "F"}.get(
                        gender.lower(), gender
                    ),
                )
                units.append(
                    Unit(
                        key,
                        inner(mapping[source]),
                        inner(mapping[target]) if target is not None else None,
                        field(config.get("speaker_path")),
                        gender,
                        len(units),
                    )
                )
                references[key] = (mapping[row], mapping[source], mapping.get(target))
        except (SyntaxError, KeyError) as exc:
            raise FormatError("recipe", "Invalid XML path or namespace prefix") from exc
        # State is the text plus selectors. Render reparses, never mutates this snapshot.
        return Document(self.format_id, raw, tuple(units), (text, dom, references))

    @staticmethod
    def preview_rows(document, limit=5):
        """Standalone XML for the same units selected by parse; never mutate state."""
        references = document.state[2]
        rows = []
        for unit in document.units[:limit]:
            row = references[unit.key][0]
            clone = row.cloneNode(deep=True)
            for name, value in namespace_scope(row).items():
                clone.setAttribute(name, value)
            rows.append(clone.toxml())
        return rows

    @staticmethod
    def _create_target(dom, config, key):
        """Create a detached simple element matching the selector's namespace."""
        path = config.get("target_path", "target")
        namespaces = config.get("namespace_map", {})
        expanded = re.fullmatch(r"\{([^}]*)\}([^{}]+)", path)
        if expanded:
            uri, qualified = expanded.groups()
            prefix = None
        else:
            prefix, separator, local = path.partition(":")
            qualified = path
            if separator:
                uri = namespaces.get(prefix)
                if not uri:
                    raise FormatError("target_path", "Unknown XML target namespace prefix", key)
            else:
                prefix = None
                uri = namespaces.get("", "")
        # Ask the XML parser to validate names/bindings; don't accept XPath
        # predicates or missing nested paths as literal element names.
        target = dom.createElementNS(uri or None, qualified)
        target.setAttribute("xmlns:" + prefix if prefix else "xmlns", uri)
        try:
            ET.fromstring(target.toxml())
        except (ET.ParseError, ValueError) as exc:
            raise FormatError(
                "target_path", "Missing XML target must be a simple element name; nested paths require a dedicated adapter", key
            ) from exc
        return target

    @classmethod
    def validate_write_targets(cls, document, config):
        """Preview capability check for every unit; never modify the document."""
        if config.get("write_target", False):
            scratch = minidom.Document()
            for key, (_, _, target) in document.state[2].items():
                if target is None:
                    cls._create_target(scratch, config, key)

    def render(self, document, translations, config):
        fresh = self.parse(document.raw, config)
        text, dom, references = fresh.state
        for key, value in translations.items():
            row, source, target = references[key]
            destination = source
            if config.get("write_target", False):
                if target is None:
                    target = self._create_target(dom, config, key)
                    row.appendChild(target)
                destination = target
            if any(c.nodeType == Node.ELEMENT_NODE for c in source.childNodes):
                scope = namespace_scope(source)
                scope.setdefault("xmlns", "")
                scope.update({("xmlns:" + prefix if prefix else "xmlns"): uri
                              for prefix, uri in config.get("namespace_map", {}).items()})
                wrapper = dom.createElement("fragment")
                for name, uri in scope.items():
                    wrapper.setAttribute(name, uri)
                fragment_xml = wrapper.toxml()[:-2] + f">{value}</fragment>"
                validate_xml(fragment_xml, dtd_code='xml_dtd', malformed_code='inline_xml')
                try:
                    fragment = minidom.parseString(fragment_xml)
                except Exception as exc:
                    raise FormatError(
                        "inline_xml",
                        "Translation must preserve well-formed inline XML",
                        key,
                    ) from exc
                if inline_signature(source) != inline_signature(fragment.documentElement):
                    raise FormatError(
                        "inline_xml",
                        "Translation changed inline tags or attributes",
                        key,
                    )
                children = [
                    dom.importNode(child, True)
                    for child in fragment.documentElement.childNodes
                ]
                # Imported nodes lose the fragment wrapper's namespace scope.
                # Materialize it on each top-level element before serialization.
                for child in children:
                    if child.nodeType == Node.ELEMENT_NODE:
                        for name, uri in scope.items():
                            if not child.hasAttribute(name):
                                child.setAttribute(name, uri)
            else:
                children = [dom.createTextNode(value)]
            for child in list(destination.childNodes):
                destination.removeChild(child)
            for child in children:
                destination.appendChild(child)
        rendered = "".join(child.toxml() for child in dom.childNodes)
        declaration = re.match(r"\s*(<\?xml\b.*?\?>)", text.content)
        if declaration:
            # Retain the original encoding declaration and separator.
            end = declaration.end(1)
            separator = re.match(r"\s*", text.content[end:])[0]
            rendered = declaration[1] + separator + rendered
        rendered = (
            rendered.replace("\r\n", "\n")
            .replace("\r", "\n")
            .replace("\n", text.newline)
        )
        if text.content.endswith(("\r", "\n")) and not rendered.endswith(text.newline):
            rendered += text.newline
        validate_xml(rendered, dtd_code='xml_dtd')
        encoded = text.encode(rendered)
        if len(encoded) > MAX_XML_BYTES:
            raise FormatError('limit', 'XML exceeds the 32 MiB output limit')
        return encoded
