"""Author-facing manifest types. JSON Schema remains the runtime validator."""
from typing import Literal, NotRequired, TypedDict

Capability = Literal['translation', 'vision', 'image_edit', 'hooks', 'actions', 'ui', 'auth_challenge', 'formats',
                     'archive_codecs', 'package_codecs', 'image_codecs', 'game_profiles']
Service = Literal['documents.read', 'documents.write', 'jobs.read', 'jobs.control', 'storage', 'formats',
                  'project.read', 'enrichment.prepare', 'enrichment.apply']


class UIAssets(TypedDict, total=False):
    js: list[str]
    css: list[str]
    slots: list[Literal['characters.import', 'wizard.context', 'wizard.start', 'wizard.enrichment']]
    access: Literal['admin', 'project']


class Manifest(TypedDict):
    id: str
    name: str
    version: str
    api_version: Literal[2]
    capabilities: list[Capability]
    min_sdk: NotRequired[str]
    entrypoint: NotRequired[str]
    description: NotRequired[str]
    enabled_by_default: NotRequired[bool]
    priority: NotRequired[int]
    services: NotRequired[list[Service]]
    formats: NotRequired[list[str]]
    archive_codecs: NotRequired[list[str]]
    package_codecs: NotRequired[list[str]]
    image_codecs: NotRequired[list[str]]
    game_profiles: NotRequired[list[str]]
    game_profiles_file: NotRequired[str]
    game_profile_catalog: NotRequired[str]
    settings_version: NotRequired[int]
    data_version: NotRequired[int]
    settings: NotRequired[dict[str, dict]]
    actions: NotRequired[list[dict]]
    status_action: NotRequired[str]
    dependencies: NotRequired[dict[str, str]]
    ui: NotRequired[dict[Literal['dashboard', 'translator', 'editor'], UIAssets]]
