"""Windows desktop integration. Never infer identity from captions or file names."""

import ctypes as c
import os
from ctypes import wintypes as w
from pathlib import Path

from PySide6.QtCore import QAbstractNativeEventFilter, QTimer
from PySide6.QtWidgets import QApplication

user = c.WinDLL("user32", use_last_error=True)
kernel = c.WinDLL("kernel32", use_last_error=True)
dwm = c.WinDLL("dwmapi")
callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


def bind(fn, result, *args):
    fn.argtypes = args
    fn.restype = result
    return fn


enumerate_windows = bind(user.EnumWindows, w.BOOL, callback, w.LPARAM)
visible = bind(user.IsWindowVisible, w.BOOL, w.HWND)
enabled = bind(user.IsWindowEnabled, w.BOOL, w.HWND)
owner_pid = bind(user.GetWindowThreadProcessId, w.DWORD, w.HWND, c.POINTER(w.DWORD))
attribute = bind(dwm.DwmGetWindowAttribute, w.LONG, w.HWND, w.DWORD, c.c_void_p, w.DWORD)
open_process = bind(kernel.OpenProcess, w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
close = bind(kernel.CloseHandle, w.BOOL, w.HANDLE)
image = bind(kernel.QueryFullProcessImageNameW, w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR, c.POINTER(w.DWORD))
minimized = bind(user.IsIconic, w.BOOL, w.HWND)
restore = bind(user.ShowWindowAsync, w.BOOL, w.HWND, c.c_int)
activate = bind(user.SetForegroundWindow, w.BOOL, w.HWND)
foreground = bind(user.GetForegroundWindow, w.HWND)
find_window = bind(user.FindWindowW, w.HWND, w.LPCWSTR, w.LPCWSTR)


def tray_window():
    # Qt can report tray support on a desktop without a running shell.
    return find_window("Shell_TrayWnd", None)


def identity(handle):
    pid, cloaked = w.DWORD(), w.DWORD()
    if not visible(handle) or not enabled(handle) or not owner_pid(handle, c.byref(pid)):
        return None
    if pid.value == os.getpid() or attribute(handle, 14, c.byref(cloaked), 4) or cloaked.value:
        return None
    process = open_process(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not process:
        return None
    try:
        size = w.DWORD(32768)
        path = c.create_unicode_buffer(size.value)
        if image(process, 0, path, c.byref(size)):
            return Path(path.value), pid.value
    finally:
        close(process)
    return None


def windows(targets):
    found = {}

    @callback
    def visit(handle, _):
        result = identity(handle)
        if result and result[0] in targets:
            path, pid = result
            found.setdefault(path, (handle, pid))
        return True

    enumerate_windows(visit, 0)
    return found


def switch(path, reference):
    handle, pid = reference
    if identity(handle) != (path, pid):
        return False
    if minimized(handle):
        restore(handle, 9)  # SW_RESTORE
    return bool(activate(handle) or foreground() == handle)


class Shortcut(QAbstractNativeEventFilter):
    def __init__(self, key, ctrl, alt, shift, show):
        super().__init__()
        self.show = show
        modifiers = int(alt) | int(ctrl) << 1 | int(shift) << 2 | 0x4000  # MOD_NOREPEAT
        self.ident = 0x4A00 + key + ((modifiers & 7) << 8)
        if not user.RegisterHotKey(None, self.ident, modifiers, key):
            raise OSError("Shortcut unavailable")
        QApplication.instance().installNativeEventFilter(self)

    def nativeEventFilter(self, event_type, message):
        msg = w.MSG.from_address(int(message))
        if msg.message == 0x0312 and msg.wParam == self.ident and not msg.hWnd:
            QTimer.singleShot(0, self.show)
            return True, 0
        return False, 0

    def close(self):
        QApplication.instance().removeNativeEventFilter(self)
        user.UnregisterHotKey(None, self.ident)
