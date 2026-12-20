"""Own bounded data grammar; never invokes a Python serialization loader."""
from scriptneko.sdk import GameAssetError

MAX_BYTES = 32 * 1024**2
MAX_OPERATIONS = 2000000
MAX_VALUES = MAX_MEMO = 500000
MAX_STACK = 8192
MAX_DEPTH = 64
MAX_STRING = 4096
_MARK = object()


def fail(message):
    raise GameAssetError('index_data', message)


class DataVM:
    def __init__(self, raw, cancellation=None, *, sparse_py2_memo=False):
        if type(raw) is not bytes or not 3 <= len(raw) <= MAX_BYTES:
            fail('RPA data index exceeds its byte budget')
        if type(sparse_py2_memo) is not bool:
            fail('RPA memo policy must be an explicit boolean')
        self.raw, self.cancellation = raw, cancellation
        self.sparse_py2_memo = sparse_py2_memo
        self.at, self.frame = 0, None
        self.stack, self.memo, self.depths = [], {} if sparse_py2_memo else [], {}
        self.mark_positions = []
        self.owned = []  # Retain containers so their depth-map ids cannot be reused.
        self.values, self.operations = 0, 0

    def check(self):
        if self.cancellation is not None:
            self.cancellation.check()

    def take(self, count):
        end = self.at + count
        if count < 0 or end > len(self.raw) or (self.frame is not None and end > self.frame):
            fail('RPA data operand is truncated or straddles its frame')
        value = self.raw[self.at:end]
        self.at = end
        return value

    def number(self, count, signed=False):
        return int.from_bytes(self.take(count), 'little', signed=signed)

    def push(self, value):
        self.values += 1
        if self.values > MAX_VALUES or len(self.stack) >= MAX_STACK:
            fail('RPA data value or stack budget exceeded')
        self.stack.append(value)

    def container(self, value, children=()):
        depth = 1 + max((self.depths.get(id(child), 0) for child in children), default=0)
        if depth > MAX_DEPTH:
            fail('RPA data nesting exceeds its budget')
        self.depths[id(value)] = depth
        self.owned.append(value)
        return value

    def pop(self, count):
        if len(self.stack) < count or any(value is _MARK for value in self.stack[-count:]):
            fail('RPA data stack underflow or misplaced mark')
        values = self.stack[-count:]
        del self.stack[-count:]
        return values

    def marked(self):
        if not self.mark_positions:
            fail('RPA data mark is absent')
        position = self.mark_positions.pop()
        values = self.stack[position + 1:]
        del self.stack[position:]
        return values

    def extend(self, values, dictionary=False):
        if not self.stack or type(self.stack[-1]) is not (dict if dictionary else list):
            fail('RPA data mutation targets an invalid container')
        target = self.stack[-1]
        if len(target) + len(values) > MAX_VALUES:
            fail('RPA data container exceeds its item budget')
        if dictionary:
            if len(values) % 2:
                fail('RPA data dictionary has an incomplete pair')
            for key, value in zip(values[::2], values[1::2]):
                if type(key) is not str or key in target:
                    fail('RPA data dictionary requires unique text keys')
                target[key] = value
        else:
            target.extend(values)
        depth = 1 + max((self.depths.get(id(child), 0) for child in values), default=0)
        if depth > MAX_DEPTH:
            fail('RPA data nesting exceeds its budget')
        self.depths[id(target)] = max(self.depths[id(target)], depth)

    def run(self):
        if self.take(1) != b'\x80':
            fail('RPA data index needs an explicit supported protocol')
        protocol = self.number(1)
        if protocol not in (2, 3, 4, 5):
            fail('RPA data protocol is unsupported')
        if self.sparse_py2_memo and protocol != 2:
            fail('RPA Python2 memo policy requires protocol2')
        while self.at < len(self.raw):
            self.check()
            self.operations += 1
            if self.operations > MAX_OPERATIONS:
                fail('RPA data operation budget exceeded')
            if self.frame == self.at:
                self.frame = None
            operation = self.take(1)[0]
            if operation == 0x95:  # FRAME, never nested; no opcode may cross it.
                if protocol < 4 or self.frame is not None:
                    fail('RPA data frame is misplaced')
                count = self.number(8)
                if not count or count > len(self.raw) - self.at:
                    fail('RPA data frame extent is invalid')
                self.frame = self.at + count
            elif operation == ord('.'):
                if self.at != len(self.raw) or (self.frame is not None and self.at != self.frame):
                    fail('RPA data has trailing bytes after STOP')
                if len(self.stack) != 1 or type(self.stack[0]) is not dict:
                    fail('RPA data root must be exactly one dictionary')
                return self.stack[0], protocol
            elif operation == ord('('):
                if len(self.mark_positions) >= MAX_DEPTH:
                    fail('RPA data mark depth exceeds its budget')
                self.mark_positions.append(len(self.stack))
                self.push(_MARK)
            elif operation in (ord('}'), ord(']'), ord(')')):
                value = {} if operation == ord('}') else [] if operation == ord(']') else ()
                self.push(self.container(value))
            elif operation in (ord('K'), ord('M'), ord('J'), 0x8A, 0x8B):
                width = {ord('K'): 1, ord('M'): 2, ord('J'): 4}.get(operation)
                if width is None:
                    width = self.number(1 if operation == 0x8A else 4)
                    if width > 9:
                        fail('RPA data integer exceeds its numeric budget')
                value = self.number(width, operation in (ord('J'), 0x8A, 0x8B))
                if not 0 <= value <= 0xFFFFFFFFFFFFFFFF:
                    fail('RPA data integer must fit a nonnegative uint64')
                self.push(value)
            elif operation in (ord('X'), ord('T'), ord('U'), ord('B'), ord('C'), 0x8C, 0x8D, 0x8E):
                if (operation in (ord('B'), ord('C')) and protocol < 3
                        or operation in (0x8C, 0x8D, 0x8E) and protocol < 4):
                    fail('RPA data string opcode exceeds the declared protocol')
                width = 1 if operation in (ord('U'), ord('C'), 0x8C) else 8 if operation in (0x8D, 0x8E) else 4
                count = self.number(width)
                if count > MAX_STRING:
                    fail('RPA data string exceeds its byte budget')
                value = self.take(count)
                if operation not in (ord('B'), ord('C'), 0x8E):
                    try:
                        value = value.decode('utf-8', errors='strict')
                    except UnicodeError as error:
                        raise GameAssetError('index_data', 'RPA data strings require strict UTF8') from error
                self.push(value)
            elif operation in (0x85, 0x86, 0x87, ord('t')):
                values = self.marked() if operation == ord('t') else self.pop(operation - 0x84)
                self.push(self.container(tuple(values), values))
            elif operation in (ord('a'), ord('e'), ord('s'), ord('u')):
                dictionary = operation in (ord('s'), ord('u'))
                values = self.marked() if operation in (ord('e'), ord('u')) else self.pop(2 if dictionary else 1)
                self.extend(values, dictionary)
            elif operation in (ord('q'), ord('r'), 0x94):
                if operation == 0x94 and protocol < 4:
                    fail('RPA data memo opcode exceeds its protocol')
                position = len(self.memo) if operation == 0x94 else self.number(1 if operation == ord('q') else 4)
                if (position >= MAX_MEMO or len(self.memo) >= MAX_MEMO
                        or not self.stack or self.stack[-1] is _MARK):
                    fail('RPA data memo position or cardinality exceeds its budget')
                if self.sparse_py2_memo:
                    if position in self.memo:
                        fail('RPA Python2 memo overwrites are refused')
                    self.memo[position] = self.stack[-1]
                else:
                    if position != len(self.memo):
                        fail('RPA data memo requires bounded unique dense positions')
                    self.memo.append(self.stack[-1])
            elif operation in (ord('h'), ord('j')):
                position = self.number(1 if operation == ord('h') else 4)
                missing = position not in self.memo if self.sparse_py2_memo else position >= len(self.memo)
                if missing or type(self.memo[position]) not in (int, str, bytes):
                    fail('RPA data container aliases and undefined memo references are refused')
                self.push(self.memo[position])
            else:
                fail('RPA data opcode is outside the explicit primitive allowlist')
        fail('RPA data index is missing STOP')


def encode_index(entries, key, cancellation=None, *, protocol=4):
    """Own protocol2/4 subsets; no references, frames or executable objects."""
    if type(protocol) is not int or protocol not in (2, 4):
        fail('RPA generated data protocol is unsupported')
    result = bytearray(b'\x80' + bytes([protocol]) + b'}')

    def integer(value):
        if value <= 255:
            return b'K' + bytes([value])
        if value <= 65535:
            return b'M' + value.to_bytes(2, 'little')
        if value < 0x80000000:
            return b'J' + value.to_bytes(4, 'little')
        width = max(1, (value.bit_length() + 8) // 8)
        return b'\x8a' + bytes([width]) + value.to_bytes(width, 'little', signed=True)

    for name, offset, length in entries:
        if cancellation is not None:
            cancellation.check()
        raw_name = name.encode('utf-8')
        result += b'X' + len(raw_name).to_bytes(4, 'little') + raw_name + b']'
        prefix = b'U\0' if protocol == 2 else b'C\0'
        result += integer(offset ^ key) + integer(length ^ key) + prefix + b'\x87as'
        if len(result) + 1 > MAX_BYTES:
            fail('RPA generated data index exceeds its byte budget')
    return bytes(result) + b'.'
