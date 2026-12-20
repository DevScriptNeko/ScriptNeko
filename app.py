"""Compatible source launcher. Import is inert; call create_app explicitly."""
from pathlib import Path
import sys

# Preserve `python app.py` for existing source installs, including before uv sync.
_source = Path(__file__).resolve().parent / 'src'
if _source.is_dir():
    sys.path.insert(0, str(_source))
from scriptneko.platform_requirements import require_supported_runtime

require_supported_runtime()
from scriptneko import create_app


def main():
    from scriptneko.bootstrap.cli import main as run
    return run()


if __name__ == '__main__':
    main()
