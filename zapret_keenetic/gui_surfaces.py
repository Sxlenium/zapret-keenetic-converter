"""Stretchable rounded surfaces for the native ttk controls in the desktop interface."""
from math import hypot
import struct
import zlib
from tkinter import PhotoImage, ttk


def install_entry_icon(root, name, image):
    style = ttk.Style(root)
    layout = style.layout("TEntry")
    element = layout[0][0] + name + ".icon"
    if element in style.element_names():
        return
    slot = PhotoImage(master=root, width=36, height=20)
    # The folder outline sits above centre inside its Material Symbols tile.
    optical_offset = 2 if name == "Folder.TEntry" else 0
    slot.tk.call(slot, "copy", image, "-to", (slot.width()-image.width())//2,
                 (slot.height()-image.height())//2 + optical_offset)
    root._surface_images.append(slot)
    style.element_create(element, "image", slot, sticky="")
    layout[0][1]["children"].insert(0, (element, {"side": "left", "sticky": ""}))
    style.layout(name, layout)


def rounded_image(root, width, height, radius, fill, outline, backdrop=None):
    # Render one small antialiased tile. ttk stretches only its straight edges.
    inner, edge = (bytes.fromhex(color[1:]) for color in (fill, outline))
    background = bytes.fromhex(backdrop[1:]) if backdrop else None
    pixels = bytearray()
    rows = {}
    for y in range(height):
        edge_y = min(y, height-1-y, radius)
        if edge_y in rows:
            pixels.extend(rows[edge_y])
            continue
        row = bytearray(b"\0")
        for x in range(width):
            dx = max(0, radius-x-.5, x+.5-width+radius)
            dy = max(0, radius-y-.5, y+.5-height+radius)
            depth = min(radius-hypot(dx, dy), x+.5, y+.5, width-x-.5, height-y-.5)
            mix = max(0, min(1, depth-.5))
            rgb = [round(a*mix+b*(1-mix)) for a, b in zip(inner, edge)]
            alpha = max(0, min(1, depth+.5))
            if background:
                row.extend(round(f*alpha+b*(1-alpha)) for f, b in zip(rgb, background))
            else:
                row.extend(rgb)
                row.append(round(255*alpha))
        rows[edge_y] = row
        pixels.extend(row)
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind+data))
    header = struct.pack(">IIBBBBB", width, height, 8, 2 if background else 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b"")
    return PhotoImage(master=root, data=png, format="png")


def configure_surfaces(root, style, dark):
    tag = "Night" if dark else "Day"
    surface, canvas, field, border, accent, tint = (
        ("#171A1F", "#0D0E12", "#23262D", "#444A56", "#B6C6ED", "#333B4D") if dark else
        ("#FFFFFF", "#FAF9FE", "#F3F3FA", "#CFD1DC", "#495F8B", "#DBE2F9")
    )
    if not hasattr(root, "_surface_images"):
        root._surface_images = []

    tiles = {}
    def element(name, radius, color, line, states=(), backdrop=surface):
        key = tag + name
        if key not in style.element_names():
            images = []
            for fill, stroke in [(color, line)] + [(c, s) for _, c, s in states]:
                tile_key = radius, fill, stroke, backdrop
                if tile_key not in tiles:
                    tiles[tile_key] = rounded_image(root, 2*radius+64, 2*radius+64, radius, fill, stroke, backdrop)
                images.append(tiles[tile_key])
            root._surface_images.extend(images)
            variants = [(state, img) for (state, _, _), img in zip(states, images[1:])]
            style.element_create(key, "image", images[0], *variants, border=radius, padding=0,
                                 width=2*radius+1, height=2*radius+1, sticky="nswe")
        return key

    style.configure("TFrame", background=surface)
    style.configure("TLabel", background=surface)
    style.configure("Pipeline.TLabel", background=field)
    style.configure("TCheckbutton", background=surface)
    ink = "#E3E5F0" if dark else "#2F323A"
    style.map("TCheckbutton", background=[("active", surface), ("pressed", surface)],
              foreground=[("disabled", "#A8ABB5" if dark else "#626571"), ("!disabled", ink)])
    style.configure("Canvas.TFrame", background=canvas)
    for name in ("Side.TFrame", "Side.TLabel", "SideMuted.TLabel", "Footer.TCheckbutton"):
        style.configure(name, background=surface)
    card = element("Card", 16, surface, border, backdrop=canvas)
    style.configure("Card.TFrame", background=canvas)
    style.layout("Card.TFrame", [(card, {"sticky": "nswe"})])
    nav = element("Segment", 11, field, border)
    style.layout("Segment.TFrame", [(nav, {"sticky": "nswe"})])
    for name, fill, stroke in (("Package", field, border),
                               ("SelectedPackage", "#263348" if dark else "#EBF0FC", accent)):
        skin = element(name, 12, fill, stroke)
        style.layout(name+".TFrame", [(skin, {"sticky":"nswe"})])
        style.configure(name+".TLabel", background=fill)
    for name, background in (("Logo.TLabel", "#B0C7F9" if not dark else tint), ("Version.TLabel", field)):
        skin = element(name.split(".")[0], 8, background, background)
        style.layout(name, [(skin, {"sticky":"nswe", "children":[("Label.padding", {
            "sticky":"nswe", "children":[("Label.label", {"sticky":"nswe"})]})]})])
    buttons = [
        ("TButton", surface, border), ("Primary.TButton", accent, accent),
        ("Secondary.TButton", tint, tint), ("Disclosure.TButton", surface, surface),
        ("Nav.TRadiobutton", field, field),
    ]
    for name, fill, stroke in buttons:
        states = [("focus", fill, accent), ("active", tint, accent)]
        if name == "Nav.TRadiobutton":
            states.insert(0, ("selected", surface, border))
        frame = element(name.split(".")[0]+"Button", 8, fill, stroke, states,
                        backdrop=field if name == "Nav.TRadiobutton" else surface)
        style.layout(name, [(frame, {"sticky":"nswe", "children":[("Button.padding", {
            "sticky":"nswe", "children":[("Button.label", {"sticky":"nswe"})]})]})])
        style.configure(name, background=field if name == "Nav.TRadiobutton" else surface)
        style.map(name, background=[])
    box = element("Input.field", 8, field, border, [("focus", field, accent)])
    arrow = tag + ".downarrow"
    if arrow not in style.element_names():
        glyph = PhotoImage(master=root, width=22, height=12)
        for x, y in ((4, 4), (5, 5), (6, 6), (7, 7), (8, 6), (9, 5), (10, 4)):
            glyph.put("#A8ABB5" if dark else "#5C5F68", to=(x, y, x+2, y+1))
        root._surface_images.append(glyph)
        style.element_create(arrow, "image", glyph, sticky="")
    for widget in ("Entry", "Spinbox", "Combobox"):
        name = "T"+widget
        style.configure(name, fieldbackground=field, background=field, padding=(9, 7))
        children = [(widget+".padding", {"sticky":"nswe", "children":[(widget+".textarea", {"sticky":"nswe"})]})]
        if widget == "Combobox":
            style.map(name, fieldbackground=[("readonly", field)])
            children.insert(0, (arrow, {"side":"right", "sticky":""}))
        if widget == "Spinbox":
            children.insert(0, ("null", {"side":"right", "children":[("Spinbox.uparrow", {"side":"top"}), ("Spinbox.downarrow", {"side":"bottom"})]}))
        style.layout(name, [(box, {"sticky":"nswe", "children":children})])
    switch = tag+"Switch"
    if switch not in style.element_names():
        images = []
        for checked in (False, True):
            color = accent if checked else border
            track = rounded_image(root, 40, 22, 11, color, color)
            knob = rounded_image(root, 16, 16, 8, surface, surface)
            track.tk.call(track, "copy", knob, "-to", 21 if checked else 3, 3)
            images.append(track)
        root._surface_images.extend(images)
        style.element_create(switch, "image", images[0], ("selected", images[1]))
    style.layout("Switch.TCheckbutton", [(switch, {"side":"right"}), ("Checkbutton.focus", {
        "side":"left", "children":[("Checkbutton.label", {"side":"left"})]})])
    style.configure("Switch.TCheckbutton", background=surface, padding=4)
    style.layout("Install.Switch.TCheckbutton", [
        ("Checkbutton.padding", {"side": "left", "sticky": "", "children": [
            ("Checkbutton.focus", {"children": [("Checkbutton.label", {"sticky": ""})]})]}),
        (switch, {"side": "left", "sticky": ""}),
    ])
    # Compensate for the typeface's low ink centre and keep the label-to-track gap explicit.
    style.configure("Install.Switch.TCheckbutton", padding=(0, 0, 8, 7))
    style.configure("Convert.Primary.TButton", anchor="center", padding=(18, 8, 18, 12))
    check = tag+"Check"
    if check not in style.element_names():
        off = rounded_image(root, 16, 16, 4, field, border)
        on = rounded_image(root, 16, 16, 4, accent, accent)
        mark = surface
        for x, y in ((4, 8), (5, 9), (6, 10), (7, 9), (8, 8), (9, 7), (10, 6), (11, 5)):
            on.put(mark, to=(x, y, x+2, y+1))
        indicators = []
        for glyph in (off, on):
            # Commissioner draws its visible letters 3 px below the line-box centre.
            # Reserve asymmetric space so the square aligns with the lettering.
            slot = PhotoImage(master=root, width=24, height=22)
            slot.tk.call(slot, "copy", glyph, "-to", 0, 6)
            indicators.append(slot)
        root._surface_images.extend(indicators)
        style.element_create(check, "image", indicators[0], ("selected", indicators[1]), sticky="")
    style.layout("TCheckbutton", [("Checkbutton.padding", {"children":[
        (check, {"side":"left"}), ("Checkbutton.focus", {"side":"left", "children":[
            ("Checkbutton.label", {"side":"left"})]})]})])
    style.layout("Workspace.TNotebook", [("Notebook.client", {"sticky":"nswe"})])
    style.configure("Workspace.TNotebook", background=canvas, borderwidth=0, tabmargins=0)
