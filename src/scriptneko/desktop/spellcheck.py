"""Windows spelling dictionaries and checks, independent of Tk and the server.

Dictionaries are installed and maintained by Windows. Each call owns its COM
apartment and interfaces; pointers never cross worker threads. Text stays local.
"""
from contextlib import contextmanager
import ctypes
from dataclasses import dataclass
import os
import re


class SpellcheckUnavailable(OSError):
    """The local Windows spelling service could not complete the operation."""


@dataclass(frozen=True)
class Dictionary:
    language: str
    name: str


class _Guid(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16),
                ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8)]


def _method(pointer, index, *argtypes):
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(table[index])


def _release(pointer):
    if pointer:
        _method(pointer, 2)(pointer)


def valid_language(value):
    return (isinstance(value, str) and len(value) <= 63
            and bool(re.fullmatch(r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*", value)))


@contextmanager
def _factory():
    if os.name != "nt":
        raise SpellcheckUnavailable("Windows spellchecking requires Windows")
    ole = ctypes.WinDLL("ole32")
    ole.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    ole.CoInitializeEx.restype = ctypes.c_long
    ole.CoUninitialize.argtypes = []
    ole.CoUninitialize.restype = None
    ole.CLSIDFromString.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(_Guid)]
    ole.CLSIDFromString.restype = ctypes.c_long
    ole.CoCreateInstance.argtypes = [ctypes.POINTER(_Guid), ctypes.c_void_p,
                                   ctypes.c_uint32, ctypes.POINTER(_Guid),
                                   ctypes.POINTER(ctypes.c_void_p)]
    ole.CoCreateInstance.restype = ctypes.c_long
    ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ole.CoTaskMemFree.restype = None
    result = ole.CoInitializeEx(None, 2)  # COINIT_APARTMENTTHREADED
    # A caller already in an MTA can use its apartment, but must not uninitialize
    # it. Our workers start their own STA and balance both S_OK and S_FALSE.
    initialized = result >= 0
    if result < 0 and result != -2147417850:  # RPC_E_CHANGED_MODE
        raise SpellcheckUnavailable("Could not initialize Windows spellchecking")
    factory = ctypes.c_void_p()
    try:
        clsid, iid = _Guid(), _Guid()
        if (ole.CLSIDFromString("{7AB36653-1796-484B-BDFA-E74F1DB7C1DC}", ctypes.byref(clsid)) < 0
                or ole.CLSIDFromString("{8E018A9D-2415-4677-BF08-794EA61F94BB}", ctypes.byref(iid)) < 0
                or ole.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid),
                                        ctypes.byref(factory)) < 0 or not factory):
            raise SpellcheckUnavailable("Could not create Windows spellchecking factory")
        yield factory, ole
    finally:
        _release(factory)
        if initialized:
            ole.CoUninitialize()


def _language_name(language):
    kernel = ctypes.WinDLL("kernel32")
    query = kernel.GetLocaleInfoEx
    query.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_int]
    query.restype = ctypes.c_int
    name = ctypes.create_unicode_buffer(256)
    return name.value if query(language, 2, name, len(name)) else language


def installed_dictionaries():
    """Enumerate registered spelling languages, rather than all OS locales."""
    with _factory() as (factory, ole):
        enumeration = ctypes.c_void_p()
        try:
            get_languages = _method(factory, 3, ctypes.POINTER(ctypes.c_void_p))
            if get_languages(factory, ctypes.byref(enumeration)) < 0 or not enumeration:
                raise SpellcheckUnavailable("Could not read Windows spelling languages")
            next_string = _method(enumeration, 3, ctypes.c_uint32,
                                  ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint32))
            languages = {}
            while True:
                value, fetched = ctypes.c_void_p(), ctypes.c_uint32()
                result = next_string(enumeration, 1, ctypes.byref(value), ctypes.byref(fetched))
                try:
                    if result < 0:
                        raise SpellcheckUnavailable("Could not enumerate Windows spelling languages")
                    if fetched.value and value:
                        language = ctypes.wstring_at(value)
                        if valid_language(language):
                            languages.setdefault(language.casefold(), language)
                finally:
                    # IEnumString allocates each string with the COM allocator.
                    if value:
                        ole.CoTaskMemFree(value)
                if result == 1 or not fetched.value:
                    break
            return tuple(Dictionary(value, _language_name(value))
                         for value in sorted(languages.values(), key=str.casefold))
        finally:
            _release(enumeration)


def _specific_locale(language):
    if os.name != "nt":
        return None
    query = ctypes.WinDLL("kernel32").ResolveLocaleName
    query.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_int]
    query.restype = ctypes.c_int
    name = ctypes.create_unicode_buffer(85)
    return name.value if query(language, name, len(name)) else None


def resolve_language(language, installed):
    """Resolve neutral project codes; never substitute a different explicit dialect.

    Windows defines a default specific locale for neutral tags. If it is absent,
    a sole installed variant is safe; ambiguous variants require explicit choice.
    """
    if not valid_language(language):
        return None
    choices = {item.language.casefold(): item.language for item in installed}
    if exact := choices.get(language.casefold()):
        return exact
    if "-" in language:
        return None
    preferred = _specific_locale(language)
    if preferred and (specific := choices.get(preferred.casefold())):
        return specific
    matches = [value for value in choices.values()
               if value.split("-", 1)[0].casefold() == language.casefold()]
    return matches[0] if len(matches) == 1 else None


def check_text(text, language):
    """Return error ranges in Windows UTF-16 units, without changing the text."""
    if not valid_language(language) or not isinstance(text, str):
        raise ValueError("Expected text and an explicit spelling language")
    if not text.strip():
        return ()
    if "\0" in text:
        raise ValueError("Windows spelling text cannot contain NUL")
    with _factory() as (factory, _ole):
        checker, errors = ctypes.c_void_p(), ctypes.c_void_p()
        try:
            create = _method(factory, 5, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_void_p))
            if create(factory, language, ctypes.byref(checker)) < 0 or not checker:
                raise SpellcheckUnavailable("The selected spelling dictionary is unavailable")
            check = _method(checker, 4, ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_void_p))
            if check(checker, text, ctypes.byref(errors)) < 0 or not errors:
                raise SpellcheckUnavailable("Windows could not check spelling")
            next_error = _method(errors, 3, ctypes.POINTER(ctypes.c_void_p))
            ranges = []
            while True:
                error = ctypes.c_void_p()
                result = next_error(errors, ctypes.byref(error))
                try:
                    if result < 0:
                        raise SpellcheckUnavailable("Could not enumerate spelling errors")
                    if result == 1 or not error:
                        break
                    start, length = ctypes.c_uint32(), ctypes.c_uint32()
                    if (_method(error, 3, ctypes.POINTER(ctypes.c_uint32))(error, ctypes.byref(start)) < 0
                            or _method(error, 4, ctypes.POINTER(ctypes.c_uint32))(error, ctypes.byref(length)) < 0):
                        raise SpellcheckUnavailable("Could not read a spelling error")
                    if length.value:
                        ranges.append((int(start.value), int(length.value)))
                finally:
                    _release(error)
            return tuple(ranges)
        finally:
            _release(errors)
            _release(checker)


def open_dictionary_download():
    """Let Windows acquire signed language features through its own settings UI."""
    if os.name != "nt":
        raise SpellcheckUnavailable("Windows language settings require Windows")
    os.startfile("ms-settings:regionlanguage")
