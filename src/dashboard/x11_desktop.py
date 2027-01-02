"""Native X11 shortcuts and EWMH activation using an independent XCB connection."""

import ctypes as c
import os
import struct
from contextlib import closing
from pathlib import Path

from PySide6.QtCore import QSocketNotifier, QTimer

ptr, uint = c.c_void_p, c.c_uint32


class Screens(c.Structure):
    _fields_ = [("data", c.POINTER(uint)), ("remaining", c.c_int), ("index", c.c_int)]


def bind(fn, result, *args):
    fn.restype = result
    fn.argtypes = args
    return fn


lib = c.CDLL("libxcb.so.1")
free = bind(c.CDLL(None).free, None, ptr)
connect = bind(lib.xcb_connect, ptr, ptr, c.POINTER(c.c_int))
disconnect = bind(lib.xcb_disconnect, None, ptr)
failed = bind(lib.xcb_connection_has_error, c.c_int, ptr)
setup = bind(lib.xcb_get_setup, ptr, ptr)
roots = bind(lib.xcb_setup_roots_iterator, Screens, ptr)
advance = bind(lib.xcb_screen_next, None, c.POINTER(Screens))
intern = bind(lib.xcb_intern_atom, uint, ptr, uint, uint, c.c_char_p)
atom_reply = bind(lib.xcb_intern_atom_reply, ptr, ptr, uint, ptr)
prop = bind(lib.xcb_get_property, uint, ptr, uint, uint, uint, uint, uint, uint)
prop_reply = bind(lib.xcb_get_property_reply, ptr, ptr, uint, ptr)
send = bind(lib.xcb_send_event_checked, uint, ptr, uint, uint, uint, c.c_char_p)
check = bind(lib.xcb_request_check, ptr, ptr, uint)
grab = bind(lib.xcb_grab_key_checked, uint, ptr, uint, uint, uint, uint, uint, uint)
poll = bind(lib.xcb_poll_for_event, ptr, ptr)
fd = bind(lib.xcb_get_file_descriptor, c.c_int, ptr)


try:
    resource = c.CDLL("libxcb-res.so.0")
    query = bind(resource.xcb_res_query_client_ids, uint, ptr, uint, ptr)
    answer = bind(resource.xcb_res_query_client_ids_reply, ptr, ptr, uint, ptr)
except (OSError, AttributeError):
    resource = None


class Connection:
    def __init__(self):
        screen = c.c_int()
        self.conn = connect(None, c.byref(screen))
        if not self.conn or failed(self.conn):
            self.close()
            raise OSError("X11 unavailable")
        it = roots(setup(self.conn))
        for _ in range(screen.value):
            advance(c.byref(it))
        if not it.remaining:
            self.close()
            raise OSError("X11 screen unavailable")
        self.root = it.data[0]

    def close(self):
        if self.conn:
            disconnect(self.conn)
            self.conn = None

    def checked(self, cookie):
        error = check(self.conn, cookie)
        if error:
            free(error)
            raise OSError("X11 request refused")
        if failed(self.conn):
            raise OSError("X11 disconnected")

    def atom(self, name):
        reply = atom_reply(self.conn, intern(self.conn, 1, len(name), name), None)
        if not reply:
            return 0
        try:
            return uint.from_address(reply + 8).value
        finally:
            free(reply)

    def clients(self):
        name = self.atom(b"_NET_CLIENT_LIST_STACKING") or self.atom(b"_NET_CLIENT_LIST")
        if not name:
            return []
        # WINDOW properties contain 32-bit XIDs. Bound the reply before copying.
        result = prop_reply(self.conn, prop(self.conn, 0, self.root, name, 33, 0, 4096), None)
        if not result:
            return []
        try:
            length, kind, _, count = struct.unpack("=4I", c.string_at(result + 4, 16))
            if kind != 33 or count > min(length, 4096):
                return []
            return list((uint * count).from_address(result + 32))
        finally:
            free(result)

    def matches(self, targets):
        # XRes reports the local connection's PID. A client-provided title or
        # _NET_WM_PID alone cannot prove ownership, especially over forwarded X.
        if resource is None:
            return {}
        pending = []
        for xid in reversed(self.clients()):
            spec = (uint * 2)(xid, 2)  # LOCAL_CLIENT_PID
            pending.append((xid, query(self.conn, 1, spec)))
        found = {}
        for xid, cookie in pending:
            reply = answer(self.conn, cookie, None)
            if not reply:
                continue
            try:
                length, count = struct.unpack("=II", c.string_at(reply + 4, 8))
                if count != 1 or length < 4:
                    continue
                _, mask, size, pid = struct.unpack("=4I", c.string_at(reply + 32, 16))
                if mask != 2 or size != 4 or not pid or pid == os.getpid():
                    continue
                target = Path(os.readlink(f"/proc/{pid}/exe"))
                if target in targets:
                    found.setdefault(target, (xid, pid))
            except OSError:
                continue
            finally:
                free(reply)
        return found


def windows(targets):
    if resource is None:
        return {}
    with closing(Connection()) as server:
        return server.matches(targets)


def switch(path, reference):
    with closing(Connection()) as server:
        atom = server.atom(b"_NET_ACTIVE_WINDOW")
        if not atom or server.matches({path}).get(path) != reference:
            return False
        event = struct.pack("=BBH7I", 33, 32, 0, reference[0], atom, 2, 0, 0, 0, 0)
        server.checked(send(server.conn, 0, server.root, (1 << 19) | (1 << 20), event))
        return True


class Shortcut(Connection):
    def __init__(self, key, ctrl, alt, shift, show):
        super().__init__()
        try:
            symbols = c.CDLL("libxcb-keysyms.so.1")
            allocate = bind(symbols.xcb_key_symbols_alloc, ptr, ptr)
            codes = bind(symbols.xcb_key_symbols_get_keycode, c.POINTER(c.c_uint8), ptr, uint)
            release = bind(symbols.xcb_key_symbols_free, None, ptr)
            table = allocate(self.conn)
            if not table:
                raise OSError("No X11 key map")
            try:
                keys = codes(table, ord(chr(key).lower()))
                code = keys[0] if keys else 0
                free(keys)
            finally:
                release(table)
            if not code:
                raise OSError("Unknown key")
            modifiers = int(shift) | int(ctrl) << 2 | int(alt) << 3
            for locks in (0, 2, 16, 18):  # Caps Lock and standard Num Lock
                self.checked(grab(self.conn, 0, self.root, modifiers | locks, code, 1, 1))
            self.show = show
            self.notifier = QSocketNotifier(fd(self.conn), QSocketNotifier.Type.Read)
            self.notifier.activated.connect(self.dispatch)
        except Exception:
            self.close()
            raise

    def dispatch(self):
        while self.conn and (event := poll(self.conn)):
            kind = c.c_uint8.from_address(event).value
            free(event)
            if kind == 2:  # KeyPress
                QTimer.singleShot(0, self.show)

    def close(self):
        if hasattr(self, "notifier"):
            self.notifier.setEnabled(False)
            self.notifier.deleteLater()
        super().close()
