import json
import os
import copy
import tempfile
import threading
import secrets
import logging
from pathlib import Path
from scriptneko.bootstrap.configuration import VERSION, VERSION_KEY, upgrade, validate_current
from scriptneko.bootstrap.publication import replace_file

logger = logging.getLogger(__name__)


def _save_failure(operation, error):
    # Exception messages/tracebacks can include configuration values or paths.
    logger.warning('Configuration save failed: operation=%s exception=%s errno=%s winerror=%s',
                   operation, type(error).__name__, getattr(error, 'errno', None),
                   getattr(error, 'winerror', None))

NON_TRANSLATABLE_TEXTS = {"...", "…", "-", "??", "!!", "?", "!", "."}

# Project config files - NOT game content, never sent for translation/scanning.
PROJECT_META_FILES = {'prompt.txt', 'glossary.csv', 'characters.csv'}

from scriptneko.languages import DEFAULT_PROJECT_PROMPT, DEFAULT_TECHNICAL_PROMPT
from scriptneko.services.mcp_configuration import DEFAULT_MCP
from scriptneko.domain.ai_assistant_limits import DEFAULT_INSTALLATION_LIMITS

# Default configuration
DEFAULT_CONFIG = {
    VERSION_KEY: VERSION,
    'UI_TEMPLATE': 'neko',
    'PLUGINS': {},
    'DEFAULT_TRANSLATION_PROVIDER': '',
    'BATCH_SIZE': 50,
    'BATCH_DELAY': 0,
    'MAX_RETRIES': 6,
    'TIMEOUT_SECONDS': 120,
    'LOCK_TIMEOUT_SECONDS': 7200,
    'max_parallel': 5,
    'technical_prompt': DEFAULT_TECHNICAL_PROMPT,
    'default_project_prompt': DEFAULT_PROJECT_PROMPT,
    # Saved prompt presets, reusable from the New Project Wizard and per-project settings
    'PROMPT_PRESETS': [],
    'MCP': DEFAULT_MCP,
    'AI_CHAT_ENABLED': False,
    'AI_CHAT_DEFAULTS': {'provider': '', 'model': ''},
    'AI_CHAT_LIMITS': DEFAULT_INSTALLATION_LIMITS,
    'MCP_EPOCH': '',
    # Generated once per installation; never exposed by settings API.
    'SECRET_KEY': '',
    # Server port (restart required after change)
    'SERVER_PORT': 20134,
    'SERVER_HOST': '127.0.0.1',
    'TRUSTED_PROXY_NETWORKS': ['127.0.0.1/32', '::1/128'],
    'SESSION_COOKIE_SECURE': False,
}

class Config:
    """Manages application configuration."""
    
    def __init__(self, path):
        if path is None or not os.fspath(path):
            raise ValueError('Explicit configuration path required')
        # Anchor relative paths without following the final symlink: atomic
        # replacement must replace the selected entry, not its link target.
        self.path = os.fspath(Path(path).expanduser().absolute())
        self.lock = threading.RLock()
        loaded = self.load()
        config = upgrade(loaded)
        for key, value in DEFAULT_CONFIG.items():
            config.setdefault(key, copy.deepcopy(value))
        if not config.get('MCP_EPOCH'):
            config['MCP_EPOCH'] = secrets.token_hex(32)
        from scriptneko.bootstrap.settings import validate_config
        validate_config(config)
        if not config.get('SECRET_KEY') or config['SECRET_KEY'] == 'change_this_secret_key':
            config['SECRET_KEY'] = secrets.token_urlsafe(48)
        if config != loaded and not self.save(config):
            raise RuntimeError('Cannot persist configuration upgrade; original configuration retained')
        self.config = config
    
    def load(self):
        """Read unmodified input; conversion and defaults are published together."""
        if os.path.exists(self.path):
            try:
                with open(self.path, 'r', encoding='utf-8') as f:
                    def unique(pairs):
                        result = {}
                        for key, value in pairs:
                            if key in result:
                                raise ValueError('Duplicate configuration property')
                            result[key] = value
                        return result
                    def finite(_):
                        raise ValueError('Non-finite configuration number')
                    config = json.load(f, object_pairs_hook=unique, parse_constant=finite)
                    if not isinstance(config, dict):
                        raise ValueError('Configuration must be an object')
                    return config
            except Exception as e:
                raise RuntimeError('Configuration is unreadable; restore or repair it before starting') from e
        else:
            return {}
    
    def save(self, config_data):
        """Saves configuration to file."""
        temporary = None
        operation = 'create'
        try:
            with self.lock:
                with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=os.path.dirname(self.path),
                                                 prefix='.config-', suffix='.tmp', delete=False) as f:
                    temporary = f.name
                    operation = 'serialize'
                    json.dump(config_data, f, indent=2, ensure_ascii=False, allow_nan=False)
                    operation = 'flush'
                    f.flush()
                    operation = 'fsync'
                    os.fsync(f.fileno())
                operation = 'replace'
                replace_file(temporary, self.path)
            return True
        except Exception as error:
            _save_failure(operation, error)
            return False
        finally:
            if temporary:
                try:
                    os.unlink(temporary)
                except FileNotFoundError:
                    pass
                except OSError as error:
                    _save_failure('cleanup', error)
    
    def get(self, key, default=None):
        with self.lock:
            return copy.deepcopy(self.config.get(key, default))
    
    def plugin_enabled(self, pid, *, fallback, default):
        """Read one live flag atomically without copying settings or secrets."""
        with self.lock:
            entries = self.config.get('PLUGINS', {})
            key = pid if pid in entries else fallback
            return entries.get(key, {}).get('enabled', default) is True

    def update(self, new_config):
        with self.lock:
            updated = copy.deepcopy(self.config)
            updated.update(new_config)
            validate_current(updated)
            from scriptneko.bootstrap.settings import validate_config
            validate_config(updated)
            if not self.save(updated):
                return False
            self.config = updated
            return True
    
    def get_all(self):
        with self.lock:
            return copy.deepcopy(self.config)
