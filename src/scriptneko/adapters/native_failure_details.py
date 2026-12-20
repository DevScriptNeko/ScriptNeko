"""Bounded private failure evidence for a single owned native operation.

No traceback, environment dump or raw application log is exposed. The same
projection serves both historical receipts and newly captured exceptions.
"""
import re

_CODE = re.compile(r'[a-z][a-z0-9_]{0,63}\Z')
_EXCEPTIONS = frozenset({'GameAssetError', 'ProjectError', 'EditError', 'PatchError', 'FormatError',
                        'PluginError', 'FileNotFoundError', 'PermissionError', 'OSError',
                        'ValueError', 'TypeError', 'KeyError', 'RuntimeError', 'UnicodeError',
                        'UnicodeEncodeError', 'UnicodeDecodeError', 'AssertionError', 'Error'})
_MASKS = (
    re.compile(r'(?im)^.*(?:traceback|file\s+[\"\x27].*line\s+\d+).*$'),
    re.compile(r'(?im)^.*\b(?:os\.environ|environment\s*(?:dump|variables|[:=])|environ\s*[:=(]).*$'),
    re.compile(r'(?i)\b(?:authorization|cookie|set-cookie)[\"\x27]?\s*[:=][^\r\n]+'),
    re.compile(r'(?i)\b(?:api[ _-]?key|access[ _-]?token|refresh[ _-]?token|token|password|passwd|secret|credential)\b[\"\x27]?\s*(?:is\s+|[:=]\s*)[^\r\n,;]+'),
    re.compile(r'(?i)\bBearer\s+\S+'),
    re.compile(r'\b(?:sk|api|token|secret)[-_][A-Za-z0-9_-]{8,}\b', re.I),
    re.compile(r'\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b'),
    re.compile(r'(?i)\b(?:https?|wss?|file)://[^\s<>\"\x27]+'),
    re.compile(r'[A-Za-z]:[\\/][^\r\n\"\x27<>]+'),
    re.compile(r'\\\\[^\r\n\"\x27<>]+'),
    re.compile(r'(?<![A-Za-z0-9])/(?:[^\s/\"\x27<>]+/)+[^\s\"\x27<>]*'),
    re.compile(r'(?<![A-Za-z0-9])(?:\d{1,3}\.){3}\d{1,3}(?![A-Za-z0-9])'),
    re.compile(r'\b[A-Za-z0-9.!#$%&\x27*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b'),
)


def safe_code(value, fallback='unavailable'):
    return value if type(value) is str and _CODE.fullmatch(value) else fallback


def _secrets(runtime):
    # Reuse the support bundle's canonical secret inventory, including plugin
    # settings declared secret/secret_list. Values never leave this function.
    try:
        from .support_diagnostics import _known_secrets
        return _known_secrets(runtime.config.get_all(), runtime.plugins)
    except Exception:
        # Do not publish arbitrary exception text if secret discovery fails.
        return None


def safe_text(value, secrets=()):
    if type(value) is not str:
        return ''
    value = value[:12000]
    for secret in secrets:
        value = value.replace(secret, '[redacted]')
    for pattern in _MASKS:
        value = pattern.sub('[redacted]', value)
    value = ''.join(character for character in value
                    if character in '\n\t' or ord(character) >= 32 and ord(character) != 127)
    return value.encode('utf-8', errors='replace').decode('utf-8')[:2000]


def capture_failure(runtime, error):
    diagnostic = getattr(error, 'diagnostic', None)
    code = safe_code(getattr(error, 'code', getattr(diagnostic, 'code', None)))
    if isinstance(error, FileNotFoundError):
        code = 'file_missing'
    elif isinstance(error, PermissionError):
        code = 'permission_denied'
    elif isinstance(error, OSError) and getattr(error, 'errno', None) == 28:
        code = 'disk_space'
    secrets = _secrets(runtime)
    # Class names come from a strict built-in/domain allowlist, never a plugin's
    # arbitrary type name or module path.
    name = type(error).__name__
    try:
        message = str(error)
    except Exception:
        message = 'Failure message could not be read.'
    location = getattr(error, 'location', getattr(diagnostic, 'location', ''))
    if type(location) is str and location:
        message += '\nLocation: ' + location[:300]
    result = {'code': code, 'exception': name if name in _EXCEPTIONS else 'Error',
              'message': safe_text(message, secrets) if secrets is not None else
                         'Failure message is unavailable because redaction could not be completed.'}
    return result


def project_failure(runtime, job, identity, project_id):
    """Read-only projection: pending/cancelled/ready operations have no error."""
    result = {'operation_id': identity, 'project_id': project_id,
              'state': job['state'], 'diagnostic': None}
    if job['state'] != 'failed':
        return result
    error = job.get('error') if type(job.get('error')) is dict else {}
    captured = error.get('details') if type(error.get('details')) is dict else None
    secrets = _secrets(runtime)
    result['diagnostic'] = {
        'code': safe_code(error.get('code')),
        'phase': safe_code((job.get('progress') or {}).get('phase'), 'prepare'),
        'exception': captured.get('exception') if captured and captured.get('exception') in _EXCEPTIONS else '',
        'message': safe_text((captured or error).get('message', ''), secrets) if secrets is not None else '',
        'legacy': captured is None,
    }
    return result
