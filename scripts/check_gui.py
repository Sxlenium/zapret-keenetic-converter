"""Exercise desktop controls without connecting to a router. Requires Tcl/Tk."""
from tkinter import Tk
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from zapret_keenetic.gui import ConverterApp
from zapret_keenetic.deployer import DeploymentSettings, DeploymentError


def main():
    root = Tk()
    root.withdraw()
    try:
        app = ConverterApp(root)
        root.update_idletasks()
        assert [app.tabs.tab(tab, "text") for tab in app.tabs.tabs()] == ["Конвертация", "Установка", "Журнал", "Файлы и история"]
        with TemporaryDirectory() as home, patch.object(Path, "home", return_value=Path(home)):
            app._refresh_history()
            assert app.history_report.instate(["disabled"])
            saved = Path(home) / "Downloads" / "zapret-discord-youtube-2.0.0" / "KeeneticZapret-converted" / "general-alt4"
            saved.mkdir(parents=True)
            (saved / "report.json").write_text('{"source":"general (ALT4).bat"}', encoding="utf-8")
            app._refresh_history()
            assert tuple(app.history_list.values) == (str(saved),)
        assert not app.auth_panel.winfo_manager()
        app.list_mode_label.set("Списки роутера — сохранить автообнаружение")
        assert app.router_snapshot_panel.winfo_manager() == "pack"
        assert app.interface_box.instate(["disabled"])
        app.install_after_convert.set(True)
        app._on_install_changed()
        assert app.auth_panel.winfo_manager() == "pack"
        assert app.convert_button.cget("text") == "Создать и установить"
        assert not app.router_snapshot_panel.winfo_manager()
        assert app.install_mode_box.instate(["disabled"])
        app.target_label.set("OpenWrt")
        assert not app.install_after_convert.get()
        assert not app.auth_panel.winfo_manager()
        assert app.list_mode_label.get() == "Списки Flowseal"
        assert app.policy_entry.instate(["disabled"])
        assert app.install_check.instate(["disabled"])
        app.target_label.set("Keenetic / Entware")
        assert not app.policy_entry.instate(["disabled"])
        assert app.policy_entry.master.master.master.winfo_manager()
        for button in (app.advanced_button, app.experiments_button, app.faq_button):
            panel = button.master.master.winfo_children()[0]
            initial = panel.winfo_manager()
            button.invoke()
            assert panel.winfo_manager() != initial
            button.invoke()
            assert panel.winfo_manager() == initial
        with TemporaryDirectory() as temporary, patch.object(Path, "home", return_value=Path(temporary)):
            bundle = Path(temporary) / "bundle"
            bundle.mkdir()
            (bundle / "report.json").write_text('{"source":"general.bat"}', encoding="utf-8")
            (bundle / "REPORT.md").touch()
            app.session_outputs.add(bundle)
            app._refresh_history()
            assert app.history_list.selection() == (str(bundle),)
            assert app.history_report.instate(["!disabled"])
            web = bundle / "web-import"
            web.mkdir()
            config = web / "nfqws2.conf"
            config.write_text("MODE=selected\n", encoding="utf-8")
            assert app._history_config(bundle) == config
            settings = DeploymentSettings(bundle=bundle, router_url="http://router.invalid", username="test", password="test")
            with patch("zapret_keenetic.gui.read_router_snapshot", return_value=("# Source profile: other.bat\nMODE=active\n", None)):
                app._compare_worker(settings, config, "general.bat")
            kind, (_, comparison) = app._worker_messages.get_nowait()
            assert kind == "comparison" and "-MODE=active" in comparison.diff and "+MODE=selected" in comparison.diff
            assert comparison.router_profile == "other.bat" and comparison.package_profile == "general.bat"
            app._show_review(comparison, (), None)
            dialog = root.grab_current()
            body = dialog.winfo_children()[0]
            toggle = next(w for w in body.winfo_children() if w.winfo_class() == "TButton")
            details = body.winfo_children()[-2]
            assert str(toggle.cget("text")) == "Подробнее" and not details.winfo_manager()
            toggle.invoke()
            assert details.winfo_manager() == "pack"
            toggle.invoke()
            assert not details.winfo_manager()
            dialog.destroy()
            with patch("zapret_keenetic.gui.read_router_snapshot", return_value=("MODE=selected\n", None)):
                app._compare_worker(settings, config, "general.bat")
            assert app._worker_messages.get_nowait()[1][-1].matches
            with patch("zapret_keenetic.gui.read_router_snapshot", side_effect=DeploymentError("Нет подключения")):
                app._compare_worker(settings, config, "general.bat")
            assert app._worker_messages.get_nowait() == ("comparison_error", "Нет подключения")
            app.history_search.set("отсутствует")
            assert not tuple(app.history_list.values) and app.history_compare.instate(["disabled"])
            app.history_search.set("general")
            assert app.history_list.selection() == (str(bundle),)
            # Filtering and reordering must preserve surviving cards and their scroll bindings.
            listing = app.history_list
            row = listing.rows[str(bundle)][0]
            wheel = row.bind("<MouseWheel>")
            extra = str(bundle.parent / "another")
            for keys in ((extra, str(bundle)), (str(bundle), extra), (str(bundle),)):
                listing.populate({key: (Path(key).name, "01.01.2026 12:00") for key in keys})
                assert listing.body.pack_slaves() == [listing.rows[key][0] for key in keys]
                assert listing.rows[str(bundle)][0] is row and row.bind("<MouseWheel>") == wheel
            with patch("zapret_keenetic.gui.read_router_snapshot", side_effect=RuntimeError("test failure")):
                app._compare_worker(settings, config, "general.bat")
            assert app._worker_messages.get_nowait() == ("comparison_error", "test failure")
            app.source.set(temporary)
            app.profile.set("general.bat")
            app.output.set(str(Path(temporary) / "result"))
            app.ipv6.set(False)
            app.archive.set(True)
            app.policy_exclude.set(True)
            app.strict.set(True)
            app.clone_tls.set(True)
            app.fake_repeats_limit.set("3")
            settings = app._settings()
            assert not settings.ipv6 and settings.archive and settings.policy_exclude and settings.strict
            assert settings.tls_fake_mode == "clone" and settings.fake_repeats_limit == 3
        app._write_log("GUI check", clear=True)
        assert app.log.get("1.0", "end").strip() == "GUI check"
        root.update_idletasks()
        print("GUI: tabs, disclosures, installation, platform switching, option binding and log passed.")
    finally:
        root.destroy()


if __name__ == "__main__":
    main()
