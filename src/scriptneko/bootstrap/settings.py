"""Installation paths and validated process options; no filesystem writes."""
from dataclasses import dataclass
import ipaddress
import os
from pathlib import Path


@dataclass(frozen=True)
class DataPaths:
    root: Path

    @property
    def config(self): return self.root / 'config.json'
    @property
    def projects_config(self): return self.root / 'projects.json'
    @property
    def projects(self): return self.root / 'projects'
    @property
    def templates(self): return self.root / 'game_templates'
    @property
    def database(self): return self.root / 'translator.db'
    @property
    def api_log(self): return self.root / 'api_communication_log_xliff.txt'
    @property
    def error_log(self): return self.root / 'error_log_xliff.txt'

    @classmethod
    def select(cls, data_dir=None, *, environ=None):
        """CLI > environment > OS default, independent of files beside the code."""
        env = os.environ if environ is None else environ
        root = data_dir if data_dir is not None else env.get('SCRIPTNEKO_DATA_DIR')
        if root is not None and not os.fspath(root).strip():
            raise ValueError('Data directory must not be empty')
        if root is None:
            if os.name == 'nt':
                root = Path(env.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'ScriptNekoV3/data'
            else:
                root = Path(env.get('XDG_DATA_HOME') or Path.home() / '.local/share') / 'scriptneko-v3'
        return cls(Path(root).expanduser().resolve())


@dataclass(frozen=True)
class InstallationSettings:
    host: str = '127.0.0.1'
    port: int = 20134
    secure_cookie: bool = False
    trusted_proxy_networks: tuple[str, ...] = ('127.0.0.1/32', '::1/128')

    @classmethod
    def resolve(cls, config, *, environ=None, host=None, port=None):
        env = os.environ if environ is None else environ
        selected_host = host if host is not None else env.get('SCRIPTNEKO_HOST', config.get('SERVER_HOST', '127.0.0.1'))
        selected_port = port if port is not None else env.get('SCRIPTNEKO_PORT', config.get('SERVER_PORT', 20134))
        if not isinstance(selected_host, str) or not selected_host.strip() or any(c.isspace() for c in selected_host):
            raise ValueError('Invalid SERVER_HOST')
        if isinstance(selected_port, bool) or not str(selected_port).isdigit() or not 1 <= int(selected_port) <= 65535:
            raise ValueError('Invalid SERVER_PORT')
        secure = config.get('SESSION_COOKIE_SECURE', False)
        if not isinstance(secure, bool):
            raise ValueError('SESSION_COOKIE_SECURE must be boolean')
        networks = config.get('TRUSTED_PROXY_NETWORKS', ['127.0.0.1/32', '::1/128'])
        if not isinstance(networks, list) or any(not isinstance(n, str) for n in networks):
            raise ValueError('Invalid TRUSTED_PROXY_NETWORKS')
        for network in networks:
            ipaddress.ip_network(network)
        return cls(selected_host, int(selected_port), secure, tuple(networks))


def validate_config(data):
    InstallationSettings.resolve(data, environ={})
    if 'LARGE_GRAPHIC_PROJECTS' in data and type(data['LARGE_GRAPHIC_PROJECTS']) is not bool:
        raise ValueError('LARGE_GRAPHIC_PROJECTS must be boolean')
    hosts=data.get('TRUSTED_HOSTS')
    if hosts is not None:
        import re
        if (not isinstance(hosts,list) or not 1<=len(hosts)<=50 or any(not isinstance(item,str) or not re.fullmatch(r'[A-Za-z0-9.\[\]:-]{1,253}',item) for item in hosts)):
            raise ValueError('TRUSTED_HOSTS must be a list of explicit hostnames')
    if 'MCP' in data:
        from scriptneko.services.mcp_configuration import validate_mcp
        validate_mcp(data['MCP'])
    if 'MCP_EPOCH' in data:
        import re
        if not isinstance(data['MCP_EPOCH'], str) or not re.fullmatch('[0-9a-f]{64}', data['MCP_EPOCH']):
            raise ValueError('Invalid MCP_EPOCH')
    limits = {'max_parallel': (1, 32), 'BATCH_SIZE': (1, 1000), 'BATCH_DELAY': (0, 3600),
              'MAX_RETRIES': (0, 20), 'TIMEOUT_SECONDS': (1, 3600), 'LOCK_TIMEOUT_SECONDS': (1, 86400)}
    for name, (low, high) in limits.items():
        if name in data:
            value = data[name]
            if type(value) not in (int, float) or not low <= value <= high or (name != 'BATCH_DELAY' and type(value) is not int):
                raise ValueError(f'Invalid {name}')
    for name in ('PLUGINS', 'LOCAL_DEVICE_GENERATIONS'):
        if name in data and not isinstance(data[name], dict):
            raise ValueError(f'{name} must be an object')
    for name in ('SECRET_KEY', 'UI_TEMPLATE', 'DEFAULT_TRANSLATION_PROVIDER', 'technical_prompt', 'default_project_prompt'):
        if name in data and not isinstance(data[name], str):
            raise ValueError(f'{name} must be text')
    presets = data.get('PROMPT_PRESETS', [])
    if not isinstance(presets, list) or len(presets) > 100 or any(
        not isinstance(preset, dict) or not all(isinstance(preset.get(key), str) for key in ('id', 'name', 'prompt'))
        for preset in presets
    ):
        raise ValueError('Invalid PROMPT_PRESETS')
