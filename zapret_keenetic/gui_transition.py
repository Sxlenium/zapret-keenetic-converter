"""Short, non-interactive crossfade over a native Windows client area."""
import sys
from time import perf_counter


class ViewTransition:
    def __init__(self, root):
        self.root = root
        self.layer = None
        self.timer = None
        root.bind("<Destroy>", lambda e: self.stop() if e.widget == root else None, add="+")
        root.bind("<Configure>", lambda e: self.stop() if e.widget == root else None, add="+")

    def stop(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None
        if self.layer:
            self.layer.close()
            self.layer = None

    def run(self, change):
        self.stop()
        if sys.platform == "win32" and self.root.winfo_viewable():
            self.layer = _capture(self.root)
        try:
            change()
        except Exception:
            self.stop()
            raise
        if self.layer:
            self.timer = self.root.after_idle(self._begin)

    def _begin(self):
        start = perf_counter()
        def frame():
            self.timer = None
            elapsed = (perf_counter() - start) / 0.14
            if elapsed >= 1 or not self.layer:
                self.stop()
                return
            self.layer.opacity(round(255 * (1-elapsed)**2))
            self.timer = self.root.after(16, frame)
        frame()


def _capture(root):
    import ctypes as c
    from ctypes import wintypes as w

    user, gdi = c.WinDLL("user32"), c.WinDLL("gdi32")
    # Handles are pointer-sized on 64-bit Windows.
    for api in (user.GetParent, user.GetForegroundWindow, user.GetDC, user.CreateWindowExW,
                gdi.CreateCompatibleDC, gdi.CreateCompatibleBitmap, gdi.SelectObject):
        api.restype = w.HANDLE
    hwnd = w.HWND(user.GetParent(w.HWND(root.winfo_id())))
    motion = w.BOOL()
    if user.GetForegroundWindow() != hwnd.value or not user.SystemParametersInfoW(
            0x1042, 0, c.byref(motion), 0) or not motion.value:
        return None
    rect, position = w.RECT(), w.POINT()
    user.GetClientRect(hwnd, c.byref(rect))
    user.ClientToScreen(hwnd, c.byref(position))
    width, height = rect.right, rect.bottom
    if min(width, height) <= 0 or width * height > 8_000_000:
        return None

    dc = w.HDC(user.GetDC(hwnd))
    memory = w.HDC(gdi.CreateCompatibleDC(dc))
    bitmap = w.HBITMAP(gdi.CreateCompatibleBitmap(dc, width, height))
    previous = w.HANDLE(gdi.SelectObject(memory, bitmap))
    user.ReleaseDC(hwnd, dc)
    window = w.HWND()
    class Layer:
        def close(self):
            if window:
                user.DestroyWindow(window)
            gdi.SelectObject(memory, previous)
            gdi.DeleteObject(bitmap)
            gdi.DeleteDC(memory)

        def opacity(self, alpha):
            # ULW_ALPHA with constant opacity; no per-pixel alpha in a client capture.
            blend = (c.c_ubyte * 4)(0, 0, alpha, 0)
            return user.UpdateLayeredWindow(window, None, c.byref(position), c.byref(size),
                                           memory, c.byref(origin), 0, c.byref(blend), 2)

    layer = Layer()
    if memory and bitmap and user.PrintWindow(hwnd, memory, 3):
        # WS_EX_LAYERED | TRANSPARENT | TOOLWINDOW | NOACTIVATE. Never takes focus or clicks.
        window = w.HWND(user.CreateWindowExW(0x080800A0, "STATIC", "", 0x80000000,
                                             position.x, position.y, width, height, hwnd, None, None, None))
        origin, size = w.POINT(), w.SIZE(width, height)
        if window and layer.opacity(255):
            user.ShowWindow(window, 4)
            return layer
    layer.close()
    return None
