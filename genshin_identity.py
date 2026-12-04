"""Application display identity for this fork; no game interaction."""

import ctypes
from ctypes import wintypes
import sys
import threading


APP_NAME = 'Genshin'
_installed = False
_original_start = threading.Thread.start


if sys.platform == 'win32':
    _kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    _kernel.GetCurrentThread.restype = wintypes.HANDLE
    _kernel.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel.OpenThread.restype = wintypes.HANDLE
    _kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel.SetThreadDescription.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR]
    _kernel.SetThreadDescription.restype = ctypes.c_long
    _kernel.GetThreadDescription.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.LPWSTR)]
    _kernel.GetThreadDescription.restype = ctypes.c_long
    _kernel.LocalFree.argtypes = [wintypes.HLOCAL]
    _kernel.LocalFree.restype = wintypes.HLOCAL


def _check_hresult(result):
    if result < 0:
        raise OSError(result, 'Windows could not apply or read the Genshin thread identity')


def _read_description(handle):
    value = wintypes.LPWSTR()
    _check_hresult(_kernel.GetThreadDescription(handle, ctypes.byref(value)))
    try:
        return value.value or ''
    finally:
        if value:
            _kernel.LocalFree(ctypes.cast(value, wintypes.HLOCAL))


def current_thread_description():
    if sys.platform != 'win32':
        return threading.current_thread().name
    return _read_description(_kernel.GetCurrentThread())


def thread_description(native_id):
    if sys.platform != 'win32':
        return None
    handle = _kernel.OpenThread(0x0800, False, native_id)  # THREAD_QUERY_LIMITED_INFORMATION
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return _read_description(handle)
    finally:
        _kernel.CloseHandle(handle)


def _start_thread(thread, *args, **kwargs):
    thread.name = APP_NAME
    previous_run = thread.run
    had_instance_run = 'run' in thread.__dict__

    def restore_run():
        if had_instance_run:
            thread.run = previous_run
        else:
            del thread.run

    def named_run():
        try:
            # Run in the worker itself, before its original target/subclass run.
            # Naming from the parent after start() races with short-lived work.
            if sys.platform == 'win32':
                _check_hresult(_kernel.SetThreadDescription(_kernel.GetCurrentThread(), APP_NAME))
            return previous_run()
        finally:
            restore_run()

    thread.run = named_run
    try:
        return _original_start(thread, *args, **kwargs)
    except BaseException:
        if thread.__dict__.get('run') is named_run:
            restore_run()
        raise


def install_identity():
    """Name the application main thread and subsequently started Python threads."""
    global _installed
    if _installed:
        return
    if sys.platform == 'win32':
        _check_hresult(_kernel.SetThreadDescription(_kernel.GetCurrentThread(), APP_NAME))
        shell = ctypes.WinDLL('shell32', use_last_error=True)
        shell.SetCurrentProcessExplicitAppUserModelID.argtypes = [wintypes.LPCWSTR]
        shell.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
        _check_hresult(shell.SetCurrentProcessExplicitAppUserModelID(APP_NAME))
    threading.current_thread().name = APP_NAME
    threading.Thread.start = _start_thread
    _installed = True
