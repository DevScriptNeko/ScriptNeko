# SPDX-License-Identifier: GPL-3.0-only
"""Read bounded ASF picture clocks through the Windows system decoder."""

import ctypes as c
from pathlib import Path
import sys
from uuid import UUID


def decode(path):
    long, dword, pointer = c.c_long, c.c_ulong, c.c_void_p
    version, first_video, all_streams = 0x00020070, 0xFFFFFFFC, 0xFFFFFFFE
    # Load only Windows system components, with no current-directory DLL search.
    ole = c.WinDLL("ole32.dll", winmode=0x800)
    mf = c.WinDLL("mfplat.dll", winmode=0x800)
    readwrite = c.WinDLL("mfreadwrite.dll", winmode=0x800)

    def checked(hr):
        if hr < 0:
            raise RuntimeError(f"Media Foundation returned 0x{hr & 0xFFFFFFFF:08x}")

    def api(dll, name, types, *args):
        call = getattr(dll, name)
        call.argtypes = types
        call.restype = long
        return call(*args)

    def method(instance, position, types, *args, result=long):
        table = c.cast(instance, c.POINTER(c.POINTER(pointer))).contents
        routine = c.WINFUNCTYPE(result, pointer, *types)(table[position])
        return routine(instance, *args)

    def release(instance):
        if instance:
            method(instance, 2, (), result=dword)

    def set_guid(instance, key, value):
        field, entry = [(c.c_ubyte * 16).from_buffer_copy(UUID(text).bytes_le) for text in (key, value)]
        checked(method(instance, 24, (pointer, pointer), field, entry))

    checked(api(ole, "CoInitializeEx", (pointer, dword), None, 0))
    try:
        checked(api(mf, "MFStartup", (dword, dword), version, 0))
        try:
            reader, media = pointer(), pointer()
            try:
                checked(api(readwrite, "MFCreateSourceReaderFromURL",
                            (c.c_wchar_p, pointer, c.POINTER(pointer)), str(path), None, c.byref(reader)))
                checked(method(reader, 4, (dword, c.c_long), all_streams, 0))
                checked(method(reader, 4, (dword, c.c_long), first_video, 1))
                checked(api(mf, "MFCreateMediaType", (c.POINTER(pointer),), c.byref(media)))
                set_guid(media, "48eba18e-f8c9-4687-bf11-0a74c9f96a8f", "73646976-0000-0010-8000-00aa00389b71")
                # Some system WMV8 decoders expose packed YUY2 but no NV12.
                for fourcc in ("3231564e", "32595559"):
                    set_guid(media, "f7e34c9a-42e8-4714-b74b-cb29d72c35e5",
                             fourcc + "-0000-0010-8000-00aa00389b71")
                    status = method(reader, 7, (dword, pointer, pointer), first_video, None, media)
                    if status >= 0:
                        break
                checked(status)
                print(fourcc)
                for _ in range(6000):
                    flags, actual = dword(), dword()
                    clock, sample = c.c_longlong(), pointer()
                    checked(method(reader, 9, (dword, dword, c.POINTER(dword), c.POINTER(dword),
                                               c.POINTER(c.c_longlong), c.POINTER(pointer)), first_video, 0,
                                   c.byref(actual), c.byref(flags), c.byref(clock), c.byref(sample)))
                    try:
                        if flags.value & 0x101:
                            raise RuntimeError("Unexpected video error or clock discontinuity")
                        if sample:
                            length = dword()
                            checked(method(sample, 45, (c.POINTER(dword),), c.byref(length)))
                            if not 0 < length.value <= 1280 * 720 * 4:
                                raise RuntimeError("Unexpected decoded sample dimensions")
                            print(clock.value, length.value)
                    finally:
                        release(sample)
                    if flags.value & 2:
                        return
                raise RuntimeError("Native decoder exceeded its bounded frame count")
            finally:
                release(media)
                release(reader)
        finally:
            api(mf, "MFShutdown", ())
    finally:
        ole.CoUninitialize()


if __name__ == "__main__":
    movie = Path(sys.argv[1])
    if sys.platform != "win32" or not movie.is_absolute() or not movie.is_file() or movie.suffix != ".wmv":
        raise SystemExit(2)
    decode(movie)