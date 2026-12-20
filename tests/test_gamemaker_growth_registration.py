"""Native atlas growth must resolve through actual isolated plugin discovery."""
from pathlib import Path
import json
import shutil

from plugin_manager import PluginManager


def test_isolated_gamemaker_provider_resolves_old_and_new_variants(tmp_path):
    root = Path(__file__).resolve().parents[1]
    folder = tmp_path / 'plugins'
    target = folder / 'vn_gamemaker_txtr'
    shutil.copytree(root / 'plugins/engines/vn_gamemaker_txtr', target,
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    manager = PluginManager(folder, data_root=tmp_path / 'data', config_getter=lambda: {})
    try:
        assert not manager.discovery_errors
        context = manager.load('vn_gamemaker_txtr')
        manifest = json.loads((target / 'plugin.json').read_text(encoding='utf8'))
        assert not manifest['enabled_by_default']
        assert set(context.archive_codecs) == set(manifest['archive_codecs'])
        assert set(context.image_codecs) == set(manifest['image_codecs'])
        assert set(context.formats) == set(manifest['formats'])
        growing = context.archive_codecs['vn_gamemaker_txtr:form-txtr8-native-growth']
        fixed = context.archive_codecs['vn_gamemaker_txtr:form-txtr8']
        assert growing is not fixed
        growing.validate_config({'variant': 'red-strings-gm15-txtr8-append-final-audo-relocate-v1'})
        context.image_codecs['vn_gamemaker_txtr:growing-rgba-png'].validate_config(
            {'variant': 'gamemaker-native-rgba8-png-growth-v1'})
        context.archive_codecs['vn_gamemaker_txtr:loose'].validate_config({'member_name': 'splash.png'})
    finally:
        manager.shutdown()
