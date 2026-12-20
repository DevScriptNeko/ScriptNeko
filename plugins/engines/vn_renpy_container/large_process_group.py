# SPDX-License-Identifier: GPL-3.0-only
"""Research-only bounded process-tree launcher for large untrusted formats."""
import os,signal,subprocess,sys
class ProcessGroupError(RuntimeError):pass
class Group:
 def __init__(self,process,job=None,writer=None):self.process=process;self.job=job;self.writer=writer
 def close(self):
  p=self.process
  if self.writer is not None:
   try:os.close(self.writer)
   except OSError:pass
   self.writer=None
  if self.job is not None:
   import ctypes
   k=ctypes.WinDLL('kernel32',use_last_error=True);k.CloseHandle.argtypes=(ctypes.c_void_p,);k.CloseHandle(self.job);self.job=None
  elif p.poll() is None:
   try:os.killpg(p.pid,signal.SIGKILL)
   except ProcessLookupError:pass
  if p.poll() is None:
   try:p.wait(timeout=10)
   except subprocess.TimeoutExpired:p.kill();p.wait(timeout=10)
  for stream in (p.stdin,p.stdout,p.stderr):
   if stream is not None and not stream.closed:stream.close()
def launch(args,memory_bytes,cpu_seconds):
 if sys.platform.startswith('linux'):
  read_fd,write_fd=os.pipe();os.set_inheritable(read_fd,True)
  try:
   p=subprocess.Popen([*args,str(read_fd)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,pass_fds=(read_fd,),start_new_session=True)
  except Exception:os.close(read_fd);os.close(write_fd);raise
  os.close(read_fd);return Group(p,writer=write_fd)
 if os.name!='nt':raise ProcessGroupError('Unsupported process-tree platform')
 import ctypes
 from ctypes import wintypes as w
 class Basic(ctypes.Structure):
  _fields_=[('PerProcessUserTimeLimit',ctypes.c_longlong),('PerJobUserTimeLimit',ctypes.c_longlong),('LimitFlags',w.DWORD),('MinimumWorkingSetSize',ctypes.c_size_t),('MaximumWorkingSetSize',ctypes.c_size_t),('ActiveProcessLimit',w.DWORD),('Affinity',ctypes.c_size_t),('PriorityClass',w.DWORD),('SchedulingClass',w.DWORD)]
 class IO(ctypes.Structure):
  _fields_=[(name,ctypes.c_ulonglong) for name in ('ReadOperationCount','WriteOperationCount','OtherOperationCount','ReadTransferCount','WriteTransferCount','OtherTransferCount')]
 class Extended(ctypes.Structure):
  _fields_=[('BasicLimitInformation',Basic),('IoInfo',IO),('ProcessMemoryLimit',ctypes.c_size_t),('JobMemoryLimit',ctypes.c_size_t),('PeakProcessMemoryUsed',ctypes.c_size_t),('PeakJobMemoryUsed',ctypes.c_size_t)]
 class ThreadEntry(ctypes.Structure):
  _fields_=[('dwSize',w.DWORD),('cntUsage',w.DWORD),('th32ThreadID',w.DWORD),('th32OwnerProcessID',w.DWORD),('tpBasePri',w.LONG),('tpDeltaPri',w.LONG),('dwFlags',w.DWORD)]
 k=ctypes.WinDLL('kernel32',use_last_error=True);k.CreateJobObjectW.argtypes=(ctypes.c_void_p,w.LPCWSTR);k.CreateJobObjectW.restype=w.HANDLE;k.CloseHandle.argtypes=(w.HANDLE,);k.CloseHandle.restype=w.BOOL
 k.SetInformationJobObject.argtypes=(w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD);k.SetInformationJobObject.restype=w.BOOL;k.AssignProcessToJobObject.argtypes=(w.HANDLE,w.HANDLE);k.AssignProcessToJobObject.restype=w.BOOL
 k.CreateToolhelp32Snapshot.argtypes=(w.DWORD,w.DWORD);k.CreateToolhelp32Snapshot.restype=w.HANDLE;k.Thread32First.argtypes=(w.HANDLE,ctypes.POINTER(ThreadEntry));k.Thread32First.restype=w.BOOL;k.Thread32Next.argtypes=(w.HANDLE,ctypes.POINTER(ThreadEntry));k.Thread32Next.restype=w.BOOL;k.OpenThread.argtypes=(w.DWORD,w.BOOL,w.DWORD);k.OpenThread.restype=w.HANDLE;k.ResumeThread.argtypes=(w.HANDLE,);k.ResumeThread.restype=w.DWORD
 job=k.CreateJobObjectW(None,None)
 if not job:raise ProcessGroupError('Job creation failed')
 info=Extended();info.BasicLimitInformation.LimitFlags=0x4|0x8|0x200|0x2000;info.BasicLimitInformation.PerJobUserTimeLimit=cpu_seconds*10000000;info.BasicLimitInformation.ActiveProcessLimit=3;info.JobMemoryLimit=memory_bytes
 p=None
 try:
  if not k.SetInformationJobObject(job,9,ctypes.byref(info),ctypes.sizeof(info)):raise ProcessGroupError('Job limits unavailable')
  p=subprocess.Popen([*args,'-1'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=0x4|getattr(subprocess,'CREATE_NO_WINDOW',0))
  if not k.AssignProcessToJobObject(job,w.HANDLE(int(p._handle))):raise ProcessGroupError('Job assignment failed')
  snap=k.CreateToolhelp32Snapshot(0x4,0)
  if not snap or snap==ctypes.c_void_p(-1).value:raise ProcessGroupError('Thread snapshot failed')
  try:
   entry=ThreadEntry();entry.dwSize=ctypes.sizeof(entry);threads=[];more=k.Thread32First(snap,ctypes.byref(entry))
   while more:
    if entry.th32OwnerProcessID==p.pid:threads.append(entry.th32ThreadID)
    more=k.Thread32Next(snap,ctypes.byref(entry))
  finally:k.CloseHandle(snap)
  if len(threads)!=1:raise ProcessGroupError('Unexpected suspended process thread count')
  thread=k.OpenThread(0x2,False,threads[0])
  if not thread:raise ProcessGroupError('Suspended thread unavailable')
  try:
   if k.ResumeThread(thread)!=1:raise ProcessGroupError('Suspended thread resume failed')
  finally:k.CloseHandle(thread)
  return Group(p,job=job)
 except Exception:
  if p is not None:
   try:p.kill();p.wait(timeout=10)
   except Exception:pass
  k.CloseHandle(job);raise
