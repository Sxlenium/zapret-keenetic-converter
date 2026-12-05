"""Desktop layout for the approved utility design."""
from tkinter import BooleanVar, Canvas, StringVar, Text, Toplevel, font, ttk
from .gui_assets import BODY, HEADLINE, LABEL, MONO, MONO_MEDIUM, SMALL, TITLE, Symbols, load_fonts
from .gui_surfaces import configure_surfaces, install_entry_icon
from .gui_transition import ViewTransition

LIGHT = ("#FAF9FE", "#EDEDF6", "#2F323A", "#5C5F68", "#AFB1BC", "#495F8B")
DARK = ("#171A1F", "#23262D", "#E3E5F0", "#A8ABB5", "#72757E", "#B6C6ED")
BG, QUIET, INK, MUTED, LINE, BLUE = LIGHT

FAQ = (
    ("Совместимость", "Работа конвертера 0.5.1 проверена только с версией 2.0.0 проекта Flowseal zapret-discord-youtube. Совместимость с более ранними версиями не гарантируется."),
    ("Списки IPSET", "«Загруженный список» использует резервную копию .backup, если основной список пуст или отключён. «Текущий ipset-all.txt» сохраняет текущий список без замены."),
    ("Источник списков", "Списки Flowseal — точный перенос файлов и ограничений из BAT. Списки роутера — общая TCP/QUIC-стратегия Flowseal работает с вашими user.list, auto.list, exclude.list и IP-списками. Содержимое списков не заменяется. Для ручного переноса сохраните nfqws2.conf с роутера и выберите его в программе; автоустановка прочитает его сама. Если отдельного Google-списка на роутере нет, Google использует общую стратегию. Подробности отражаются в REPORT.md."),
    ("Обрабатывать IPv6", "Включает обработку IPv6-трафика в создаваемом конфиге. Оставьте включённым, если ваша сеть использует IPv6. Снятие флажка не отключает IPv6 на роутере: такие соединения останутся без этой обработки."),
    ("Исключать устройства политики", "Выключено — обрабатывать устройства выбранной политики Keenetic. Включено — обрабатывать остальные устройства, исключив участников политики. Имя задаётся в поле «Политика Keenetic». Нужна существующая политика; для OpenWrt настройка не применяется."),
    ("Строгий режим", "Останавливает конвертацию при любом предупреждении, например при неточном переносе параметра. Полезен для проверки совместимости. Не усиливает обход блокировок. При выключенном режиме предупреждения остаются в отчёте."),
    ("Создать ZIP", "Дополнительно упаковывает готовый комплект в ZIP рядом с папкой результата. Удобно для переноса и хранения; на работу стратегии не влияет и само по себе ничего не устанавливает на роутер."),
    ("Эксперимент: TLS fake из живого ClientHello", "Заменяет TLS fake-шаблоны копией начального сообщения текущего TLS-соединения с изменёнными данными. Если копию создать не удалось, fake пропускается. Меняет исходную стратегию и требует ресурсов процессора; ускорение не гарантировано. Другие шаблоны сохраняются. Для первого сравнения оставьте выключенным."),
    ("Лимит fake-повторов", "Стратегия отправляет поддельные пакеты для обхода блокировок. Эта настройка ограничивает, сколько раз они повторяются.\n\nОставьте 0 — программа сохранит настройки выбранной стратегии. Например, значение 3 разрешает не больше трёх повторов. Меньше повторов может снизить нагрузку на роутер, но некоторые сайты могут перестать открываться."),
)


def configure_style(root, dark=False):
    load_fonts()
    BG, QUIET, INK, MUTED, LINE, BLUE = DARK if dark else LIGHT
    on_primary = "#182841" if dark else "#FFFFFF"
    root.configure(background=BG)
    style = ttk.Style(root)
    root.option_add("*TCombobox*Listbox.background", BG)
    root.option_add("*TCombobox*Listbox.font", BODY)
    root.option_add("*TCombobox*Listbox.foreground", INK)
    root.option_add("*TCombobox*Listbox.selectBackground", BLUE)
    root.option_add("*TCombobox*Listbox.selectForeground", on_primary)
    theme = "converter-dark" if dark else "converter-light"
    if theme in style.theme_names():
        style.theme_use(theme)
        return
    style.theme_create(theme, parent="clam")
    style.theme_use(theme)
    style.configure(".", background=BG, foreground=INK, font=BODY,
                    lightcolor=BG, darkcolor=BG, bordercolor=LINE, arrowcolor=INK, focuscolor=BLUE)
    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG)
    style.configure("Title.TLabel", font=HEADLINE)
    style.configure("Heading.TLabel", font=TITLE)
    style.configure("Muted.TLabel", foreground=MUTED, font=SMALL)
    style.configure("Version.TLabel", font=MONO)
    style.configure("Nav.TRadiobutton", font=LABEL)
    style.configure("SideMuted.TLabel", font=SMALL)
    style.configure("Side.TFrame", background=QUIET)
    style.configure("Side.TLabel", background=QUIET)
    style.configure("SideMuted.TLabel", background=QUIET, foreground=MUTED)
    style.configure("TButton", font=LABEL, padding=(12, 8), borderwidth=1, bordercolor=LINE, background=BG)
    style.map("TButton", background=[("active", QUIET)])
    style.configure("Primary.TButton", background=BLUE, foreground=on_primary, font=LABEL, padding=(18, 10))
    style.map("Primary.TButton", background=[("disabled", LINE), ("active", "#C9D8FA" if dark else "#394E78")], foreground=[("disabled", MUTED), ("!disabled", on_primary)])
    style.configure("Footer.TCheckbutton", background=QUIET)
    style.map("Footer.TCheckbutton", background=[("active", QUIET)])
    style.configure("Disclosure.TButton", anchor="w", borderwidth=0, padding=(0, 10))
    style.configure("TEntry", fieldbackground=BG, bordercolor=LINE, padding=7)
    style.configure("TCombobox", fieldbackground=BG, bordercolor=LINE, padding=6, arrowsize=14)
    style.map("TCombobox", fieldbackground=[("readonly", BG)], foreground=[("readonly", INK)])
    style.configure("TSpinbox", fieldbackground=BG, bordercolor=LINE, padding=6)
    style.configure("TCheckbutton", background=BG, padding=(0, 4))
    style.map("TCheckbutton", indicatorbackground=[("selected", BLUE), ("!selected", BG)])
    style.configure("TNotebook", borderwidth=0, tabmargins=(0, 8, 0, 0))
    style.configure("TNotebook.Tab", padding=(18, 10), background=BG)
    style.map("TNotebook.Tab", foreground=[("selected", BLUE)], background=[("selected", QUIET)])
    style.configure("Horizontal.TProgressbar", thickness=3, background=BLUE, troughcolor=QUIET, borderwidth=0)
    style.configure("Vertical.TScrollbar", troughcolor=BG, background=QUIET, arrowsize=11,
                    bordercolor=BG, lightcolor=QUIET, darkcolor=QUIET)
    style.map("Vertical.TScrollbar", background=[("active", LINE)])
    style.configure("Treeview", background=BG, fieldbackground=BG, foreground=INK, rowheight=32)
    style.configure("Packages.Treeview", rowheight=54, borderwidth=0, font=MONO_MEDIUM)
    style.configure("Treeview.Heading", background=QUIET, foreground=INK)
    style.layout("Workspace.TNotebook.Tab", [])
    style.configure("Nav.TRadiobutton", padding=(9, 7), background=BG)
    style.layout("Nav.TRadiobutton", style.layout("TButton"))
    style.map("Nav.TRadiobutton", background=[("selected", QUIET), ("active", QUIET)],
              foreground=[("selected", BLUE)])
    style.map("Treeview", background=[("selected", "#334466" if dark else "#DFE7F7")], foreground=[("selected", INK)])
    configure_surfaces(root, style, dark)
    popup = style.layout("TCombobox")
    popup[0][1]["children"][-1][1]["children"] = [("Button.label", {"sticky": "nswe"})]
    style.layout("Profile.TButton", popup)
    style.configure("Profile.TButton", anchor="w", padding=(9, 7), font=BODY)
    style.configure("ProfileOption.TButton", anchor="w", font=BODY)


class ScrollPanel(ttk.Frame):
    def __init__(self, parent):
        super().__init__(parent)
        self.canvas = Canvas(self, background=BG, highlightthickness=0, borderwidth=0)
        scroll = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = ttk.Frame(self.canvas, padding=(24, 22))
        self.window = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.body.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", self._resize)

    def _resize(self, event):
        self.canvas.itemconfigure(self.window, width=event.width)

    def enable_wheel(self, subtree=None):
        def scroll(event):
            if self.body.winfo_reqheight() > self.canvas.winfo_height():
                self.canvas.yview_scroll(int(-event.delta / 120), "units")
                return "break"
        def bind_tree(widget):
            widget.bind("<MouseWheel>", scroll)
            for child in widget.winfo_children():
                bind_tree(child)
        bind_tree(subtree or self)


class ActivityBar(ttk.Progressbar):
    def __init__(self, parent, footer):
        super().__init__(parent, mode="indeterminate", maximum=100)
        self.footer = footer

    def start(self, interval=None):
        self.pack(side="bottom", fill="x", after=self.footer)
        super().start(interval)

    def stop(self):
        super().stop()
        self.pack_forget()


def disclosure(parent, title, icon):
    box = ttk.Frame(parent)
    box.pack(fill="x")
    content = ttk.Frame(box, padding=(0, 10, 0, 8))
    def toggle():
        if content.winfo_manager():
            content.pack_forget()
            chevron.configure(image=icon("expand_more"))
        else:
            content.pack(fill="x")
            chevron.configure(image=icon("expand_less"))
    row = ttk.Frame(box)
    row.pack(fill="x")
    chevron = ttk.Label(row, image=icon("expand_more"), cursor="hand2")
    chevron.pack(side="right")
    chevron.bind("<Button-1>", lambda _: toggle())
    button = ttk.Button(row, text=title, style="Disclosure.TButton", command=toggle)
    button.pack(fill="x", expand=True)
    return content, button


def field(parent, label, variable, values=None, readonly=True, show=None):
    box = ttk.Frame(parent)
    box.pack(fill="x", pady=(0, 16))
    ttk.Label(box, text=label).pack(anchor="w", pady=(0, 6))
    if values is not None:
        widget = ttk.Combobox(box, textvariable=variable, values=values,
                              state="readonly" if readonly else "normal", width=12, font=BODY)
    else:
        widget = ttk.Entry(box, textvariable=variable, show=show or "", width=12, font=BODY)
    widget.pack(fill="x", expand=True)
    return widget


class ProfilePicker(ttk.Button):
    """Keep arbitrary file names readable while preserving their exact values."""

    def __init__(self, parent, variable, command):
        super().__init__(parent, style="Profile.TButton", width=1, command=self._open)
        self.variable = variable
        self.command = command
        self.face = font.Font(root=self, font=BODY)
        self.combo = ttk.Combobox(parent, textvariable=variable, state="readonly", width=12, font=BODY)
        self.combo.bind("<<ComboboxSelected>>", lambda _: command())
        self.longest = 0
        parent.bind("<Configure>", self._display, add="+")
        self.variable.trace_add("write", self._display)
        self.bind("<Down>", lambda _: self._open())

    def _wrap(self, value, width):
        lines = []
        while value and self.face.measure(value) > width:
            low, high = 1, len(value)
            while low < high:
                mid = (low + high + 1) // 2
                if self.face.measure(value[:mid]) <= width:
                    low = mid
                else:
                    high = mid - 1
            lines.append(value[:low])
            value = value[low:]
        return "\n".join([*lines, value])

    def _display(self, *_):
        width = self.master.winfo_width() - 40
        if width <= 0:
            return
        if self.longest > width:
            self.combo.pack_forget()
            self.configure(text=self._wrap(self.variable.get(), width))
            self.pack(fill="x")
        else:
            self.pack_forget()
            self.combo.pack(fill="x")

    def set_profiles(self, profiles):
        self.combo.configure(values=profiles)
        self.longest = max(map(self.face.measure, profiles), default=0)
        self._display()

    def _open(self):
        dialog = Toplevel(self)
        dialog.title("Выбор стратегии")
        dialog.transient(self.winfo_toplevel())
        width = min(600, self.winfo_toplevel().winfo_width())
        dialog.geometry(f"{width}x360")
        panel = ScrollPanel(dialog)
        panel.canvas.configure(background=ttk.Style(self).lookup("TFrame", "background"))
        panel.pack(fill="both", expand=True)
        def select(value):
            dialog.destroy()
            self.variable.set(value)
            self.command()
            self.focus_set()
        for value in self.combo["values"]:
            button = ttk.Button(panel.body, style="ProfileOption.TButton", command=lambda v=value: select(v))
            button.pack(fill="x", pady=2)
            button.bind("<Configure>", lambda e, v=value: e.widget.configure(
                text=self._wrap(v, max(1, e.width - 36))))
            button.bind("<FocusIn>", lambda e: panel.canvas.yview_moveto(
                e.widget.winfo_y() / max(1, panel.body.winfo_height())))
        panel.enable_wheel()
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        dialog.grab_set()
        dialog.focus_set()


def pair(parent):
    row = ttk.Frame(parent)
    row.pack(fill="x")
    row.columnconfigure((0, 1), weight=1, uniform="fields")
    left, right = ttk.Frame(row), ttk.Frame(row)
    left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
    right.grid(row=0, column=1, sticky="nsew", padx=(10, 0))
    return left, right


def card(parent, padding=24):
    box = ttk.Frame(parent, style="Card.TFrame", padding=padding)
    box.pack(fill="x", pady=(0, 16))
    return box


class PackageList(ScrollPanel):
    """Keyboard-selectable package cards, with a bounded scrolling viewport."""
    def __init__(self, parent, app):
        super().__init__(parent)
        self.app = app
        self.rows = {}
        self.values = {}
        self.selected = None
        self.body.configure(padding=0)
        self.canvas.configure(background="#FFFFFF")
        self.body.bind("<Configure>", self._fit_rows, add="+")
        self.enable_wheel()

    def _fit_rows(self, event):
        height = max(1, min(event.height, 390))
        if int(self.canvas.cget("height")) != height:
            self.canvas.configure(height=height)
        if event.height <= height:
            self.canvas.yview_moveto(0)

    def selection(self):
        return (self.selected,) if self.selected else ()

    def select(self, path):
        for key in (self.selected, path):
            if key not in self.rows:
                continue
            row, labels = self.rows[key]
            prefix = "SelectedPackage" if key == path else "Package"
            row.configure(style=prefix+".TFrame")
            for label in labels:
                label.configure(style=prefix+".TLabel")
        self.selected = path
        self.app._history_selected()

    def populate(self, values):
        if self.rows and list(values.items()) == list(self.values.items()):
            self.app._history_selected()
            return
        for path in self.rows.keys() - values.keys():
            row, _ = self.rows.pop(path)
            row.destroy()
        old_values = self.values
        self.values = values
        retained = [path for path in old_values if path in values]
        reordered = retained != [path for path in values if path in old_values]
        previous_row = None
        for path, (name, date) in values.items():
            if path in self.rows:
                row, labels = self.rows[path]
                if old_values[path] != (name, date):
                    labels[0].configure(text=date)
                    labels[1].configure(text=name)
                if reordered and previous_row is not None:
                    row.pack_configure(after=previous_row)
                previous_row = row
                continue
            row = ttk.Frame(self.body, padding=(12, 14), style="Package.TFrame", takefocus=True)
            row.pack(fill="x", pady=(0, 8))
            if previous_row is not None:
                row.pack_configure(after=previous_row)
            elif retained:
                row.pack_configure(before=self.rows[retained[0]][0])
            previous_row = row
            def open_folder(p=path):
                self.select(p)
                self.app._open_history(False)
            ttk.Button(row, image=self.app.symbols("folder_open"), command=open_folder).pack(side="right")
            labels = []
            for text, face, side, image in ((date, MONO, "right", ""), (name, ("Spline Sans Mono Medium", -15),
                                             "left", self.app.symbols("folder_zip", 20))):
                label = ttk.Label(row, text=text, font=face, image=image, compound="left", style="Package.TLabel")
                label.pack(side=side, padx=6)
                label.bind("<Button-1>", lambda _, p=path: self.select(p))
                labels.append(label)
            self.rows[path] = row, labels
            for event in ("<Button-1>", "<space>", "<Return>", "<FocusIn>"):
                row.bind(event, lambda _, p=path: self.select(p))
            self.enable_wheel(row)
        self.select(self.selected if self.selected in values else next(iter(values), None))


def build(app, version, targets, games, ipsets, modes, list_modes):
    root = app.root
    transition = ViewTransition(root)
    icon = app.symbols = Symbols(root)
    header = ttk.Frame(root, padding=(24, 10))
    header.pack(fill="x")
    ttk.Label(header, image=icon("swap_horiz", 24), style="Logo.TLabel", anchor="center", padding=8).pack(side="left", padx=(0, 10))
    brand = ttk.Frame(header)
    brand.pack(side="left")
    brand_line = ttk.Frame(brand)
    brand_line.pack(anchor="w")
    # Red Hat Display contains no Cyrillic. Chrome uses its Windows sans-serif fallback.
    ttk.Label(brand_line, text="Конвертер стратегий", font=("Arial", -18, "bold")).pack(side="left")
    ttk.Label(brand_line, text=version, style="Version.TLabel", padding=(6, 2)).pack(side="left", padx=6)
    ttk.Label(brand, text="Flowseal → nfqws2", style="Muted.TLabel").pack(anchor="w")
    dark_mode = BooleanVar(root)
    def apply_theme():
        dark = dark_mode.get()
        configure_style(root, dark)
        surface, secondary, ink, *_ = DARK if dark else LIGHT
        main.canvas.configure(background="#0D0E12" if dark else BG)
        installation.canvas.configure(background=surface)
        app.history_list.canvas.configure(background="#171A1F" if dark else "#FFFFFF")
        app.log.configure(background=surface, foreground=ink, insertbackground=ink)
        icon.set_dark(dark)
        for field_style, symbol in (("Folder.TEntry", "folder"), ("Search.TEntry", "search")):
            install_entry_icon(root, field_style, icon(symbol))
    def switch_theme():
        transition.run(apply_theme)
    def flip_theme():
        dark_mode.set(not dark_mode.get())
        switch_theme()
    theme_button = app.theme_button = ttk.Button(header, image=icon("theme", 20), padding=9, command=flip_theme)
    theme_button.pack(side="right")
    for field_style, symbol in (("Folder.TEntry", "folder"), ("Search.TEntry", "search")):
        install_entry_icon(root, field_style, icon(symbol))
    footer = ttk.Frame(root, style="Side.TFrame", padding=(24, 14))
    footer.pack(side="bottom", fill="x")
    app.convert_button = ttk.Button(footer, width=0, style="Convert.Primary.TButton", command=app._start_conversion)
    app.convert_button.pack(side="right", padx=(15, 0))
    app.footer_target = ttk.Label(footer, textvariable=app.router_url, style="SideMuted.TLabel", font=MONO)
    app.install_check = ttk.Checkbutton(footer, text="Автоустановка", style="Install.Switch.TCheckbutton",
                                        variable=app.install_after_convert, command=app._on_install_changed)
    app.install_check.pack(side="right", padx=8)
    app.footer_status = ttk.Label(footer, textvariable=app.status, style="SideMuted.TLabel", wraplength=420)
    app.footer_status.pack(side="left", fill="x", expand=True)
    app.history_compare = ttk.Button(footer, text=" Сравнить с активным", image=icon("compare_arrows"), compound="left", width=21,
                                     style="Primary.TButton", command=app._compare_history)
    app.progress = ActivityBar(root, footer)
    app.tabs = ttk.Notebook(root, style="Workspace.TNotebook")
    app.tabs.pack(fill="both", expand=True)
    conversion = ttk.Frame(app.tabs, style="Canvas.TFrame")
    installation = ScrollPanel(app.tabs)
    journal = ttk.Frame(app.tabs, padding=24)
    for tab, title in ((conversion, "Конвертация"), (installation, "Установка"), (journal, "Журнал")):
        app.tabs.add(tab, text=title)
    app.journal_tab = journal
    app.history_tab = ttk.Frame(app.tabs, padding=24, style="Canvas.TFrame")
    app.tabs.add(app.history_tab, text="Файлы и история")
    app.navigation = StringVar(root, str(conversion))
    nav = ttk.Frame(header, style="Segment.TFrame", padding=4)
    nav.place(relx=0.5, rely=0.5, anchor="center")
    def select_tab(tab):
        if app.tabs.select() != tab:
            transition.run(lambda: app.tabs.select(tab))
    for tab in app.tabs.tabs():
        ttk.Radiobutton(nav, text=app.tabs.tab(tab, "text"), style="Nav.TRadiobutton",
                        value=tab, variable=app.navigation, command=lambda t=tab: select_tab(t)).pack(side="left")
    history = app.history_tab
    history.columnconfigure(0, weight=2, uniform="history")
    history.columnconfigure(1, weight=1, uniform="history")
    history_side = ttk.Frame(history, style="Canvas.TFrame")
    history_side.grid(row=0, column=1, sticky="new", padx=(8, 0))
    inspector = card(history_side)
    history = ttk.Frame(history, style="Card.TFrame", padding=24)
    history.grid(row=0, column=0, sticky="new", padx=(0, 16))
    heading = ttk.Frame(history)
    heading.pack(fill="x", pady=(0, 12))
    ttk.Button(heading, text="Обновить", image=icon("refresh", with_text=True), padding=(12, 7, 12, 9), compound="left", command=app._refresh_history).pack(side="right")
    ttk.Label(heading, text="Сохранённые пакеты и файлы", style="Heading.TLabel").pack(side="left")
    ttk.Label(history, text="История конвертаций в папке KeeneticZapret-converted", style="Muted.TLabel").pack(anchor="w")
    app.history_search = StringVar(root)
    ttk.Entry(history, textvariable=app.history_search, style="Search.TEntry").pack(fill="x", pady=(4, 10))
    app.history_list = PackageList(history, app)
    app.history_list.pack(fill="both", expand=True)
    ttk.Label(inspector, text="Детали пакета", style="SideMuted.TLabel").pack(anchor="w")
    app.history_title = ttk.Label(inspector, style="Side.TLabel", font=("Spline Sans Mono Medium", -15), wraplength=244)
    app.history_title.pack(anchor="w", pady=(4, 14))
    path_panel, _ = disclosure(inspector, "Каталог пакета", icon)
    app.history_detail = ttk.Label(path_panel, style="SideMuted.TLabel", wraplength=244)
    app.history_detail.pack(anchor="w", pady=(0, 14))
    ttk.Label(inspector, text="СОДЕРЖИМОЕ", style="SideMuted.TLabel").pack(anchor="w", pady=(12, 6))
    app.history_contents = ttk.Frame(inspector)
    app.history_contents.pack(fill="x", pady=(0, 16))
    actions = ttk.Frame(inspector, style="Side.TFrame")
    actions.pack(fill="x")
    app.history_report = ttk.Button(actions, text=" Открыть отчёт", image=icon("description"), compound="left", command=lambda: app._open_history(True))
    app.history_report.pack(fill="x")
    folder_icon = icon("folder_open", with_text=True)
    folder_button_image = (folder_icon, "disabled", folder_icon)
    app.history_folder = ttk.Button(actions, text="Открыть папку", image=folder_button_image, padding=(12, 4, 12, 8), compound="left", command=lambda: app._open_history(False))
    app.history_folder.pack(fill="x", pady=6)
    activity = card(history_side)
    ttk.Label(activity, text="История действий", font=TITLE, image=icon("history"), compound="left").pack(anchor="w")
    app.history_activity = ttk.Label(activity, style="Side.TLabel", wraplength=244)
    app.history_activity.pack(anchor="w", pady=6)
    app.history_search.trace_add("write", lambda *_: app._filter_history())
    app.tabs.bind("<<NotebookTabChanged>>", app._tab_changed)
    main = ScrollPanel(conversion)
    main.pack(fill="both", expand=True)
    app.main_panel = main
    main.body.configure(style="Canvas.TFrame", padding=(0, 24))
    main.body.columnconfigure(0, weight=2, uniform="columns")
    main.body.columnconfigure(1, weight=1, uniform="columns")
    left_column = ttk.Frame(main.body, style="Canvas.TFrame")
    left_column.grid(row=0, column=0, sticky="new", padx=(0, 16))
    right_column = ttk.Frame(main.body, style="Canvas.TFrame")
    right_column.grid(row=0, column=1, sticky="new", padx=(8, 0))
    last_gutter = None
    def align_content(event):
        nonlocal last_gutter
        gutter = max(24, (event.width-1104)//2)
        if gutter == last_gutter:
            return
        last_gutter = gutter
        main.body.configure(padding=(gutter, 24))
        header.configure(padding=(gutter, 10))
        footer.configure(padding=(gutter, 12))
        app.history_tab.configure(padding=(gutter, 24))
    root.bind("<Configure>", lambda e: align_content(e) if e.widget is root else None, add="+")
    side = card(right_column)
    body = card(left_column, (24, 20))
    ttk.Label(body, text="Источник и стратегия", style="Heading.TLabel").pack(anchor="w")
    ttk.Label(body, text="Укажите папку сборки Flowseal и выберите исходный сценарий", style="Muted.TLabel").pack(anchor="w", pady=(2, 14))
    source_row = ttk.Frame(body)
    source_row.pack(fill="x", pady=(0, 12))
    ttk.Label(source_row, text="Папка Flowseal").pack(anchor="w", pady=(0, 6))
    ttk.Button(source_row, text="Выбрать…", command=app._choose_source).pack(side="right", padx=(10, 0))
    ttk.Entry(source_row, textvariable=app.source, style="Folder.TEntry", font=MONO).pack(fill="x", expand=True, side="left")
    profile_row = ttk.Frame(body)
    profile_row.pack(fill="x")
    ttk.Button(profile_row, text="Обновить", image=icon("refresh", with_text=True), padding=(12, 7, 12, 9), compound="left", command=app._scan_profiles).pack(side="right", anchor="s", padx=(10, 0))
    profile_field = ttk.Frame(profile_row)
    profile_field.pack(fill="x")
    ttk.Label(profile_field, text="Стратегия").pack(anchor="w", pady=(0, 6))
    app.profile_box = ProfilePicker(profile_field, app.profile, app._on_profile_changed)
    app.profile_box.combo.pack(fill="x")
    body = card(left_column, (24, 18))
    ttk.Label(body, text="Платформа и сеть", style="Heading.TLabel").pack(anchor="w", pady=(0, 12))
    left, right = pair(body)
    field(left, "Платформа", app.target_label, list(targets))
    app.interface_box = field(right, "WAN-интерфейс", app.interface, ("eth3", "eth2.2", "ppp0", "pppoe-wan"), readonly=False)
    list_options = ttk.Frame(body)
    list_options.pack(fill="x")
    app.list_mode_box = field(list_options, "Источник списков", app.list_mode_label, list(list_modes))
    app.list_mode_box.master.pack_configure(pady=(0, 4))
    ttk.Label(list_options, textvariable=app.list_mode_hint, style="Muted.TLabel", wraplength=560).pack(anchor="w", pady=(0, 10))
    app.router_snapshot_panel = ttk.Frame(list_options)
    ttk.Label(app.router_snapshot_panel, text="Сохранённый nfqws2.conf с роутера").pack(anchor="w", pady=(0, 6))
    ttk.Button(app.router_snapshot_panel, text="Выбрать…", command=app._choose_router_config).pack(side="right", padx=(10, 0))
    ttk.Entry(app.router_snapshot_panel, textvariable=app.router_config_path).pack(fill="x", expand=True, side="left")
    checks = ttk.Frame(body)
    checks.pack(fill="x")
    app.ipv6_button = ttk.Checkbutton(checks, text="Обрабатывать IPv6", variable=app.ipv6)
    app.ipv6_button.pack(side="left")
    ttk.Checkbutton(checks, text="Создать ZIP", variable=app.archive).pack(side="left", padx=20)
    advanced, app.advanced_button = disclosure(card(left_column, (24, 8)), "Дополнительные параметры", icon)
    app.advanced_button.invoke()
    left, right = pair(advanced)
    app.policy_entry = field(left, "Политика Keenetic", app.policy_name)
    ttk.Label(right, text="Номер NFQUEUE").pack(anchor="w", pady=(0, 6))
    app.queue_box = ttk.Spinbox(right, from_=0, to=65535, textvariable=app.queue_num, width=10)
    app.queue_box.pack(fill="x")
    left, right = pair(advanced)
    field(left, "Игровые порты", app.game_filter_label, list(games))
    app.ipset_box = field(right, "Списки IPSET", app.ipset_label, list(ipsets))
    checks = ttk.Frame(advanced)
    checks.pack(fill="x")
    app.policy_exclude_button = ttk.Checkbutton(checks, text="Исключать устройства политики", variable=app.policy_exclude)
    app.policy_exclude_button.pack(side="left")
    ttk.Checkbutton(checks, text="Строгий режим", variable=app.strict).pack(side="left", padx=12)
    experiments, app.experiments_button = disclosure(card(left_column, (24, 8)), "Экспериментальные настройки", icon)
    ttk.Checkbutton(experiments, text="TLS fake из живого ClientHello", variable=app.clone_tls).pack(anchor="w", pady=(0, 12))
    ttk.Label(experiments, text="Лимит fake-повторов (0 — исходный)").pack(anchor="w", pady=(0, 6))
    ttk.Spinbox(experiments, from_=0, to=100, width=8, textvariable=app.fake_repeats_limit).pack(anchor="w")
    help_body, app.faq_button = disclosure(card(left_column, (24, 8)), "FAQ", icon)
    for title, explanation in FAQ:
        ttk.Label(help_body, text=title, style="Heading.TLabel").pack(anchor="w", pady=(8, 6))
        label = ttk.Label(help_body, text=explanation, wraplength=480, justify="left")
        label.pack(fill="x", pady=(0, 16))
        label.bind("<Configure>", lambda event: event.widget.configure(wraplength=max(1, event.width-4))
                   if int(event.widget.cget("wraplength")) != max(1, event.width-4) else None)
    ttk.Label(side, text="РЕЗУЛЬТАТ", style="SideMuted.TLabel").pack(anchor="w", pady=(0, 8))
    result_title = ttk.Frame(side)
    result_title.pack(anchor="w", pady=(0, 16))
    ttk.Label(result_title, text="Конфиг для ", font=("Arial", -18, "bold")).pack(side="left")
    ttk.Label(result_title, text="nfqws2", font=HEADLINE).pack(side="left")
    pipeline = ttk.Frame(side, style="Segment.TFrame", padding=(10, 9))
    pipeline.pack(fill="x", pady=(0, 10))
    ttk.Label(pipeline, text="  nfqws2.conf", image=icon("arrow_forward"), compound="left", style="Pipeline.TLabel", font=MONO).pack(side="right")
    ttk.Label(pipeline, textvariable=app.profile, style="Pipeline.TLabel", font=MONO_MEDIUM).pack(side="left", fill="x", expand=True)
    paths, _ = disclosure(side, "Папка сохранения", icon)
    ttk.Label(paths, textvariable=app.output, wraplength=200, font=MONO).pack(anchor="w")
    def copy_output():
        if app.output.get():
            root.clipboard_clear()
            root.clipboard_append(app.output.get())
    ttk.Button(paths, text="Копировать путь", command=copy_output).pack(anchor="w", pady=4)
    ttk.Button(paths, text="Изменить папку…", command=app._choose_output).pack(anchor="w")
    ttk.Separator(side).pack(fill="x", pady=12)
    ttk.Label(side, text="В КОМПЛЕКТЕ", style="SideMuted.TLabel").pack(anchor="w", pady=(0, 8))
    for symbol, item in (("description", "nfqws2.conf"), ("list_alt", "Списки и шаблоны"), ("fact_check", "Отчёт конвертации")):
        ttk.Label(side, text=item, image=icon(symbol, with_text=True), compound="left", font=MONO if symbol == "description" else SMALL).pack(anchor="w", pady=2)
    ttk.Separator(side).pack(fill="x", pady=12)
    app.open_button = ttk.Button(side, text="Открыть папку", image=folder_button_image, padding=(12, 4, 12, 8), compound="left", style="Secondary.TButton", command=app._open_result, state="disabled")
    app.open_button.pack(fill="x")
    settings_card = card(right_column)
    settings_heading = ttk.Frame(settings_card)
    settings_heading.pack(fill="x", pady=(0, 12))
    ttk.Label(settings_heading, text="НАСТРОЙКИ", style="Muted.TLabel").pack(side="left")
    ttk.Label(settings_heading, image=icon("tune")).pack(side="right")
    ttk.Checkbutton(settings_card, style="Switch.TCheckbutton", variable=dark_mode, command=switch_theme).pack(side="right")
    ttk.Label(settings_card, text="Тёмная тема").pack(anchor="w")
    ttk.Label(settings_card, text="Оформление интерфейса", style="Muted.TLabel").pack(anchor="w")
    install = installation.body
    ttk.Label(install, text="Установка на Keenetic", style="Heading.TLabel").pack(anchor="w", pady=(0, 10))
    ttk.Label(install, text="Подключение понадобится только для загрузки результата на роутер.", style="Muted.TLabel").pack(anchor="w", pady=(0, 20))
    app.auth_panel = ttk.Frame(install, padding=(0, 22))
    app.router_url_entry = field(app.auth_panel, "Адрес nfqws2", app.router_url)
    left, right = pair(app.auth_panel)
    app.router_user_entry = field(left, "Пользователь", app.router_user)
    app.router_password_entry = field(right, "Пароль", app.router_password, show="•")
    app.install_mode_box = field(app.auth_panel, "Режим установки", app.install_mode_label, list(modes))
    app.check_services_button = ttk.Checkbutton(app.auth_panel, text="Проверить YouTube и Discord", variable=app.check_services)
    app.check_services_button.pack(anchor="w", pady=(0, 18))
    actions = ttk.Frame(app.auth_panel)
    actions.pack(anchor="w", pady=6)
    ttk.Button(actions, text="Проверить установленную стратегию", command=lambda: app._router_action(False)).pack(side="left")
    ttk.Button(actions, text="Вернуть прежнюю конфигурацию", command=lambda: app._router_action(True)).pack(side="left", padx=8)
    ttk.Label(app.auth_panel, text="Перед установкой программа сохранит текущий конфиг для отката.", style="Muted.TLabel").pack(anchor="w")
    ttk.Label(journal, text="Журнал конвертации", style="Heading.TLabel").pack(anchor="w", pady=(0, 14))
    log_scroll = ttk.Scrollbar(journal)
    log_scroll.pack(side="right", fill="y")
    app.log = Text(journal, wrap="word", font=MONO, background=BG, foreground=INK, relief="flat", padx=12, pady=12, yscrollcommand=log_scroll.set)
    app.log.pack(fill="both", expand=True)
    log_scroll.configure(command=app.log.yview)
    app.log.insert("end", "Пока нет запусков. Здесь появятся результат и предупреждения.")
    app.log.configure(state="disabled")
    main.enable_wheel()
    installation.enable_wheel()
    app._on_install_changed()
