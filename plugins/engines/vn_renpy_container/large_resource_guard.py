# SPDX-License-Identifier: GPL-3.0-only
"""Research-only per-process hard limit and single-worker guard."""
import os,sys
class GuardError(RuntimeError):pass
_handles=[]
def activate(memory_bytes,cpu_seconds,lock_name):
 if type(memory_bytes) is not int or memory_bytes<64*1024**2 or type(cpu_seconds) is not int or cpu_seconds<1 or not lock_name.isascii() or not lock_name.isalnum():raise GuardError('invalid guard parameters')
 if sys.platform.startswith('linux'):
  import resource,socket
  lock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
  try:lock.bind('\0ScriptNekoRenpyLarge'+lock_name)
  except OSError as e:lock.close();raise GuardError('another large operation is active or lock unavailable') from e
  _handles.append(lock)
  try:
   resource.setrlimit(resource.RLIMIT_AS,(memory_bytes,memory_bytes))
   resource.setrlimit(resource.RLIMIT_CPU,(cpu_seconds,cpu_seconds))
  except (OSError,ValueError) as e:raise GuardError('hard process limits unavailable') from e
 elif os.name=='nt':
  import ctypes
  from ctypes import wintypes as w
  class Basic(ctypes.Structure):
   _fields_=[('PerProcessUserTimeLimit',ctypes.c_longlong),('PerJobUserTimeLimit',ctypes.c_longlong),('LimitFlags',w.DWORD),('MinimumWorkingSetSize',ctypes.c_size_t),('MaximumWorkingSetSize',ctypes.c_size_t),('ActiveProcessLimit',w.DWORD),('Affinity',ctypes.c_size_t),('PriorityClass',w.DWORD),('SchedulingClass',w.DWORD)]
  class IO(ctypes.Structure):
   _fields_=[(name,ctypes.c_ulonglong) for name in ('ReadOperationCount','WriteOperationCount','OtherOperationCount','ReadTransferCount','WriteTransferCount','OtherTransferCount')]
  class Extended(ctypes.Structure):
   _fields_=[('BasicLimitInformation',Basic),('IoInfo',IO),('ProcessMemoryLimit',ctypes.c_size_t),('JobMemoryLimit',ctypes.c_size_t),('PeakProcessMemoryUsed',ctypes.c_size_t),('PeakJobMemoryUsed',ctypes.c_size_t)]
  k=ctypes.WinDLL('kernel32',use_last_error=True)
  k.CreateMutexW.argtypes=(ctypes.c_void_p,w.BOOL,w.LPCWSTR);k.CreateMutexW.restype=w.HANDLE
  k.WaitForSingleObject.argtypes=(w.HANDLE,w.DWORD);k.WaitForSingleObject.restype=w.DWORD
  k.CreateJobObjectW.argtypes=(ctypes.c_void_p,w.LPCWSTR);k.CreateJobObjectW.restype=w.HANDLE
  k.SetInformationJobObject.argtypes=(w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD);k.SetInformationJobObject.restype=w.BOOL
  k.AssignProcessToJobObject.argtypes=(w.HANDLE,w.HANDLE);k.AssignProcessToJobObject.restype=w.BOOL
  k.GetCurrentProcess.restype=w.HANDLE;k.CloseHandle.argtypes=(w.HANDLE,);k.CloseHandle.restype=w.BOOL
  mutex=k.CreateMutexW(None,False,'Global\\ScriptNekoRenpyLarge'+lock_name)
  if not mutex:raise GuardError('named lock unavailable')
  state=k.WaitForSingleObject(mutex,0)
  if state not in (0,0x80):k.CloseHandle(mutex);raise GuardError('another large operation is active or lock unavailable')
  _handles.append(mutex)
  job=k.CreateJobObjectW(None,None)
  if not job:raise GuardError('job object unavailable')
  info=Extended();info.BasicLimitInformation.PerProcessUserTimeLimit=cpu_seconds*10000000;info.BasicLimitInformation.LimitFlags=0x2|0x8|0x100;info.BasicLimitInformation.ActiveProcessLimit=1;info.ProcessMemoryLimit=memory_bytes
  if not k.SetInformationJobObject(job,9,ctypes.byref(info),ctypes.sizeof(info)) or not k.AssignProcessToJobObject(job,k.GetCurrentProcess()):k.CloseHandle(job);raise GuardError('hard process limits unavailable')
  _handles.append(job)
 else:raise GuardError('platform has no qualified hard process limits')
