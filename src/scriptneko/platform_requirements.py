"""Supported interpreter boundary; safe to run directly with Python -I -S."""
import sys


MINIMUM_VERSION = (3, 14, 8)
MAXIMUM_VERSION = (3, 15, 0)
RUNTIME_ERROR = (
    'Unsupported Python runtime. ScriptNeko requires a final Python release '
    '>=3.14.8,<3.15. Rebuild the locked environment with Install.ps1 or uv sync.'
)


def is_supported_runtime(version_info):
    """Prerelease builds are not accepted as evidence of a security patch."""
    return (MINIMUM_VERSION <= tuple(version_info[:3]) < MAXIMUM_VERSION
            and len(version_info) >= 4 and version_info[3] == 'final')


def require_supported_runtime():
    if not is_supported_runtime(sys.version_info):
        raise RuntimeError(RUNTIME_ERROR)


if __name__ == '__main__':
    try:
        require_supported_runtime()
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1) from None
