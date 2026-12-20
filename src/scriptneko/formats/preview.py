"""Detached authoring hints from the same parsed units used by the importer."""
from .csv_format import CsvFormat
from .contracts import FormatError
from .json_format import JsonFormat
from .xml_format import XmlFormat


def preview_units(registry, document, config):
    if any(unit.speaker is not None and not isinstance(unit.speaker, str) for unit in document.units[:5]):
        raise FormatError('contract', 'Speaker must be text or null')
    units = [{'key': unit.key, 'source': unit.source, 'speaker': unit.speaker, 'gender': unit.gender}
             for unit in document.units[:5]]
    adapter = registry.get(document.format_id)
    if isinstance(adapter, XmlFormat):
        # Validate every destination, including rows outside the visible preview.
        adapter.validate_write_targets(document, config)
        destination = (config.get('target_path', 'target') if config.get('write_target', False)
                       else config['source_path'])
        for unit, parsed, sample in zip(units, document.units, adapter.preview_rows(document)):
            unit.update(sample_xml=sample, target=parsed.target, target_field=destination)
    if isinstance(adapter, JsonFormat):
        for unit, parsed, sample, destination, record in zip(units, document.units,
                adapter.preview_rows(document, config), adapter.preview_targets(document),
                adapter.preview_records(document)):
            unit.update(sample_json=sample, target=parsed.target, target_field=destination, record_pointer=record)
    if isinstance(adapter, CsvFormat):
        destination = config.get('target_column', config.get('text_column', 0))
        for unit, parsed, sample in zip(units, document.units, adapter.preview_rows(document)):
            unit.update(sample_csv=sample, target=parsed.target, target_field=destination)
    if document.format_id in {'xlsx', 'xls', 'ods'}:
        destination = config.get('target_column', config['text_column'])
        for unit, parsed, sample in zip(units, document.units, adapter.preview_rows(document)):
            unit.update(sample_spreadsheet=sample, target=parsed.target, target_field=destination)
    return units
