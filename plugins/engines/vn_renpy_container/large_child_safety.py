# SPDX-License-Identifier: GPL-3.0-only
"""Research-only Linux parent-death watcher and no-child seccomp filter."""
import os,sys
class ChildSafetyError(RuntimeError):pass
def install(fd):
 if os.name=='nt':
  if fd!=-1:raise ChildSafetyError('Unexpected watcher')
  return
 if not sys.platform.startswith('linux') or fd<0:raise ChildSafetyError('Unsupported watcher platform')
 import threading,signal
 def watch():
  try:
   while os.read(fd,1):pass
  except OSError:pass
  os.killpg(os.getpgrp(),signal.SIGKILL)
 threading.Thread(target=watch,daemon=True).start()
 import ctypes,platform,errno
 arch=platform.machine().lower()
 if arch in ('x86_64','amd64'):audit=0xC000003E;seccomp_nr=317;denied=(56,57,58,59,322,435)
 elif arch in ('aarch64','arm64'):audit=0xC00000B7;seccomp_nr=277;denied=(220,221,281,435)
 else:raise ChildSafetyError('Unsupported Linux architecture')
 class Filter(ctypes.Structure):_fields_=[('code',ctypes.c_ushort),('jt',ctypes.c_ubyte),('jf',ctypes.c_ubyte),('k',ctypes.c_uint32)]
 class Program(ctypes.Structure):_fields_=[('len',ctypes.c_ushort),('filter',ctypes.POINTER(Filter))]
 rows=[(0x20,0,0,4),(0x15,1,0,audit),(0x06,0,0,0x80000000),(0x20,0,0,0)]
 if audit==0xC000003E:rows.extend(((0x45,0,1,0x40000000),(0x06,0,0,0x00050000|errno.EPERM)))
 for nr in denied:rows.extend(((0x15,0,1,nr),(0x06,0,0,0x00050000|errno.EPERM)))
 rows.append((0x06,0,0,0x7FFF0000));array=(Filter*len(rows))(*(Filter(*x) for x in rows));program=Program(len(rows),array)
 libc=ctypes.CDLL(None,use_errno=True);libc.prctl.restype=ctypes.c_int;libc.syscall.restype=ctypes.c_long
 if libc.prctl(38,1,0,0,0)!=0 or libc.syscall(ctypes.c_long(seccomp_nr),ctypes.c_uint(1),ctypes.c_uint(1),ctypes.byref(program))!=0:raise ChildSafetyError('Mandatory no-child seccomp unavailable')
