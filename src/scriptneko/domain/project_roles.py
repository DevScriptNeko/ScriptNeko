"""Canonical project role names; membership alone is read authority."""

TEXT_ROLES = frozenset({'translator', 'editor', 'proofreader'})
GRAPHICS_ROLES = frozenset({'graphics_editor', 'graphics_reviewer', 'graphics_ai'})
PROJECT_ROLES = TEXT_ROLES | GRAPHICS_ROLES
