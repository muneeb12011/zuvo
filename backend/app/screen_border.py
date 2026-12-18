"""
The "Zuvo is using your screen" signal, outside the HUD: a thin accent border around every monitor and a small pill
at the top ("Zuvo is using your mouse and keyboard · Esc to stop") for as long as anything holds the screen lease
(screen_lease.py: the main agent, a background job, a team helper or a compiled skill).

Why here and not in Electron: this is a backend module, so it ships in a hot patch, and it follows the lease, the one
place every screen-driving path goes through.

Design rules:
- Never in Zuvo's way. The windows are click-through (WS_EX_TRANSPARENT), never take focus (WS_EX_NOACTIVATE), stay
  out of the taskbar and Alt+Tab (WS_EX_TOOLWINDOW), and are excluded from screen capture
  (SetWindowDisplayAffinity WDA_EXCLUDEFROMCAPTURE, Windows 10 2004+), so the screenshots Zuvo reads never show them.
- Esc really stops. While the border is up, a low-level keyboard hook watches for a physical Esc. Keys Zuvo itself
  sends are flagged LLKHF_INJECTED by Windows and ignored, so pressing Esc inside a task never stops it by accident.
  The key still reaches the app underneath (the hook never swallows it).
- No flicker. Short gaps between steps (the lease is released and taken again) keep the border up: it hides only
  after HIDE_AFTER seconds with the screen free.
- Fails closed to "no border": any Win32 error is logged and the feature turns itself off; the agent never waits on it.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from collections.abc import Callable

logger = logging.getLogger(__name__)

ACCENT = (212, 255, 63)  # the HUD's accent, #D4FF3F
THICK = 4
HIDE_AFTER = 0.8
PILL_W, PILL_H = 430, 34
TEXT = "Zuvo is using your mouse and keyboard  ·  Esc to stop"

_WM_APP_SHOW = 0x8001
_WM_APP_HIDE = 0x8002
_WM_APP_QUIT = 0x8003


class Border:
    """One UI thread owning the windows and the keyboard hook. show()/hide() are safe from any thread."""

    def __init__(self, on_escape: Callable[[], None]) -> None:
        self.on_escape = on_escape
        self.shown = False
        self.ok = sys.platform == "win32"
        self._tid = 0
        self._ready = threading.Event()
        self._hide_timer: threading.Timer | None = None
        self._lock = threading.Lock()
        self._last_escape = 0.0
        if self.ok:
            threading.Thread(target=self._run, name="screen-border", daemon=True).start()
            self._ready.wait(3)

    # ------------------------------------------------------------------ from any thread

    def show(self) -> None:
        with self._lock:
            if self._hide_timer:
                self._hide_timer.cancel()
                self._hide_timer = None
        self._post(_WM_APP_SHOW)

    def hide(self, now: bool = False) -> None:
        with self._lock:
            if self._hide_timer:
                self._hide_timer.cancel()
            if now:
                self._hide_timer = None
                self._post(_WM_APP_HIDE)
                return
            self._hide_timer = threading.Timer(HIDE_AFTER, lambda: self._post(_WM_APP_HIDE))
            self._hide_timer.daemon = True
            self._hide_timer.start()

    def close(self) -> None:
        self.hide(now=True)
        self._post(_WM_APP_QUIT)

    def _post(self, msg: int) -> None:
        if not (self.ok and self._tid):
            return
        import ctypes

        ctypes.windll.user32.PostThreadMessageW(self._tid, msg, 0, 0)

    def _escape(self) -> None:
        now = time.monotonic()
        if now - self._last_escape < 1.0:  # one stop per press, however long it's held
            return
        self._last_escape = now
        try:
            self.on_escape()
        except Exception:
            logger.debug("Esc stop failed", exc_info=True)

    # ------------------------------------------------------------------ the UI thread

    def _run(self) -> None:  # pragma: no cover - Win32 only; exercised on the PC
        try:
            self._loop()
        except Exception:
            logger.warning("screen border is off: %s", sys.exc_info()[1])
            self.ok = False
            self._ready.set()

    def _loop(self) -> None:  # pragma: no cover - Win32 only
        import ctypes
        from ctypes import wintypes as wt

        u32, g32, k32 = ctypes.windll.user32, ctypes.windll.gdi32, ctypes.windll.kernel32
        self._tid = k32.GetCurrentThreadId()
        LRESULT = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
        HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wt.WPARAM, wt.LPARAM)
        u32.DefWindowProcW.restype = LRESULT
        u32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
        u32.CallNextHookEx.restype = LRESULT
        u32.CallNextHookEx.argtypes = [wt.HHOOK, ctypes.c_int, wt.WPARAM, wt.LPARAM]
        u32.CreateWindowExW.restype = wt.HWND
        u32.SetWindowsHookExW.restype = wt.HHOOK
        u32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wt.HINSTANCE, wt.DWORD]
        # 64-bit handles: declare every call that takes or returns one, so nothing is cut to 32 bits.
        k32.GetModuleHandleW.restype = wt.HMODULE
        u32.LoadCursorW.restype = wt.HANDLE
        u32.LoadCursorW.argtypes = [wt.HINSTANCE, wt.LPVOID]
        u32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                        ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
        u32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
        u32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
        u32.SetLayeredWindowAttributes.argtypes = [wt.HWND, wt.DWORD, wt.BYTE, wt.DWORD]
        u32.SetWindowDisplayAffinity.argtypes = [wt.HWND, wt.DWORD]
        u32.SetWindowRgn.argtypes = [wt.HWND, wt.HRGN, wt.BOOL]
        u32.UnhookWindowsHookEx.argtypes = [wt.HHOOK]
        u32.DestroyWindow.argtypes = [wt.HWND]
        u32.BeginPaint.restype = wt.HDC
        u32.BeginPaint.argtypes = [wt.HWND, ctypes.c_void_p]
        u32.EndPaint.argtypes = [wt.HWND, ctypes.c_void_p]
        u32.GetClientRect.argtypes = [wt.HWND, ctypes.c_void_p]
        u32.FillRect.argtypes = [wt.HDC, ctypes.c_void_p, wt.HBRUSH]
        u32.DrawTextW.argtypes = [wt.HDC, wt.LPCWSTR, ctypes.c_int, ctypes.c_void_p, wt.UINT]
        g32.CreateSolidBrush.restype = wt.HBRUSH
        g32.CreateRoundRectRgn.restype = wt.HRGN
        g32.CreateFontW.restype = wt.HFONT
        g32.SelectObject.restype = wt.HGDIOBJ
        g32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
        g32.DeleteObject.argtypes = [wt.HGDIOBJ]
        g32.SetBkMode.argtypes = [wt.HDC, ctypes.c_int]
        g32.SetTextColor.argtypes = [wt.HDC, wt.DWORD]

        class WNDCLASSW(ctypes.Structure):
            _fields_ = [("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                        ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                        ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                        ("lpszClassName", wt.LPCWSTR)]

        class PAINTSTRUCT(ctypes.Structure):
            _fields_ = [("hdc", wt.HDC), ("fErase", wt.BOOL), ("rcPaint", wt.RECT), ("fRestore", wt.BOOL),
                        ("fIncUpdate", wt.BOOL), ("rgbReserved", ctypes.c_byte * 32)]

        class KBDLLHOOKSTRUCT(ctypes.Structure):
            _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD),
                        ("dwExtraInfo", ctypes.c_size_t)]

        def rgb(r: int, g: int, b: int) -> int:
            return r | (g << 8) | (b << 16)

        accent = g32.CreateSolidBrush(rgb(*ACCENT))
        dark = g32.CreateSolidBrush(rgb(14, 16, 12))
        hinst = k32.GetModuleHandleW(None)
        pill_hwnd: list[int] = [0]

        def wndproc(hwnd, msg, wp, lp):
            if msg == 0x000F and hwnd == pill_hwnd[0]:  # WM_PAINT: the pill's text
                ps = PAINTSTRUCT()
                hdc = u32.BeginPaint(hwnd, ctypes.byref(ps))
                rc = wt.RECT()
                u32.GetClientRect(hwnd, ctypes.byref(rc))
                u32.FillRect(hdc, ctypes.byref(rc), dark)
                edge = wt.RECT(0, 0, 4, rc.bottom)
                u32.FillRect(hdc, ctypes.byref(edge), accent)
                font = g32.CreateFontW(-15, 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI")
                old = g32.SelectObject(hdc, font)
                g32.SetBkMode(hdc, 1)
                g32.SetTextColor(hdc, rgb(236, 240, 228))
                u32.DrawTextW(hdc, TEXT, -1, ctypes.byref(rc), 0x1 | 0x4 | 0x20)  # centre, vcentre, single line
                g32.SelectObject(hdc, old)
                g32.DeleteObject(font)
                u32.EndPaint(hwnd, ctypes.byref(ps))
                return 0
            return u32.DefWindowProcW(hwnd, msg, wp, lp)

        proc = WNDPROC(wndproc)
        wc = WNDCLASSW(lpfnWndProc=proc, hInstance=hinst, hbrBackground=accent, lpszClassName="ZuvoScreenBorder",
                       hCursor=u32.LoadCursorW(None, 32512))
        if not u32.RegisterClassW(ctypes.byref(wc)):
            raise OSError("RegisterClassW failed")

        ex = 0x00000008 | 0x00000080 | 0x08000000 | 0x00000020 | 0x00080000  # TOPMOST TOOLWINDOW NOACTIVATE TRANSPARENT LAYERED
        x, y = u32.GetSystemMetrics(76), u32.GetSystemMetrics(77)  # the whole virtual desktop
        w, h = u32.GetSystemMetrics(78), u32.GetSystemMetrics(79)
        px = u32.GetSystemMetrics(0) // 2 - PILL_W // 2  # top centre of the primary monitor
        rects = [(x, y, w, THICK), (x, y + h - THICK, w, THICK), (x, y, THICK, h), (x + w - THICK, y, THICK, h),
                 (px, 14, PILL_W, PILL_H)]
        hwnds = []
        for i, (rx, ry, rw, rh) in enumerate(rects):
            hwnd = u32.CreateWindowExW(ex, "ZuvoScreenBorder", "Zuvo", 0x80000000, rx, ry, rw, rh, None, None, hinst, None)
            if not hwnd:
                raise OSError("CreateWindowExW failed")
            u32.SetLayeredWindowAttributes(hwnd, 0, 235 if i == 4 else 200, 0x2)
            u32.SetWindowDisplayAffinity(hwnd, 0x11)  # WDA_EXCLUDEFROMCAPTURE: never in Zuvo's own screenshots
            hwnds.append(hwnd)
        pill_hwnd[0] = hwnds[4]
        rgn = g32.CreateRoundRectRgn(0, 0, PILL_W + 1, PILL_H + 1, PILL_H, PILL_H)
        u32.SetWindowRgn(hwnds[4], rgn, True)

        hook: list[int] = [0]

        def on_key(code, wp, lp):
            if code == 0 and wp in (0x0100, 0x0104):  # WM_KEYDOWN, WM_SYSKEYDOWN
                k = ctypes.cast(lp, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if k.vkCode == 0x1B and not (k.flags & 0x10):  # Esc, typed by a person (not LLKHF_INJECTED)
                    threading.Thread(target=self._escape, daemon=True).start()
            return u32.CallNextHookEx(hook[0], code, wp, lp)

        key_proc = HOOKPROC(on_key)
        self._ready.set()
        msg = wt.MSG()
        while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == _WM_APP_SHOW and not self.shown:
                for hwnd in hwnds:
                    u32.ShowWindow(hwnd, 4)  # SW_SHOWNOACTIVATE
                    u32.SetWindowPos(hwnd, wt.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)  # TOPMOST, no move/size/activate
                hook[0] = u32.SetWindowsHookExW(13, key_proc, hinst, 0) or 0  # WH_KEYBOARD_LL
                self.shown = True
            elif msg.message == _WM_APP_HIDE and self.shown:
                for hwnd in hwnds:
                    u32.ShowWindow(hwnd, 0)
                if hook[0]:
                    u32.UnhookWindowsHookEx(hook[0])
                    hook[0] = 0
                self.shown = False
            elif msg.message == _WM_APP_QUIT:
                break
            else:
                u32.TranslateMessage(ctypes.byref(msg))
                u32.DispatchMessageW(ctypes.byref(msg))
        if hook[0]:
            u32.UnhookWindowsHookEx(hook[0])
        for hwnd in hwnds:
            u32.DestroyWindow(hwnd)


BORDER: Border | None = None


def follow(lease, on_escape: Callable[[], None], factory: Callable[..., Border] = Border) -> Border | None:
    """Show the border whenever `lease` (screen_lease.LEASE) has a holder. Returns the Border, or None off Windows."""
    global BORDER
    if sys.platform != "win32" and factory is Border:
        return None
    BORDER = factory(on_escape)

    def changed(now: dict) -> None:
        if BORDER is None:
            return
        if now.get("holder"):
            BORDER.show()
        else:
            BORDER.hide()

    lease.watch(changed)
    return BORDER


def close() -> None:
    global BORDER
    if BORDER is not None:
        BORDER.close()
        BORDER = None
