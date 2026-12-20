"""Disposable catalog with 300 inert engine plugins and 600 metadata profiles."""
from contextlib import contextmanager
import json

import edit_preview

_external_plugins = edit_preview.external_plugins


@contextmanager
def external_plugins():
    with _external_plugins() as root:
        for number in range(300):
            identity = f'catalog_engine_{number:03}'
            directory = root / identity
            directory.mkdir()
            profiles = [f'{identity}:edition-{edition}' for edition in range(2)]
            manifest = {
                'id': identity, 'name': f'Catalog engine {number:03}',
                'description': 'Inert synthetic engine for paginated administration tests.',
                'version': '1.0.0', 'api_version': 2, 'min_sdk': '2.19.0',
                'entrypoint': 'plugin.py', 'enabled_by_default': number % 3 != 0,
                'capabilities': ['archive_codecs', 'game_profiles'],
                'archive_codecs': [f'{identity}:archive'], 'game_profiles': profiles,
                'game_profile_catalog': 'profile-catalog.json', 'settings': {},
            }
            descriptor = {'schema_version': 1, 'profiles': [
                {'profile_id': profile_id, 'version': '1.0.0',
                 'name': f'Catalog game {number:03} edition {edition}',
                 'engine': f'Catalog engine {number:03}', 'edition': f'Synthetic edition {edition}'}
                for edition, profile_id in enumerate(profiles)
            ]}
            (directory / 'plugin.json').write_text(json.dumps(manifest), encoding='utf-8')
            (directory / 'profile-catalog.json').write_text(json.dumps(descriptor), encoding='utf-8')
            (directory / 'plugin.py').write_text(
                'def setup(context):\n    raise AssertionError("Catalog listing executed an inert engine")\n', encoding='utf-8')
        yield root


if __name__ == '__main__':
    edit_preview.external_plugins = external_plugins
    edit_preview.main()
