"""Validate language packs and conservatively check active runtime usage."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src'), str(ROOT / 'tools')]


def check():
    from plugin_manager import PluginManager
    from scriptneko.localization import Localizations, CatalogError, read_catalog
    from scriptneko.plugin_layout import category_directories
    from locale_usage import analyse
    snapshot = Localizations(plugins=PluginManager()).snapshot()
    english = dict(snapshot['catalogs']['en'])
    host = read_catalog(ROOT / 'locales/en.json', ROOT / 'locales')['messages']
    diagnostics = list(snapshot['diagnostics'])
    # SDK examples remain outside the installed registry. Check their own
    # English namespaces without executing plugin Python or pruning plugin keys.
    bundled = ROOT / 'plugins'
    for directory in (bundled, *category_directories(bundled), ROOT / 'examples/plugins'):
        for file in sorted(directory.glob('*/locales/en.json')):
            try:
                messages = read_catalog(file, file.parent)['messages']
                english.update({'plugins.' + file.parent.parent.name + '.' + key: value for key, value in messages.items()})
            except CatalogError as error:
                diagnostics.append({'file': file.relative_to(ROOT).as_posix(), 'error': str(error)})
    report = analyse(ROOT, english, host_keys=set(host))
    report['diagnostics'] = diagnostics
    report['messages'] = len(snapshot['catalogs']['en'])
    report['languages'] = []
    for metadata in snapshot['languages']:
        path = ROOT / 'locales' / (metadata['language'] + '.json')
        catalog = read_catalog(path, path.parent)['messages']
        translated = sum(bool(value) for value in catalog.values())
        report['languages'].append(dict(metadata, translated=translated, fallback=len(host) - translated,
                                        coverage=round(translated / len(host) * 100, 2),
                                        assembled_translated=len(snapshot['catalogs'][metadata['language']]),
                                        assembled_fallback=len(snapshot['catalogs']['en'].keys() - snapshot['catalogs'][metadata['language']].keys())))
    report['references'] = sum(len(items) for items in report['retained_direct'].values())
    return report


def has_errors(report, allow_unused=False):
    return bool(report['diagnostics'] or report['missing_references'] or report['parse_errors']
                or (report['confirmed_unused'] and not allow_unused))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--allow-unused', action='store_true', help='Review removal candidates; validation errors still fail.')
    args = parser.parse_args()
    report = check()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    summary = {key: report[key] for key in ('schema_version', 'sources', 'host_messages', 'messages', 'languages', 'references',
                                          'diagnostics', 'missing_references', 'parse_errors', 'confirmed_unused')}
    summary['retained_direct'] = len(report['retained_direct'])
    summary['retained_dynamic'] = len(report['retained_dynamic'])
    print(json.dumps(summary, ensure_ascii=True, indent=2))
    if has_errors(report, args.allow_unused):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
