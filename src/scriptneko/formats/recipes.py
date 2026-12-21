"""Current recipe contract shared by all entry points; no historical coercion."""

from copy import deepcopy
from .contracts import FormatError

RECIPE_VERSION = 2


def validate_xml_config(config):
    for name in ('id_attribute', 'source_tag_path'):
        if name in config:
            raise FormatError('recipe', 'Retired XML option', 'config.' + name)
    for name in ('base_unit_xpath', 'id_source', 'source_path'):
        if not isinstance(config.get(name), str) or not config[name]:
            raise FormatError('recipe', 'Required XML selector', 'config.' + name)


def validate_csv_config(config):
    if 'gender_column' not in config:
        raise FormatError('recipe', 'Specify a column index or null', 'config.gender_column')
    validate_columns(config)
    if 'target_column' in config:
        protected = {'speaker_column': config.get('speaker_column'),
                     'gender_column': config['gender_column']}
        if config.get('id_mode') != 'row':
            protected['id_column'] = config.get('id_column', 0)
        for name, column in protected.items():
            if column == config['target_column']:
                raise FormatError('recipe', f'CSV target overlaps {name}', 'config.target_column')


def validate_columns(config):
    """Column indices are positional; only speaker/gender support explicit absence."""
    for name in (
        "id_column",
        "text_column",
        "gender_column",
        "speaker_column",
        "target_column",
    ):
        if name not in config:
            continue
        value = config[name]
        if value is None and name in ("gender_column", "speaker_column"):
            continue
        if type(value) is not int or not 0 <= value <= 16383:
            raise FormatError(
                "recipe", "Column must be an integer between 0 and 16383", "config." + name
            )


def validate_recipe(value):
    if not isinstance(value, dict):
        raise FormatError("recipe", "Recipe must be an object")
    recipe = deepcopy(value)
    version = recipe.get("schema_version")
    if type(version) is not int or version != RECIPE_VERSION:
        raise FormatError("version", "Unsupported recipe schema_version")
    for name in ("name", "file_extension", "template_type"):
        if not isinstance(recipe.get(name), str) or not recipe[name]:
            raise FormatError("recipe", "Required nonempty text field", name)
    if not recipe["file_extension"].startswith(".") or any(
        c in recipe["file_extension"] for c in "/\\"
    ):
        raise FormatError(
            "recipe", "file_extension must be a suffix starting with a dot"
        )
    recipe.setdefault("description", "")
    if not isinstance(recipe["description"], str):
        raise FormatError("recipe", "description must be text")
    config = recipe.get("config")
    if not isinstance(config, dict):
        raise FormatError("recipe", "config must be an object")
    # Adapter-owned options are intentionally extensible; known options are typed.
    for name in (
        "encoding",
        "source_path",
        "id_source",
        "base_unit_xpath",
        "target_path",
        "gender_path",
        "speaker_path",
        "default_namespace_prefix",
    ):
        if name in config and not isinstance(config[name], str):
            raise FormatError("recipe", "Option must be text", "config." + name)
    for name in (
        "gender_xpath_queries",
    ):
        if name in config and (
            not isinstance(config[name], list)
            or any(not isinstance(v, str) for v in config[name])
        ):
            raise FormatError(
                "recipe", "Option must be an array of text", "config." + name
            )
    validate_columns(config)
    if recipe['template_type'] == 'json':
        from .json_mapping import validate_json_config
        recipe['config'] = config = validate_json_config(config)
    elif recipe['template_type'] == 'xml':
        validate_xml_config(config)
    elif recipe['template_type'] == 'csv':
        validate_csv_config(config)
    elif recipe['template_type'] in ('xlsx', 'xls', 'ods'):
        from .spreadsheet import validate_spreadsheet_config
        validate_spreadsheet_config(config, format_id=recipe['template_type'])
    for name in ("write_target", "has_header", "skip_existing_targets"):
        if name in config and type(config[name]) is not bool:
            raise FormatError("recipe", "Option must be boolean", "config." + name)
    for name in ("gender_map", "namespace_map"):
        if name in config and (
            not isinstance(config[name], dict)
            or any(
                not isinstance(k, str) or not isinstance(v, str)
                for k, v in config[name].items()
            )
        ):
            raise FormatError(
                "recipe", "Option must map text keys to text values", "config." + name
            )
    if "delimiter" in config and (
        not isinstance(config["delimiter"], str)
        or len(config["delimiter"]) != 1
        or config["delimiter"] in "\r\n"
    ):
        raise FormatError(
            "recipe", "Delimiter must be one non-newline character", "config.delimiter"
        )
    if config.get("id_mode", "column") not in ("column", "row"):
        raise FormatError("recipe", "id_mode must be column or row", "config.id_mode")
    return recipe
