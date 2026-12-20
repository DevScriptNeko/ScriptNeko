"""Versioned CSS token contract for the native Tk/GDI overlay, without Flask.

This is a CSS theme adapter, not a browser layout engine. Only :root custom
properties are accepted; unsupported syntax is reported instead of ignored.
"""
from dataclasses import dataclass
from pathlib import Path
import json
import re
import weakref

import tinycss2
from tinycss2.color3 import parse_color
from scriptneko.resources import application_root


COLORS = ('background', 'settings', 'card', 'text', 'muted', 'source', 'speaker', 'copy-icon', 'copy-background',
          'button', 'button-active', 'border', 'close', 'close-active',
          'confirm-active', 'selection', 'selection-text', 'focus', 'spell-error', 'trough')
SIZES = {'font-size': ('pt', 10, 24), 'header-height': ('px', 32, 64),
         'content-padding': ('px', 0, 32), 'text-padding': ('px', 0, 24)}
FONTS = ('font-family', 'ui-font-family')
TOKENS = set(COLORS) | set(SIZES) | set(FONTS)


class ThemeError(ValueError):
    pass


class ThemeValue(str):
    """A string Tk accepts directly, retaining its semantic theme key."""
    def __new__(cls, key, value):
        result = super().__new__(cls, value)
        result.key = key
        return result


def parse_css(text, defaults=None):
    declarations = {}
    important = set()
    for rule in tinycss2.parse_stylesheet(text, skip_comments=True, skip_whitespace=True):
        if rule.type != 'qualified-rule' or tinycss2.serialize(rule.prelude).strip() != ':root':
            raise ThemeError('Dozwolone są wyłącznie deklaracje :root { --native-…: …; }')
        for item in tinycss2.parse_declaration_list(rule.content, skip_comments=True, skip_whitespace=True):
            if item.type != 'declaration' or not item.name.startswith('--'):
                raise ThemeError(f'Nieprawidłowa deklaracja CSS (wiersz {item.source_line})')
            if item.name.startswith('--native-') and item.name[9:] not in TOKENS:
                raise ThemeError(f'Nieznana właściwość {item.name}')
            if item.name not in important or item.important:
                declarations[item.name] = [v for v in item.value if v.type not in ('whitespace', 'comment')]
                if item.important:
                    important.add(item.name)

    def resolve(name, chain=()):
        if name in chain or len(chain) > 32:
            raise ThemeError(f'Cykliczna zmienna CSS: {name}')
        values = declarations.get(name)
        if values is None:
            raise ThemeError(f'Brak zmiennej CSS: {name}')
        if len(values) == 1 and values[0].type == 'function' and values[0].lower_name == 'var':
            args = [v for v in values[0].arguments if v.type not in ('whitespace', 'comment')]
            if len(args) != 1 or args[0].type != 'ident':
                raise ThemeError('var() wymaga jednej lokalnej zmiennej, bez wartości zapasowej')
            return resolve(args[0].value, chain + (name,))
        return values

    result = dict(defaults or {})
    for name in declarations:
        if not name.startswith('--native-'):
            continue
        key = name[9:]
        values = resolve(name)
        if len(values) != 1:
            raise ThemeError(f'{name}: oczekiwano pojedynczej wartości')
        value = values[0]
        if key in COLORS:
            color = parse_color(value)
            if not color or color == 'currentColor' or color.alpha != 1:
                raise ThemeError(f'{name}: wymagany nieprzezroczysty kolor CSS')
            parsed = '#' + ''.join(f'{round(max(0, min(1, c)) * 255):02x}' for c in color[:3])
            if parsed == '#010001':
                raise ThemeError(f'{name}: kolor #010001 jest zarezerwowany dla przezroczystości Windows')
        elif key in FONTS:
            if value.type != 'string' or not value.value.strip() or len(value.value) > 128:
                raise ThemeError(f'{name}: podaj jedną nazwę fontu w cudzysłowie')
            parsed = value.value
        else:
            unit, low, high = SIZES[key]
            if value.type != 'dimension' or value.lower_unit != unit or not low <= value.value <= high or value.value != int(value.value):
                raise ThemeError(f'{name}: wymagana liczba całkowita {low}–{high}{unit}')
            parsed = int(value.value)
        result[key] = ThemeValue(key, parsed) if isinstance(parsed, str) else parsed
    missing = TOKENS - result.keys()
    if missing:
        raise ThemeError('Brak właściwości: ' + ', '.join(sorted(missing)))
    return result


@dataclass(frozen=True)
class NativeTheme:
    id: str
    name: str
    path: Path
    values: dict


class NativeThemeRegistry:
    def __init__(self, root=None):
        self.root = Path(root or application_root() / 'appearance').resolve()
        self.themes = {}
        self.errors = {}
        bundled = application_root() / 'appearance/neko/native-overlay.json'
        base = self._read(bundled)
        self.themes['neko'] = base
        for manifest in sorted(self.root.glob('*/native-overlay.json')):
            if manifest.resolve() == bundled.resolve():
                continue
            try:
                if not manifest.resolve().is_relative_to(self.root):
                    raise ThemeError('Manifest poza katalogiem appearance')
                theme = self._read(manifest, base.values)
                if theme.id == 'neko':
                    raise ThemeError('Id neko jest zarezerwowane')
                self.themes[theme.id] = theme
            except (OSError, ValueError) as exc:
                self.errors[manifest.parent.name] = str(exc)

    @staticmethod
    def _read(manifest, defaults=None):
        data = json.loads(manifest.read_text(encoding='utf-8-sig'))
        if not isinstance(data, dict) or set(data) != {'id', 'name', 'api_version', 'css'}:
            raise ThemeError('Manifest wymaga id, name, api_version i css')
        if not isinstance(data['id'], str) or not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', data['id']) or data['id'] != manifest.parent.name:
            raise ThemeError('Id musi odpowiadać nazwie katalogu')
        if type(data['api_version']) is not int or data['api_version'] != 1:
            raise ThemeError('Nieobsługiwana wersja API szablonu natywnego')
        if not isinstance(data['name'], str) or not 1 <= len(data['name'].strip()) <= 80:
            raise ThemeError('Nieprawidłowa nazwa szablonu')
        if not isinstance(data['css'], str) or Path(data['css']).is_absolute():
            raise ThemeError('Wymagana względna ścieżka CSS')
        path = (manifest.parent / data['css']).resolve()
        if not path.is_relative_to(manifest.parent.resolve()) or path.suffix != '.css' or path.stat().st_size > 65536:
            raise ThemeError('CSS musi znajdować się w pakiecie i mieć najwyżej 64 KB')
        return NativeTheme(data['id'], data['name'].strip(), path,
                           parse_css(path.read_text(encoding='utf-8-sig'), defaults))


class ThemeBindings:
    """Explicit widget bindings: recolor in place, preserving text/undo/focus."""
    def __init__(self):
        self.bindings = weakref.WeakKeyDictionary()

    def track(self, widget, options):
        bound = self.bindings.setdefault(widget, {})
        for key, value in options.items():
            if isinstance(value, ThemeValue) or isinstance(value, tuple) and any(isinstance(v, ThemeValue) for v in value):
                bound[key] = value

    def widget(self, cls, *args, **kwargs):
        widget = cls(*args, **kwargs)
        self.track(widget, kwargs)
        return widget

    def configure(self, widget, **kwargs):
        self.track(widget, kwargs)
        widget.configure(**kwargs)

    def apply(self, theme):
        def resolve(value):
            if isinstance(value, ThemeValue):
                return theme[value.key]
            if isinstance(value, tuple):
                return tuple(resolve(v) for v in value)
            return value
        for widget, options in list(self.bindings.items()):
            if widget.winfo_exists():
                widget.configure(**{key: resolve(value) for key, value in options.items()})
