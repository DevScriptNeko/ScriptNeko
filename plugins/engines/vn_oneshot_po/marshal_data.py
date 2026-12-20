# SPDX-License-Identifier: GPL-3.0-only
"""Independent bounded read-only Ruby Marshal 4.8 data records.

No Ruby VM, constructors, callbacks, object imports or user-defined loaders run.
Only the tag families observed in the qualified OneShot data are admitted.
"""

from dataclasses import dataclass, field

MAX_BYTES = 16 * 1024**2
MAX_VALUES = 1000000
MAX_OBJECTS = 250000
MAX_SYMBOLS = 32768
MAX_DEPTH = 96
MAX_ITEMS = 250000
MAX_STRING = 1024**2


class MarshalError(ValueError):
    pass


@dataclass(slots=True, eq=False)
class Record:
    kind: str
    value: object = None
    ivars: dict = field(default_factory=dict)


class Reader:
    def __init__(self, raw, cancellation=None):
        if (
            type(raw) is not bytes
            or not 2 <= len(raw) <= MAX_BYTES
            or raw[:2] != b"\4\10"
        ):
            raise MarshalError("Expected bounded Ruby Marshal 4.8 data")
        self.raw, self.at = raw, 2
        self.objects, self.symbols, self.values = [], [], 0
        self.cancellation = cancellation

    def take(self, size):
        if type(size) is not int or size < 0 or size > len(self.raw) - self.at:
            raise MarshalError("Truncated native data record")
        value = self.raw[self.at : self.at + size]
        self.at += size
        return value

    def integer(self):
        control = int.from_bytes(self.take(1), "little", signed=True)
        if control == 0:
            return 0
        if control > 4:
            return control - 5
        if control < -4:
            return control + 5
        size = abs(control)
        value = int.from_bytes(self.take(size), "little")
        return value if control > 0 else value - (1 << (size * 8))

    def count(self, maximum):
        count = self.integer()
        if not 0 <= count <= min(maximum, len(self.raw) - self.at):
            raise MarshalError("Native record count exceeds its remaining-byte budget")
        return count

    def blob(self, maximum=MAX_STRING):
        return self.take(self.count(maximum))

    def allocated(self, kind, value=None):
        if len(self.objects) >= MAX_OBJECTS:
            raise MarshalError("Native object table exceeds its bound")
        record = Record(kind, value)
        self.objects.append(record)
        return record

    def symbol(self, depth):
        value = self.value(depth)
        if type(value) is not str:
            raise MarshalError("Native class/field name must be a symbol")
        return value

    def fields(self, depth):
        result = {}
        for _ in range(self.count(MAX_ITEMS)):
            key = self.symbol(depth + 1)
            if key in result:
                raise MarshalError("Duplicate native instance variable")
            result[key] = self.value(depth + 1)
        return result

    def value(self, depth=0):
        self.values += 1
        if depth > MAX_DEPTH or self.values > MAX_VALUES:
            raise MarshalError("Native data nesting/value budget exceeded")
        if self.cancellation is not None and self.values % 1024 == 0:
            self.cancellation.check()
        tag = self.take(1)
        if tag == b"0":
            return None
        if tag in (b"T", b"F"):
            return tag == b"T"
        if tag == b"i":
            return self.integer()
        if tag == b":":
            if len(self.symbols) >= MAX_SYMBOLS:
                raise MarshalError("Native symbol table exceeds its bound")
            raw = self.blob(4096)
            try:
                symbol = raw.decode("utf8", "strict")
            except UnicodeError as error:
                raise MarshalError("Native symbol must be UTF-8") from error
            self.symbols.append(symbol)
            return symbol
        if tag in (b";", b"@"):
            number = self.integer()
            table = self.symbols if tag == b";" else self.objects
            if not 0 <= number < len(table):
                raise MarshalError("Native link points outside an allocated table")
            return table[number]
        if tag == b'"':
            record = self.allocated("string")
            record.value = self.blob()
            return record
        if tag == b"[":
            record = self.allocated("array", [])
            for _ in range(self.count(MAX_ITEMS)):
                record.value.append(self.value(depth + 1))
            return record
        if tag in (b"{", b"}"):
            record = self.allocated("hash", [])
            for _ in range(self.count(MAX_ITEMS)):
                record.value.append((self.value(depth + 1), self.value(depth + 1)))
            if tag == b"}":
                record.ivars["default"] = self.value(depth + 1)
            return record
        if tag == b"o":
            record = self.allocated("object")
            record.value = self.symbol(depth + 1)
            record.ivars = self.fields(depth + 1)
            return record
        if tag == b"I":
            record = self.value(depth + 1)
            fields = self.fields(depth + 1)
            if type(record) is Record:
                if set(fields) & set(record.ivars):
                    raise MarshalError("Native wrapper overwrites an existing variable")
                record.ivars.update(fields)
            elif type(record) is not str:
                raise MarshalError("Unsupported native instance-variable wrapper")
            return record
        if tag == b"u":
            record = self.allocated("userdata")
            name = self.symbol(depth + 1)
            if name not in {"Table", "Tone", "Color"}:
                raise MarshalError("Unqualified native user-data class")
            record.value = (name, self.blob())
            return record
        if tag == b"f":
            record = self.allocated("float")
            record.value = self.blob(128)
            return record
        raise MarshalError("Unqualified native Marshal tag")


def parse(raw, cancellation=None):
    reader = Reader(raw, cancellation)
    result = reader.value()
    if reader.at != len(raw):
        raise MarshalError("Unexpected trailing native data")
    return result


def array(value):
    if type(value) is not Record or value.kind != "array":
        raise MarshalError("Expected a native array")
    return value.value


def object_fields(value, name):
    if type(value) is not Record or value.kind != "object" or value.value != name:
        raise MarshalError("Unexpected native RPG object role")
    return value.ivars


def string(value):
    if type(value) is not Record or value.kind != "string":
        raise MarshalError("Expected a native literal string")
    try:
        return value.value.decode("utf8", "strict")
    except UnicodeError as error:
        raise MarshalError("Native text is not UTF-8") from error


def message_values(root):
    """Native event message/continuation and choice operands, without execution."""
    if type(root) is not Record:
        return ()
    lists, seen = [], set()
    if root.kind == "object" and root.value == "RPG::Map":
        events = root.ivars.get("@events")
        if type(events) is not Record or events.kind != "hash":
            raise MarshalError("Native map needs its event table")
        for event_id, event in events.value:
            if type(event_id) is not int or event_id in seen:
                raise MarshalError("Native event IDs must be unique integers")
            seen.add(event_id)
            fields = object_fields(event, "RPG::Event")
            for page_no, page in enumerate(array(fields.get("@pages"))):
                fields = object_fields(page, "RPG::Event::Page")
                lists.append((event_id, page_no, array(fields.get("@list"))))
    elif root.kind == "array" and all(
        item is None
        or (
            type(item) is Record
            and item.kind == "object"
            and item.value == "RPG::CommonEvent"
        )
        for item in root.value
    ):
        for event in root.value:
            if event is None:
                continue
            fields = object_fields(event, "RPG::CommonEvent")
            event_id = fields.get("@id")
            if type(event_id) is not int or event_id in seen:
                raise MarshalError("Native common-event IDs must be unique integers")
            seen.add(event_id)
            lists.append((event_id, -1, array(fields.get("@list"))))
    result = []
    for event_id, page_no, commands in lists:
        for command_no, command in enumerate(commands):
            fields = object_fields(command, "RPG::EventCommand")
            code = fields.get("@code")
            if type(code) is not int:
                raise MarshalError("Native command code must be an integer")
            if code not in {101, 401, 102}:
                continue
            parameters = array(fields.get("@parameters"))
            if not parameters:
                raise MarshalError("Native text command has no operands")
            if code == 102:
                values = [string(item) for item in array(parameters[0])]
            else:
                text = string(parameters[0])
                values = [
                    (
                        text.rstrip("\0\t\n\v\f\r ")
                        if code == 401
                        else text.strip("\0\t\n\v\f\r ")
                    )
                ]
            for choice, text in enumerate(values):
                result.append((event_id, page_no, command_no, choice, code, text))
    return tuple(result)


def database_values(root, basename):
    """Only fields wrapped by the qualified native Language.initialize_database."""
    if basename not in {"Actors.rxdata", "Items.rxdata"}:
        return ()
    expected = "RPG::Actor" if basename == "Actors.rxdata" else "RPG::Item"
    names = ("@name",) if basename == "Actors.rxdata" else ("@name", "@description")
    result = []
    for ordinal, record in enumerate(array(root)):
        if record is None:
            continue
        fields = object_fields(record, expected)
        for name in names:
            text = string(fields.get(name))
            if text:
                result.append((ordinal, name, text))
    return tuple(result)
