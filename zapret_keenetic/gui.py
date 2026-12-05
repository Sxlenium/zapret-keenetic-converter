from __future__ import annotations

import os
import queue
import re
import json
import subprocess
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path
from tkinter import BooleanVar, IntVar, StringVar, TclError, Text, Tk, Toplevel, filedialog, messagebox
from tkinter import ttk

from . import __version__
from .comparison import compare_configs
from .converter import ConversionError, ConversionResult, ConverterSettings, convert, parse_batch
from .deployer import (
    DeploymentError,
    DeploymentResult,
    DeploymentSettings,
    deploy_bundle,
    deployment_report,
    read_router_snapshot, InstallationCancelled, restore_backup, test_strategy,
)


TARGET_LABELS = {
    "Keenetic / Entware": "keenetic",
    "OpenWrt": "openwrt",
}
GAME_FILTER_LABELS = {
    "Выключен": "disabled",
    "TCP и UDP": "all",
    "Только TCP": "tcp",
    "Только UDP": "udp",
}
IPSET_LABELS = {
    "Загруженный список": "loaded",
    "Текущий ipset-all.txt": "current",
}
LIST_MODE_LABELS = {
    "Списки Flowseal": "source",
    "Списки роутера — сохранить автообнаружение": "router",
}
INSTALL_MODE_LABELS = {
    "Точный: полностью заменить конфиг выбранной стратегией": "exact",
    "Гибридный: Discord Flowseal + адаптивный YouTube": "hybrid",
}


def discover_profiles(source: Path) -> list[str]:
    """Find real winws profiles and return source-relative paths."""
    if not source.is_dir():
        return []
    profiles: list[str] = []
    for folder, directories, filenames in os.walk(source):
        directories[:] = [name for name in directories if name.lower() not in {".git", "bin"}]
        for filename in filenames:
            if not filename.lower().endswith(".bat"):
                continue
            candidate = Path(folder) / filename
            try:
                base, parsed = parse_batch(candidate, source)
                action = "lua-desync" if any(o.name == "ws-mode" for o in base) else "dpi-desync"
            except (ConversionError, OSError):
                continue
            if any(option.name == action and option.value for profile in parsed for option in profile):
                profiles.append(candidate.relative_to(source).as_posix())
    return sorted(profiles, key=lambda value: ("general" not in value.lower(), value.lower()))


def suggest_output(source: Path, profile: str, target: str, moment: datetime | None = None) -> Path:
    stamp = (moment or datetime.now()).strftime("%Y%m%d-%H%M%S")
    stem = Path(profile).stem
    safe_stem = re.sub(r"[^0-9A-Za-zА-Яа-яЁё_-]+", "-", stem).strip("-").lower() or "profile"
    parent = source.parent / "KeeneticZapret-converted"
    candidate = parent / f"{safe_stem}-{target}-{stamp}"
    suffix = 2
    while candidate.exists():
        candidate = parent / f"{safe_stem}-{target}-{stamp}-{suffix}"
        suffix += 1
    return candidate


def _open_path(path: Path) -> None:
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class ConverterApp:
    def __init__(self, root: Tk):
        self.root = root
        self.root.title(f"Flowseal → nfqws2 — конвертер {__version__}")
        self.root.geometry("1060x780")
        self.root.minsize(920, 650)
        self.root.option_add("*tearOff", False)

        self.source = StringVar()
        self.profile = StringVar()
        self.output = StringVar()
        self.target_label = StringVar(value="Keenetic / Entware")
        self.interface = StringVar(value="eth3")
        self.game_filter_label = StringVar(value="Выключен")
        self.ipset_label = StringVar(value=next(iter(IPSET_LABELS)))
        self.list_mode_label = StringVar(value=next(iter(LIST_MODE_LABELS)))
        self.router_config_path = StringVar()
        self.list_mode_hint = StringVar()
        self.ipv6 = BooleanVar(value=True)
        self.policy_name = StringVar(value="nfqws")
        self.policy_exclude = BooleanVar(value=False)
        self.queue_num = IntVar(value=300)
        self.strict = BooleanVar(value=False)
        self.clone_tls = BooleanVar(value=False)
        self.fake_repeats_limit = StringVar(value="0")
        self.archive = BooleanVar(value=False)
        self.install_after_convert = BooleanVar(value=False)
        self.install_mode_label = StringVar(value=next(iter(INSTALL_MODE_LABELS)))
        self.router_url = StringVar(value="http://192.168.1.1:90/")
        self.router_user = StringVar(value="root")
        self.router_password = StringVar()
        self.check_services = BooleanVar(value=True)
        self.status = StringVar(value="Выберите папку zapret-discord-youtube")
        self.last_backup = None
        self.busy = False
        self.last_output: Path | None = None
        self.session_outputs: set[Path] = set()
        self.last_history_check = None
        self._output_was_selected = False
        self._worker_messages: queue.Queue[tuple[str, object]] = queue.Queue()

        self.root.protocol("WM_DELETE_WINDOW", self._close)
        self._configure_style()
        self._build()
        self.target_label.trace_add("write", self._on_target_changed)
        self.list_mode_label.trace_add("write", self._on_lists_changed)

    def _close(self):
        if self.busy:
            messagebox.showinfo("Операция выполняется", "Дождитесь окончания операции. Сравнение можно закрыть кнопкой «Отмена».")
        else:
            self.root.destroy()

    def _configure_style(self) -> None:
        from .gui_layout import configure_style
        configure_style(self.root)

    def _build(self) -> None:
        from .gui_layout import build
        build(self, __version__, TARGET_LABELS, GAME_FILTER_LABELS, IPSET_LABELS, INSTALL_MODE_LABELS, LIST_MODE_LABELS)

    def _choose_router_config(self) -> None:
        selected = filedialog.askopenfilename(title="Сохранённый nfqws2.conf с роутера",
            filetypes=(("Конфигурация nfqws2", "*.conf"), ("Все файлы", "*.*")))
        if selected:
            self.router_config_path.set(selected)

    def _on_lists_changed(self, *_args: object) -> None:
        keenetic = TARGET_LABELS[self.target_label.get()] == "keenetic"
        if not keenetic and LIST_MODE_LABELS[self.list_mode_label.get()] == "router":
            self.list_mode_label.set(next(iter(LIST_MODE_LABELS)))
        router = keenetic and LIST_MODE_LABELS[self.list_mode_label.get()] == "router"
        self.list_mode_box.configure(state="readonly" if keenetic else "disabled")
        if router and not self.install_after_convert.get():
            self.router_snapshot_panel.pack(fill="x", pady=(0, 12))
        else:
            self.router_snapshot_panel.pack_forget()
        self.list_mode_hint.set(
            "Списки не заменяются. WAN, политика, IPv6 и автообнаружение берутся из конфига роутера. "
            + ("Конфиг будет прочитан при установке." if self.install_after_convert.get() else "Выберите сохранённый nfqws2.conf.")
            if router else "Списки и параметры переносятся из выбранной стратегии Flowseal."
        )
        for widget in (self.interface_box, self.ipv6_button, self.queue_box, self.ipset_box):
            widget.configure(state="disabled" if router else ("readonly" if widget is self.ipset_box else "normal"))
        self.policy_entry.configure(state="normal" if keenetic and not router else "disabled")
        self.policy_exclude_button.configure(state="normal" if keenetic and not router else "disabled")
        if router:
            self.install_mode_label.set(next(iter(INSTALL_MODE_LABELS)))
        self.install_mode_box.configure(state="readonly" if self.install_after_convert.get() and not router else "disabled")
    def _choose_source(self) -> None:
        initial = self.source.get() or str(Path.home())
        selected = filedialog.askdirectory(title="Выберите папку zapret-discord-youtube", initialdir=initial)
        if not selected:
            return
        self.source.set(selected)
        self._output_was_selected = False
        self._scan_profiles()

    def _scan_profiles(self) -> None:
        source = Path(self.source.get().strip()).expanduser()
        self.status.set("Поиск стратегий…")
        self.root.update_idletasks()
        profiles = discover_profiles(source)
        self.profile_box.set_profiles(profiles)
        if profiles:
            current = self.profile.get()
            self.profile.set(current if current in profiles else profiles[0])
            self.status.set(f"Найдено стратегий: {len(profiles)}")
            self._refresh_output()
        else:
            self.profile.set("")
            self.status.set("Рабочие .bat-стратегии не найдены")
            messagebox.showwarning(
                "Стратегии не найдены",
                "В выбранной папке не найдены .bat-файлы с распознаваемой командой winws.exe или winws2.exe.",
            )

    def _choose_output(self) -> None:
        initial = self.output.get() or str(Path.home())
        selected = filedialog.askdirectory(title="Выберите пустую папку результата", initialdir=initial)
        if selected:
            self.output.set(selected)
            self._output_was_selected = True

    def _on_profile_changed(self, _event: object | None = None) -> None:
        self._output_was_selected = False
        self._refresh_output()

    def _on_target_changed(self, *_args: object) -> None:
        target = TARGET_LABELS[self.target_label.get()]
        if target == "openwrt" and self.interface.get() == "eth3":
            self.interface.set("pppoe-wan")
        elif target == "keenetic" and self.interface.get() == "pppoe-wan":
            self.interface.set("eth3")
        state = "normal" if target == "keenetic" else "disabled"
        self.policy_entry.configure(state=state)
        self.policy_exclude_button.configure(state=state)
        if target != "keenetic":
            self.install_after_convert.set(False)
        self._on_install_changed()
        if not self._output_was_selected:
            self._refresh_output()

    def _on_install_changed(self) -> None:
        enabled = self.install_after_convert.get() and TARGET_LABELS[self.target_label.get()] == "keenetic"
        self.install_check.configure(state="normal" if TARGET_LABELS[self.target_label.get()] == "keenetic" else "disabled")
        if enabled:
            self.footer_target.pack(side="right", before=self.install_check)
            self.auth_panel.pack(fill="x")
        else:
            self.footer_target.pack_forget()
            self.auth_panel.pack_forget()
        state = "readonly" if enabled else "disabled"
        self.install_mode_box.configure(state=state)
        entry_state = "normal" if enabled else "disabled"
        self.router_url_entry.configure(state=entry_state)
        self.router_user_entry.configure(state=entry_state)
        self.router_password_entry.configure(state=entry_state)
        self.check_services_button.configure(state=entry_state)
        self.convert_button.configure(
            text="Создать и установить" if enabled else "Создать конфиг"
        )
        self._on_lists_changed()

    def _refresh_output(self) -> None:
        source_text = self.source.get().strip()
        profile = self.profile.get().strip()
        if not source_text or not profile or self._output_was_selected:
            return
        target = TARGET_LABELS[self.target_label.get()]
        self.output.set(str(suggest_output(Path(source_text).expanduser(), profile, target)))

    def _tab_changed(self, _event):
        self.navigation.set(self.tabs.select())
        if self.tabs.select() == str(self.history_tab):
            for widget in (self.convert_button, self.footer_target, self.install_check, self.footer_status):
                widget.pack_forget()
            self.history_compare.pack(side="right")
            self._refresh_history()
        else:
            if self.convert_button.winfo_manager() and not self.history_compare.winfo_manager():
                return
            self.history_compare.pack_forget()
            self.convert_button.pack(side="right", padx=(15, 0))
            self.install_check.pack(side="right", padx=8)
            self.footer_status.pack(side="left", fill="x", expand=True)
            if self.install_after_convert.get():
                self.footer_target.pack(side="right", before=self.install_check)

    def _refresh_history(self):
        candidates = set(self.session_outputs)
        downloads = Path.home() / "Downloads"
        roots = {downloads / "KeeneticZapret-converted"}
        roots.update(downloads.glob("*/KeeneticZapret-converted"))
        if self.source.get().strip():
            roots.add(Path(self.source.get()).expanduser().parent / "KeeneticZapret-converted")
        for directory in roots:
            candidates.update(report.parent for report in directory.glob("*/report.json"))
        packages = []
        previous = getattr(self, "_history_reports", {})
        reports = {}
        for directory in candidates:
            report = directory / "report.json"
            try:
                stat = report.stat()
                stamp = (stat.st_mtime_ns, stat.st_size)
                cached = previous.get(directory)
                source = cached[1] if cached and cached[0] == stamp else json.loads(report.read_text(encoding="utf-8-sig"))["source"]
                if isinstance(source, str):
                    reports[directory] = (stamp, source)
                    packages.append((stat.st_mtime, Path(source).name, str(directory)))
            except (OSError, ValueError, KeyError, TypeError):
                continue
        self._history_reports = reports
        self.history_packages = sorted(packages, reverse=True)
        self._filter_history()

    def _filter_history(self):
        values = {}
        query = self.history_search.get().strip().casefold()
        for timestamp, name, path in getattr(self, "history_packages", ()):
            date = datetime.fromtimestamp(timestamp).strftime("%d.%m.%Y %H:%M")
            if query in f"{name} {path} {date}".casefold():
                values[path] = name, date
        self.history_list.populate(values)

    def _history_selected(self, _event=None):
        rows = self.history_list.selection()
        name = self.history_list.values[rows[0]][0] if rows else "Детали пакета"
        empty_text = "По вашему запросу пакеты не найдены." if self.history_search.get().strip() else "Выберите исходную папку Flowseal, чтобы увидеть сохранённые пакеты."
        self.history_title.configure(text=name if rows else empty_text)
        self.history_detail.configure(text=rows[0] if rows else empty_text)
        entries = [p for p in ("nfqws2.conf", "web-import/nfqws2.conf", "web-import/nfqws2-hybrid.conf", "REPORT.md", "report.json") if rows and (Path(rows[0]) / p).is_file()]
        from .gui_assets import MONO
        if entries != getattr(self, "_displayed_entries", None):
            self._displayed_entries = entries
            for widget in self.history_contents.winfo_children():
                widget.destroy()
            for filename in entries:
                ttk.Label(self.history_contents, text="  " + filename, font=MONO,
                          image=self.symbols("description"), compound="left", style="Pipeline.TLabel",
                          padding=(6, 5)).pack(fill="x", pady=2)
        events = []
        if rows:
            events.append("Конвертация · " + str(self.history_list.values[rows[0]][1]))
            if self.last_history_check and self.last_history_check[0] == rows[0]:
                events.append(self.last_history_check[1])
        self.history_activity.configure(text="\n".join(events))
        self.history_compare.configure(state="normal" if rows and not self.busy and self._history_config(Path(rows[0])).is_file() else "disabled")
        self.history_folder.configure(state="normal" if rows else "disabled")
        self.history_report.configure(state="normal" if rows and (Path(rows[0]) / "REPORT.md").is_file() else "disabled")

    def _open_history(self, report):
        selected = self.history_list.selection()
        if selected:
            path = Path(selected[0])
            try:
                _open_path(path / "REPORT.md" if report else path)
            except OSError as error:
                messagebox.showerror("Не удалось открыть пакет", str(error))

    @staticmethod
    def _history_config(bundle):
        web = bundle / "web-import"
        try:
            record = json.loads((bundle / "deployment.json").read_text(encoding="utf-8-sig"))
            if Path(record["installed_config"]).name == "nfqws2-hybrid.conf":
                return web / "nfqws2-hybrid.conf"
        except (OSError, ValueError, TypeError, KeyError):
            pass
        return web / "nfqws2.conf" if web.is_dir() else bundle / "nfqws2.conf"

    def _compare_history(self):
        rows = self.history_list.selection()
        if self.busy or not rows:
            return
        bundle = Path(rows[0])
        config = self._history_config(bundle)
        name = self.history_list.values[rows[0]][0]
        dialog = Toplevel(self.root)
        dialog.title("Сравнить с активным")
        dialog.transient(self.root)
        body = ttk.Frame(dialog, padding=18)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=name, style="Heading.TLabel").pack(anchor="w")
        ttk.Label(body, text=str(config.relative_to(bundle)), style="Muted.TLabel").pack(anchor="w", pady=(2, 12))
        from .gui_layout import field
        address = StringVar(dialog, self.router_url.get())
        user = StringVar(dialog, self.router_user.get())
        password = StringVar(dialog, self.router_password.get())
        field(body, "Адрес web-интерфейса nfqws2", address)
        field(body, "Пользователь", user)
        entry = field(body, "Пароль", password, show="•")
        def start():
            if not (address.get().strip() and user.get().strip() and password.get()):
                messagebox.showerror("Подключение", "Заполните адрес, пользователя и пароль.", parent=dialog)
                return
            settings = DeploymentSettings(bundle=bundle, router_url=address.get().strip(),
                                          username=user.get().strip(), password=password.get())
            dialog.destroy()
            self.busy = True
            self.convert_button.configure(state="disabled")
            self.history_compare.configure(state="disabled")
            self.progress.start(12)
            threading.Thread(target=self._compare_worker, args=(settings, config, name), daemon=True).start()
            self.root.after(100, self._poll_worker)
        ttk.Button(body, text="Сравнить", style="Primary.TButton", command=start).pack(anchor="e")
        dialog.bind("<Escape>", lambda _: dialog.destroy())
        dialog.grab_set()
        entry.focus_set()

    def _compare_worker(self, settings, config, name):
        try:
            proposed = config.read_text(encoding="utf-8-sig")
            current, _ = read_router_snapshot(settings)
            comparison = compare_configs(current, proposed, name, str(config.relative_to(settings.bundle)))
            self._worker_messages.put(("comparison", (settings.bundle, comparison)))
        except Exception as error:
            self._worker_messages.put(("comparison_error", str(error)))

    def _settings(self) -> ConverterSettings:
        list_mode = LIST_MODE_LABELS[self.list_mode_label.get()]
        source_text = self.source.get().strip()
        profile = self.profile.get().strip()
        output_text = self.output.get().strip()
        interface = self.interface.get().strip()
        policy_name = self.policy_name.get().strip()
        try:
            queue_num = int(self.queue_num.get())
        except (TypeError, ValueError) as error:
            raise ConversionError("Номер NFQUEUE должен быть целым числом") from error
        if not source_text:
            raise ConversionError("Выберите папку zapret-discord-youtube")
        source = Path(source_text).expanduser()
        if not source.is_dir():
            raise ConversionError("Выберите существующую папку zapret-discord-youtube")
        if not profile:
            raise ConversionError("Выберите стратегию")
        if not output_text:
            raise ConversionError("Выберите папку результата")
        output = Path(output_text).expanduser()
        if not interface and list_mode != "router":
            raise ConversionError("Укажите WAN-интерфейс")
        if not 0 <= queue_num <= 65535:
            raise ConversionError("Номер NFQUEUE должен быть от 0 до 65535")
        target = TARGET_LABELS[self.target_label.get()]
        if target == "keenetic" and not policy_name and list_mode != "router":
            raise ConversionError("Укажите имя политики Keenetic")
        try:
            repeats_limit = int(self.fake_repeats_limit.get())
        except ValueError as error:
            raise ConversionError("Лимит повторов должен быть целым числом") from error
        if repeats_limit < 0:
            raise ConversionError("Лимит повторов не может быть отрицательным")
        return ConverterSettings(
            source=source,
            profile=profile,
            output=output,
            target=target,
            interface=interface,
            game_filter=GAME_FILTER_LABELS[self.game_filter_label.get()],
            ipset_mode=IPSET_LABELS[self.ipset_label.get()],
            ipv6=self.ipv6.get(),
            policy_name=policy_name or "nfqws",
            policy_exclude=self.policy_exclude.get() if target == "keenetic" else False,
            queue_num=queue_num,
            strict=self.strict.get(),
            archive=self.archive.get(),
            tls_fake_mode="clone" if self.clone_tls.get() else "source",
            fake_repeats_limit=repeats_limit or None,
            list_mode=list_mode,
            router_config=(Path(self.router_config_path.get().strip()).expanduser()
                if list_mode == "router" and not self.install_after_convert.get() and self.router_config_path.get().strip() else None),
        )

    def _deployment_settings(self, conversion: ConverterSettings) -> DeploymentSettings | None:
        if not self.install_after_convert.get():
            return None
        if conversion.target != "keenetic":
            raise ConversionError("Автоматическая установка через Web API поддерживается только для Keenetic")
        router_url = self.router_url.get().strip()
        username = self.router_user.get().strip()
        password = self.router_password.get()
        if not router_url:
            raise ConversionError("Укажите адрес web-интерфейса nfqws2")
        if not username:
            raise ConversionError("Укажите пользователя web-интерфейса nfqws2")
        if not password:
            raise ConversionError("Введите пароль web-интерфейса nfqws2")
        return DeploymentSettings(
            bundle=conversion.output,
            router_url=router_url,
            username=username,
            password=password,
            mode=INSTALL_MODE_LABELS[self.install_mode_label.get()],
            check_services=self.check_services.get(),
            list_mode=conversion.list_mode,
        )

    def _start_conversion(self) -> None:
        try:
            settings = self._settings()
            deployment = self._deployment_settings(settings)
        except (ConversionError, OSError) as error:
            messagebox.showerror("Не заполнены параметры", str(error))
            return
        if self.busy:
            return
        self.busy = True
        self.convert_button.configure(state="disabled")
        self.open_button.configure(state="disabled")
        self.progress.start(12)
        self.status.set("Конвертация…")
        self._write_log("Запуск конвертации…\n", clear=True)
        threading.Thread(target=self._convert_worker, args=(settings, deployment), daemon=True).start()
        self.root.after(100, self._poll_worker)

    def _convert_worker(
        self, settings: ConverterSettings, deployment: DeploymentSettings | None
    ) -> None:
        stage = "Конвертация стратегии"
        try:
            if settings.list_mode == "router" and deployment:
                stage = "Чтение конфига роутера"
                self._worker_messages.put(("progress", "Чтение текущего конфига и режима списков роутера…"))
                settings.router_config_text, settings.router_template_text = read_router_snapshot(deployment)
            stage = "Конвертация стратегии"
            conversion = convert(settings)
            installed: DeploymentResult | None = None
            if deployment:
                stage = "Установка на роутер"
                installed = deploy_bundle(
                    deployment,
                    review=self._request_review,
                    progress=lambda message: self._worker_messages.put(("progress", message)),
                )
                stage = "Сохранение отчёта установки"
                report_path = conversion.output / "deployment.json"
                report_path.write_text(
                    json.dumps(deployment_report(installed), ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                    newline="\n",
                )
        except InstallationCancelled:
            self._worker_messages.put(("cancelled", conversion.output))
            return
        except Exception as error:
            # Explicit allowlist: never log deployment settings, passwords or
            # the router configuration. Traceback formatting excludes locals.
            details = (
                f"Диагностика {__version__}\nЭтап: {stage}\n"
                f"Папка Flowseal: {settings.source}\nСтратегия: {settings.profile}\n"
                f"Папка результата: {settings.output}\nРежим списков: {settings.list_mode}\n"
                + (f"Файл конфига роутера: {settings.router_config}\n" if settings.router_config else "")
                + "".join(traceback.format_exception(type(error), error, error.__traceback__))
            )
            self._worker_messages.put(("diagnostic", details))
            self._worker_messages.put(("error", f"{stage}: {error}\n\nПодробности — во вкладке «Журнал»."))
            return
        self._worker_messages.put(("success", (conversion, installed)))

    def _request_review(self, current, proposed, lists):
        answer = queue.Queue(maxsize=1)
        self._worker_messages.put(("review", (compare_configs(current, proposed), lists, answer)))
        return answer.get()

    def _show_review(self, comparison, lists, answer):
        dialog = Toplevel(self.root)
        dialog.title("Сравнение с активной конфигурацией" if answer is None else "Сравнение перед установкой")
        dialog.transient(self.root)
        from .gui_assets import BODY, MONO, MONO_MEDIUM, TITLE
        from tkinter.scrolledtext import ScrolledText
        dark = self.symbols.dark
        surface = "#171A1F" if dark else "#FFFFFF"
        ink = "#E3E5F0" if dark else "#2F323A"
        body = ttk.Frame(dialog, style="Canvas.TFrame", padding=(20, 16))
        body.pack(fill="both", expand=True)
        profiles = ttk.Frame(body, style="Canvas.TFrame")
        profiles.pack(fill="x", pady=(0, 12))
        profiles.columnconfigure((0, 1), weight=1, uniform="profiles")
        for column, (caption, value, symbol) in enumerate((
                ("Сейчас на роутере", comparison.router_profile, "history"),
                ("Выбранный пакет", comparison.package_profile, "folder_zip"))):
            panel = ttk.Frame(profiles, style="Card.TFrame", padding=(16, 12))
            panel.grid(row=0, column=column, sticky="nsew", padx=(0, 6) if column == 0 else (6, 0))
            ttk.Label(panel, text="  " + caption, image=self.symbols(symbol), compound="left",
                      style="Muted.TLabel").pack(anchor="w")
            ttk.Label(panel, text=value or "Название не указано", font=MONO_MEDIUM,
                      wraplength=250).pack(anchor="w", pady=(6, 0))
        result = ttk.Frame(body, style="Card.TFrame", padding=(18, 14))
        result.pack(fill="both", expand=True)
        ttk.Label(result, text="Различия конфигураций" if not comparison.matches else "Конфигурации совпадают",
                  font=TITLE).pack(anchor="w", pady=(0, 8))
        summary = Text(result, wrap="word", width=63, height=min(12, len(comparison.summary)+2),
                       font=BODY, background=surface, foreground=ink, relief="flat",
                       highlightthickness=0, borderwidth=0, padx=0, pady=0)
        scroll = ttk.Scrollbar(result, orient="vertical", command=summary.yview)
        def scroll_summary(first, last):
            scroll.set(first, last)
            if float(first)>0 or float(last)<1:
                if not scroll.winfo_manager():
                    scroll.pack(side="right", fill="y")
            elif scroll.winfo_manager():
                scroll.pack_forget()
        summary.configure(yscrollcommand=scroll_summary)
        summary.pack(side="left", fill="both", expand=True)
        colors = {"Добавлено": "#92D9AB" if dark else "#236339",
                  "Убрано": "#FFADA8" if dark else "#933F38",
                  "Изменено": "#B6C6ED" if dark else "#495F8B"}
        for title, color in colors.items():
            summary.tag_configure(title, font=TITLE, foreground=color, spacing1=5)
        for i, message in enumerate(comparison.summary):
            summary.insert("end", message + ("\n" if i+1<len(comparison.summary) else ""),
                           message if message in colors else "text")
        summary.configure(state="disabled")
        if answer is not None:
            ttk.Label(body, text="Списки для записи: " + (", ".join(lists) if lists else "нет"),
                      wraplength=560).pack(anchor="w", pady=4)
        details = ttk.Frame(body)
        view = ScrolledText(details, width=78, height=13, wrap="word", font=MONO, background=surface, foreground=ink, relief="flat")
        view.pack(fill="both", expand=True)
        view.tag_configure("add", foreground="#92D9AB" if dark else "#12633a")
        view.tag_configure("remove", foreground="#FFADA8" if dark else "#963330")
        def toggle_details():
            if details.winfo_manager():
                details.pack_forget()
                toggle.configure(text="Подробнее", image=self.symbols("expand_more"))
            else:
                if view.cget("state") != "disabled":
                    for line in comparison.diff.splitlines():
                        tag = "add" if line.startswith("+") else "remove" if line.startswith("-") else "context"
                        view.insert("end", line + "\n", tag)
                    view.configure(state="disabled")
                details.pack(fill="both", expand=True, pady=(6, 0))
                toggle.configure(text="Скрыть подробности", image=self.symbols("expand_less"))
        toggle = ttk.Button(body, text="Подробнее", image=self.symbols("expand_more"), compound="right", command=toggle_details)
        toggle.pack(anchor="w", pady=(8, 0))
        def finish(accepted):
            dialog.destroy()
            if answer is not None:
                answer.put(accepted)
        bar = ttk.Frame(dialog, padding=(16, 10))
        bar.pack(fill="x")
        if answer is not None:
            ttk.Button(bar, text="Установить и перезапустить", style="Primary.TButton", command=lambda: finish(True)).pack(side="right")
        cancel = ttk.Button(bar, text="Закрыть" if answer is None else "Отмена", style="Primary.TButton" if answer is None else "TButton", command=lambda: finish(False))
        cancel.pack(side="right", padx=8)
        dialog.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        dialog.bind("<Escape>", lambda _event: finish(False))
        dialog.grab_set()
        cancel.focus_set()

    def _router_action(self, restore):
        if self.busy:
            return
        if not self.router_password.get() or not self.router_user.get().strip():
            messagebox.showerror("Подключение", "Введите пользователя и пароль на вкладке «Установка».")
            return
        backup = self.last_backup
        if backup is None or restore:
            path = filedialog.askopenfilename(title="Выберите manifest.json нужной установки",
                initialdir=str(backup or self.last_output or Path.home()), filetypes=[("Резервная копия", "manifest.json")])
            if not path:
                return
            backup = Path(path).parent
        settings = DeploymentSettings(bundle=backup, router_url=self.router_url.get(),
            username=self.router_user.get(), password=self.router_password.get())
        if restore and not messagebox.askyesno("Вернуть прежнюю конфигурацию",
                f"Восстановить конфиг и списки из {backup} и перезапустить nfqws2?"):
            return
        self.busy = True
        self.convert_button.configure(state="disabled")
        self.tabs.select(self.journal_tab)
        self.progress.start(12)
        self._write_log("Восстановление…" if restore else "Проверка установленной стратегии…", clear=True)
        def work():
            try:
                if restore:
                    restore_backup(settings, backup)
                    text = "Прежняя конфигурация восстановлена. Служба nfqws2 работает."
                else:
                    from .deployer import normalize_router_url
                    manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
                    if manifest["router_url"] != normalize_router_url(settings.router_url):
                        raise DeploymentError("Выбран другой адрес роутера.")
                    checks = test_strategy(settings, manifest["installed_hashes"]["nfqws2.conf"])
                    text = "Установленный конфиг совпадает. Служба nfqws2 работает.\n" + "\n".join(
                        f"{c.url}: " + (f"HTTP {c.status}" if c.ok else f"Ошибка: {c.error}") for c in checks)
                self._worker_messages.put(("action", text))
            except Exception as error:
                self._worker_messages.put(("action", f"Операция не выполнена: {error}"))
        threading.Thread(target=work, daemon=True).start()
        self.root.after(100, self._poll_worker)

    def _poll_worker(self) -> None:
        try:
            kind, payload = self._worker_messages.get_nowait()
        except queue.Empty:
            self.root.after(100, self._poll_worker)
            return
        if kind == "review":
            self._show_review(*payload)
            self.root.after(100, self._poll_worker)
            return
        if kind not in {"progress", "diagnostic"}:
            self.busy = False
            if self.tabs.select() == str(self.history_tab):
                self._history_selected()
        if kind in {"comparison", "comparison_error"}:
            self.progress.stop()
            self.convert_button.configure(state="normal")
            self._history_selected()
            if kind == "comparison":
                bundle, comparison = payload
                outcome = "Совпадение с роутером" if comparison.matches else "Обнаружены различия"
                self.last_history_check = (str(bundle), f"{outcome} · {datetime.now():%H:%M}")
                self._history_selected()
                self._show_review(comparison, (), None)
            else:
                messagebox.showerror("Не удалось сравнить конфигурации", str(payload))
        elif kind in {"action", "cancelled"}:
            self.progress.stop()
            self.convert_button.configure(state="normal")
            self.router_password.set("")
            if kind == "cancelled":
                self.last_output = payload
                self.session_outputs.add(payload)
                self.open_button.configure(state="normal")
                payload = f"Установка отменена. Комплект сохранён: {payload}"
                if not self._output_was_selected:
                    self._refresh_output()
            self.status.set(str(payload).splitlines()[0])
            self._write_log("\n" + str(payload) + "\n")
        elif kind in {"progress", "diagnostic"}:
            if kind == "progress":
                self.status.set(str(payload))
            self._write_log(str(payload) + "\n")
            self.root.after(1, self._poll_worker)
        elif kind == "success" and isinstance(payload, tuple):
            conversion, deployment = payload
            self._conversion_finished(conversion, deployment)
        else:
            self._conversion_failed(str(payload))

    def _conversion_failed(self, message: str) -> None:
        self.tabs.select(self.journal_tab)
        self.progress.stop()
        self.convert_button.configure(state="normal")
        self.status.set("Ошибка конвертации")
        self._write_log(f"ОШИБКА: {message}\n")
        self.router_password.set("")
        messagebox.showerror("Конвертация не выполнена", message)

    def _conversion_finished(
        self, conversion: ConversionResult, deployment: DeploymentResult | None = None
    ) -> None:
        self.tabs.select(self.journal_tab)
        self.progress.stop()
        self.convert_button.configure(state="normal")
        self.open_button.configure(state="normal")
        self.last_output = conversion.output
        self.session_outputs.add(conversion.output)
        self.status.set("Установлено на роутер" if deployment else "Готово")
        if not self._output_was_selected:
            self._refresh_output()
        lines = [
            f"Результат: {conversion.output}",
            f"Профили Flowseal{(' до адаптации списков' if conversion.list_mode == 'router' else '')}: {conversion.profiles_written}/{conversion.profiles_read}",
            f"Предупреждения: {conversion.warning_count}",
            f"Конфиг: {conversion.config.name}",
            f"Отчёт: {conversion.report.name}",
        ]
        if conversion.archive:
            lines.append(f"ZIP: {conversion.archive}")
        if TARGET_LABELS[self.target_label.get()] == "keenetic":
            lines.append("Веб-интерфейс: web-import/nfqws2.conf")
        if deployment:
            self.last_backup = deployment.backup
            lines.extend(
                (
                    f"Установка: {deployment.mode}",
                    f"Загружено файлов: {len(deployment.files_uploaded)}",
                    f"nfqws2: {deployment.service_version or 'работает'}",
                    f"Резервная копия: {deployment.backup}",
                )
            )
            for check in deployment.connectivity:
                outcome = f"HTTP {check.status}" if check.ok else f"ОШИБКА: {check.error}"
                lines.append(f"Проверка {check.url}: {outcome}")
        for diagnostic in conversion.diagnostics:
            where = f", профиль {diagnostic.profile}" if diagnostic.profile else ""
            lines.append(f"[{diagnostic.level.upper()} / {diagnostic.code}{where}] {diagnostic.message}")
        self._write_log("\n".join(lines) + "\n", clear=True)
        self.router_password.set("")
        messagebox.showinfo(
            "Установка завершена" if deployment else "Конвертация завершена",
            (
                f"Готово. Создано профилей: {conversion.profiles_written}.\n"
                f"Предупреждений: {conversion.warning_count}.\n\n"
                + (
                    f"Конфигурация установлена, nfqws2 работает.\nРезервная копия: {deployment.backup}"
                    if deployment
                    else "Перед установкой откройте REPORT.md."
                )
            ),
        )

    def _write_log(self, text: str, clear: bool = False) -> None:
        self.log.configure(state="normal")
        if clear:
            self.log.delete("1.0", "end")
        self.log.insert("end", text)
        self.log.see("end")
        self.log.configure(state="disabled")

    def _open_result(self) -> None:
        if self.last_output and self.last_output.exists():
            try:
                _open_path(self.last_output)
            except OSError as error:
                messagebox.showerror("Не удалось открыть папку", str(error))


def main() -> int:
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    try:
        root = Tk()
    except TclError as error:
        print(
            "Не удалось открыть графический интерфейс Tcl/Tk. "
            "Установите обычный Python с поддержкой tkinter или используйте CLI.\n"
            f"Техническая ошибка: {error}",
            file=sys.stderr,
        )
        return 3
    ConverterApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
