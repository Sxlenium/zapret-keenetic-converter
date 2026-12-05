"""Local Google Fonts and Material Symbols used by the desktop interface."""
import sys
from pathlib import Path
from tkinter import PhotoImage

ASSETS = Path(__file__).with_name("assets")
BODY = ("Commissioner", -14)
SMALL = ("Commissioner", -12)
LABEL = ("Commissioner Medium", -13)
TITLE = ("Commissioner SemiBold", -15)
HEADLINE = ("Red Hat Display SemiBold", -18)
MONO = ("Spline Sans Mono", -12)
MONO_MEDIUM = ("Spline Sans Mono Medium", -12)
SYMBOLS = ("swap_horiz dark_mode light_mode folder folder_open refresh description list_alt "
           "fact_check tune arrow_forward search history folder_zip archive compare_arrows "
           "check_circle expand_more").split()


def load_fonts():
    if sys.platform == "win32" and not getattr(load_fonts, "loaded", False):
        from ctypes import windll
        for path in ASSETS.glob("*.ttf"):
            windll.gdi32.AddFontResourceExW(str(path), 0x10, 0)
        load_fonts.loaded = True


class Symbols:
    def __init__(self, root):
        self.root = root
        self.atlases = [PhotoImage(master=root, file=str(ASSETS / f"symbols-{theme}.png"))
                        for theme in ("light", "dark")]
        self.images = {}
        self.dark = False

    def __call__(self, name, size=16, with_text=False):
        key = (name, size, with_text)
        if key not in self.images:
            # Align the artwork with visible lettering inside ttk's compound label.
            inset = (8 if name == "folder_open" else 4) if with_text else 0
            self.images[key] = PhotoImage(master=self.root, width=size, height=size + inset)
            self._paint(*key)
        return self.images[key]

    def _paint(self, name, size, with_text):
        glyph = ("light_mode" if self.dark else "dark_mode") if name == "theme" else name
        if name == "expand_less":
            glyph = "expand_more"
        x, y = SYMBOLS.index(glyph)*24, {16: 0, 20: 16, 24: 36}[size]
        image = self.images[name, size, with_text]
        step = -1 if name == "expand_less" else 1
        image.tk.call(image, "copy", self.atlases[self.dark], "-from", x, y, x+size, y+size, "-subsample", 1, step,
                      "-to", 0, image.height() - size, "-compositingrule", "set")

    def set_dark(self, dark):
        self.dark = dark
        for key in self.images:
            self._paint(*key)
