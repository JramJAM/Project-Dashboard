"""Check the packaged license gesture on a separate, never displayed Win32 desktop.

Usage: python scripts/check_windows.py "path/to/JAM Project Dashboard.exe"
"""

import ctypes as c
import os
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import contextmanager
from ctypes import wintypes as w
from pathlib import Path

APP = "JAM Project Dashboard"
if sys.platform != "win32":
    raise SystemExit("This integration check requires Windows.")

user = c.WinDLL("user32", use_last_error=True)
kernel = c.WinDLL("kernel32", use_last_error=True)


class Startup(c.Structure):
    _fields_ = [
        ("cb", w.DWORD),
        ("reserved", w.LPWSTR),
        ("desktop", w.LPWSTR),
        ("title", w.LPWSTR),
        ("position_and_flags", w.DWORD * 8),
        ("show", w.WORD),
        ("reserved_size", w.WORD),
        ("reserved_data", w.LPVOID),
        ("streams", w.HANDLE * 3),
    ]


class Process(c.Structure):
    _fields_ = [("handle", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


def api(fn, result, *arguments):
    fn.restype = result
    fn.argtypes = arguments
    return fn


def require(result):
    if not result:
        raise c.WinError(c.get_last_error())
    return result


def wait_for(get_value, reason, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = get_value()
        if value:
            return value
        time.sleep(0.05)
    raise RuntimeError(reason)


@contextmanager
def desktop():
    create = api(user.CreateDesktopW, w.HDESK, w.LPCWSTR, w.LPCWSTR, w.LPVOID, w.DWORD, w.DWORD, w.LPVOID)
    current = api(user.GetThreadDesktop, w.HDESK, w.DWORD)
    select = api(user.SetThreadDesktop, w.BOOL, w.HDESK)
    close = api(user.CloseDesktop, w.BOOL, w.HDESK)
    original = require(current(kernel.GetCurrentThreadId()))
    name = "DashboardCheck-" + uuid.uuid4().hex
    # Read/write objects, create windows/menus, enumerate. No switch access.
    private = require(create(name, None, None, 0, 0xC7, None))
    try:
        require(select(private))
        try:
            yield name
        finally:
            require(select(original))
    finally:
        require(close(private))


@contextmanager
def launch(exe, name, root, args):
    settings = root / APP / "settings.json"
    settings.parent.mkdir(exist_ok=True)
    if not settings.exists():
        settings.write_text('{"roots":[]}', encoding="ascii")
    env = os.environ.copy()
    for key in ("LOCALAPPDATA", "APPDATA", "HOME", "USERPROFILE", "TEMP", "TMP"):
        env[key] = str(root)
    env["QT_QPA_PLATFORM"] = "windows"
    block = c.create_unicode_buffer("\0".join(f"{k}={env[k]}" for k in sorted(env)) + "\0")
    create = api(
        kernel.CreateProcessW,
        w.BOOL,
        w.LPCWSTR,
        w.LPWSTR,
        w.LPVOID,
        w.LPVOID,
        w.BOOL,
        w.DWORD,
        w.LPVOID,
        w.LPCWSTR,
        c.POINTER(Startup),
        c.POINTER(Process),
    )
    close = api(kernel.CloseHandle, w.BOOL, w.HANDLE)
    wait = api(kernel.WaitForSingleObject, w.DWORD, w.HANDLE, w.DWORD)
    stop = api(kernel.TerminateProcess, w.BOOL, w.HANDLE, w.UINT)
    startup = Startup(cb=c.sizeof(Startup), desktop=name)
    process = Process()
    command = c.create_unicode_buffer(subprocess.list2cmdline([str(exe), *args]))
    # Explicitly set lpDesktop even if the calling thread already uses it.
    require(
        create(
            str(exe),
            command,
            None,
            None,
            False,
            0x08000400,
            block,
            str(root),
            c.byref(startup),
            c.byref(process),
        )
    )
    try:
        yield process.pid
        if wait(process.handle, 5000) != 0:
            raise RuntimeError("Dashboard did not exit after WM_CLOSE.")
    finally:
        if wait(process.handle, 0) == 258:
            require(stop(process.handle, 1))
            wait(process.handle, 5000)
        close(process.thread)
        close(process.handle)


find = api(user.FindWindowW, w.HWND, w.LPCWSTR, w.LPCWSTR)
visible = api(user.IsWindowVisible, w.BOOL, w.HWND)
thread_of = api(user.GetWindowThreadProcessId, w.DWORD, w.HWND, c.POINTER(w.DWORD))
owner_of = api(user.GetWindow, w.HWND, w.HWND, w.UINT)
screen = api(user.ClientToScreen, w.BOOL, w.HWND, c.POINTER(w.POINT))
client = api(user.ScreenToClient, w.BOOL, w.HWND, c.POINTER(w.POINT))
hit = api(user.WindowFromPoint, w.HWND, w.POINT)
ancestor = api(user.GetAncestor, w.HWND, w.HWND, w.UINT)
dpi_for = api(user.GetDpiForWindow, w.UINT, w.HWND)
send = api(
    user.SendMessageTimeoutW,
    w.LPARAM,
    w.HWND,
    w.UINT,
    w.WPARAM,
    w.LPARAM,
    w.UINT,
    w.UINT,
    c.POINTER(c.c_size_t),
)


def window(pid, title):
    hwnd = find(None, title)
    if hwnd and visible(hwnd):
        actual = w.DWORD()
        require(thread_of(hwnd, c.byref(actual)))
        if actual.value != pid:
            raise RuntimeError("Unexpected process on the private desktop.")
        return hwnd
    return None


def message(hwnd, kind, flags=0, position=0):
    result = c.c_size_t()
    require(send(hwnd, kind, flags, position, 2, 2000, c.byref(result)))
    return result.value


@contextmanager
def private_keys(hwnd):
    # Only our own test thread and the new process share this input queue.
    # No global input injection, cursor motion, desktop switching or hooks.
    attach = api(user.AttachThreadInput, w.BOOL, w.DWORD, w.DWORD, w.BOOL)
    own = kernel.GetCurrentThreadId()
    target = require(thread_of(hwnd, None))
    user.PeekMessageW(c.byref(w.MSG()), None, 0, 0, 0)
    require(attach(own, target, True))
    try:
        yield
    finally:
        require(attach(own, target, False))


def packed(p):
    return (p.x & 0xFFFF) | ((p.y & 0xFFFF) << 16)


def click(hwnd, x, y, *, shift=False, control=False):
    dpi = require(dpi_for(hwnd))
    origin = w.POINT()
    require(screen(hwnd, c.byref(origin)))
    point = w.POINT(origin.x + round(x * dpi / 96), origin.y + round(y * dpi / 96))
    recipient = require(hit(point))
    if ancestor(recipient, 2) != hwnd or thread_of(recipient, None) != thread_of(hwnd, None):
        raise RuntimeError("Pointer did not hit the dashboard.")
    if message(recipient, 0x84, 0, packed(point)) != 1:  # WM_NCHITTEST / HTCLIENT
        raise RuntimeError("Expected the client area, not a resize border.")
    require(client(recipient, c.byref(point)))
    keys = (c.c_ubyte * 256)()
    with private_keys(hwnd):
        try:
            if shift:
                keys[0x10] = keys[0xA0] = 0x80  # VK_SHIFT, VK_LSHIFT
            if control:
                keys[0x11] = keys[0xA2] = 0x80  # VK_CONTROL, VK_LCONTROL
            flags = (4 if shift else 0) | (8 if control else 0)
            keys[1] = 0x80
            require(user.SetKeyboardState(keys))
            message(recipient, 0x201, flags | 1, packed(point))  # WM_LBUTTONDOWN
            keys[1] = 0
            require(user.SetKeyboardState(keys))
            message(recipient, 0x202, flags, packed(point))  # WM_LBUTTONUP
        finally:
            require(user.SetKeyboardState((c.c_ubyte * 256)()))


def check(exe, args=(), *, profile=None):
    if not exe.is_file():
        raise FileNotFoundError(exe)
    require(api(user.SetThreadDpiAwarenessContext, w.HANDLE, w.HANDLE)(-4))  # Per-monitor v2
    with (
        tempfile.TemporaryDirectory() as directory,
        desktop() as name,
        launch(exe, name, profile or Path(directory), args) as pid,
    ):
        main = wait_for(lambda: window(pid, APP), "Dashboard did not open.", 30)

        def dialog():
            return window(pid, APP + " license")

        for x, shift, control in ((4, False, False), (12, True, False), (4, True, True)):
            click(main, x, 4, shift=shift, control=control)
            time.sleep(0.25)
            if dialog():
                raise RuntimeError("License opened without the required gesture.")
        click(main, 4, 4, shift=True)
        terms = wait_for(dialog, "Shift-click did not open the license.")
        if owner_of(terms, 4) != main:  # GW_OWNER
            raise RuntimeError("License was not owned by the main window.")
        message(terms, 0x10)  # WM_CLOSE
        wait_for(lambda: not dialog(), "License did not close.")
        message(main, 0x10)
    print("Windows client hit testing, Shift-click, dialog ownership and close passed.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    check(Path(sys.argv[1]).resolve())
