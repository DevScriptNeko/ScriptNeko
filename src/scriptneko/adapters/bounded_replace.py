"""Isolated stdlib re worker: bounded input/output, deadline and concurrency.

The worker only sees strings/options over stdin; it imports no host state.
"""
import json
from pathlib import Path
import re
import subprocess
import sys
from threading import BoundedSemaphore

_SLOTS = BoundedSemaphore(2)
MAX_TEXT = 1000000
MAX_TOTAL = 8000000


def transform(texts, options):
    expression = options['find_text'] if options['use_regex'] else re.escape(options['find_text'])
    if options['whole_word'] and not options['use_regex']:
        expression = r'\b' + expression + r'\b'
    pattern = re.compile(expression, 0 if options['case_sensitive'] else re.IGNORECASE)
    replacement = options['replace_with_text']
    # Validate replacement escapes/references even when the input has no matches.
    pattern.sub(replacement, '')
    result, total = [], 0
    for text in texts:
        if len(text) > MAX_TEXT:
            raise OverflowError('An entry exceeds the batch text limit')
        parts, end, length = [], 0, 0
        for match in pattern.finditer(text):
            # Bound expansion before allocating a large backreference result.
            if '\\' in replacement:
                group_max = max((len(match.group(i) or '') for i in range(pattern.groups + 1)), default=0)
                if len(replacement) * (group_max + 1) > MAX_TEXT:
                    raise OverflowError('Replacement expansion exceeds the batch limit')
            value = match.expand(replacement)
            length += match.start() - end + len(value)
            if length > MAX_TEXT:
                raise OverflowError('Replacement result exceeds the entry limit')
            parts.extend((text[end:match.start()], value))
            end = match.end()
        length += len(text) - end
        total += length
        if length > MAX_TEXT or total > MAX_TOTAL:
            raise OverflowError('Replacement result exceeds the batch limit')
        parts.append(text[end:])
        result.append(''.join(parts))
    return result


def bounded_replace(texts, options, *, timeout=5):
    from scriptneko.services.edits import EditError
    if not _SLOTS.acquire(blocking=False):
        raise EditError('unavailable', 'Batch preview workers are busy; retry later')
    try:
        try:
            response = subprocess.run([sys.executable, '-I', '-B', str(Path(__file__).resolve()), '--worker'],
                input=json.dumps([texts, options], ensure_ascii=True), capture_output=True, text=True,
                encoding='utf-8', timeout=timeout,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except subprocess.TimeoutExpired as error:
            raise EditError('invalid', 'Pattern exceeded the preview time limit') from error
        except OSError as error:
            raise EditError('unavailable', 'Batch preview worker unavailable') from error
        if response.returncode:
            raise EditError('unavailable', 'Batch preview worker failed')
        result = json.loads(response.stdout)
        if 'error' in result:
            raise EditError(result['code'], result['error'])
        return result['texts']
    finally:
        _SLOTS.release()


if __name__ == '__main__':
    try:
        texts, options = json.load(sys.stdin)
        result = {'texts':transform(texts, options)}
    except (re.error, IndexError, ValueError, RecursionError):
        result = {'code':'invalid', 'error':'Invalid pattern or replacement'}
    except OverflowError as error:
        result = {'code':'too_large', 'error':str(error)}
    print(json.dumps(result, ensure_ascii=True))
