"""Read only selected public installation keys; never account/client secrets."""
import os

from .metadata import MAX_RECORDS, MetadataError


class WindowsRegistry:
    def _open(self, hive, view, key):
        import winreg
        if hive not in {'HKLM', 'HKCU'} or view not in {32, 64}:
            raise MetadataError('invalid_registry_source')
        access = winreg.KEY_READ | (winreg.KEY_WOW64_32KEY if view == 32 else winreg.KEY_WOW64_64KEY)
        return winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE if hive == 'HKLM' else winreg.HKEY_CURRENT_USER,
                              key, 0, access)

    def read(self, hive, view, key, names):
        if os.name != 'nt':
            return {}
        import winreg
        result = {}
        try:
            with self._open(hive, view, key) as handle:
                for name in names:
                    try:
                        value, kind = winreg.QueryValueEx(handle, name)
                    except FileNotFoundError:
                        continue
                    if kind not in {winreg.REG_SZ, winreg.REG_EXPAND_SZ} or not isinstance(value, str) or len(value) > 4096:
                        raise MetadataError('invalid_registry_value')
                    result[name] = value
        except FileNotFoundError:
            return {}
        return result

    def children(self, hive, view, key):
        if os.name != 'nt':
            return ()
        import winreg
        result = []
        try:
            with self._open(hive, view, key) as handle:
                for index in range(MAX_RECORDS + 1):
                    try:
                        name = winreg.EnumKey(handle, index)
                    except OSError as exc:
                        if exc.winerror == 259:
                            return tuple(result)
                        raise
                    if len(result) >= MAX_RECORDS or len(name) > 255:
                        raise MetadataError('registry_count_limit')
                    result.append(name)
        except FileNotFoundError:
            return ()
        return tuple(result)
