from __future__ import annotations

import tempfile
import unittest
import io
from contextlib import redirect_stdout
from unittest.mock import patch
from pathlib import Path
from zapret_keenetic.converter import ConverterSettings, convert
from zapret_keenetic.cli import main as cli_main
from tests.test_router_lists import ROUTER_CONFIG

from zapret_keenetic.deployer import (
    DeploymentError,
    DeploymentSettings,
    deploy_bundle,
    normalize_router_url,
    read_router_snapshot,
)


class FakeApi:
    def __init__(self, *, fail_first_restart: bool = False) -> None:
        self.conf = {
            "nfqws2.conf": "OLD_CONFIG\n",
            "nfqws2.conf-opkg": 'NFQWS_BASE_ARGS=""\nNFQWS_ARGS=""\nNFQWS_ARGS_IPSET=""\nNFQWS_ARGS_CUSTOM=""\n',
        }
        self.lists = {"existing.list": "old.example\n"}
        self.logged_in = False
        self.fail_first_restart = fail_first_restart
        self.restart_count = 0
        self.saved_files = []

    def login(self, username: str, password: str) -> None:
        self.logged_in = bool(username and password)

    def call(self, command: str, **fields: str) -> dict[str, object]:
        if command == "filenames":
            files = self.lists if fields["type"] == "list" else self.conf
            return {"status": 0, "files": list(files)}
        if command == "filecreate":
            self.lists[fields["filename"]] = ""
            return {"status": 0}
        if command == "fileremove":
            self.lists.pop(fields["filename"], None)
            return {"status": 0}
        if command == "restart":
            self.restart_count += 1
            if self.fail_first_restart and self.restart_count == 1:
                raise DeploymentError("synthetic restart failure")
            return {"status": 0, "output": ["Started NFQWS2 service"]}
        if command == "status":
            return {"status": 0, "service": True, "nfqws2": True, "version": "test"}
        raise AssertionError(command)

    def read(self, filename: str) -> str:
        return self.conf[filename] if filename in self.conf else self.lists[filename]

    def save(self, filename: str, content: str) -> None:
        self.saved_files.append(filename)
        target = self.conf if filename.endswith(".conf") else self.lists
        target[filename] = content if content else "\n"


def make_bundle(root: Path) -> Path:
    bundle = root / "bundle"
    lists = bundle / "web-import" / "lists"
    lists.mkdir(parents=True)
    (bundle / "web-import" / "nfqws2.conf").write_text("NEW_CONFIG\n", encoding="utf-8")
    (lists / "existing.list").write_text("new.example\n", encoding="utf-8")
    (lists / "new.list").write_text("added.example\n", encoding="utf-8")
    return bundle


def make_router_bundle(root: Path, api: FakeApi) -> Path:
    source = root / "source"
    source.mkdir()
    (source / "test.bat").write_text(
        'winws.exe --filter-udp=443 --hostlist="%LISTS%list-general.txt" '
        '--dpi-desync=fake --dpi-desync-fake-quic=0x1234 --new '
        '--filter-tcp=80,443 --hostlist="%LISTS%list-general.txt" --dpi-desync=fake',
        encoding="utf-8",
    )
    api.conf["nfqws2.conf"] = ROUTER_CONFIG
    api.lists = {name: f"keep-{name}\n" for name in ("user.list", "auto.list", "exclude.list", "ipset.list", "ipset_exclude.list")}
    return convert(ConverterSettings(source, "test.bat", root / "bundle",
        list_mode="router", router_config_text=ROUTER_CONFIG)).output


class DeployerTest(unittest.TestCase):
    def test_cli_reads_live_config_before_converting_in_router_list_mode(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            api = FakeApi()
            make_router_bundle(root, api)
            before = dict(api.lists)
            with patch("zapret_keenetic.deployer.RouterApi", return_value=api), patch("builtins.input", return_value="да"), redirect_stdout(io.StringIO()):
                status = cli_main([str(root / "source"), "test.bat", "-o", str(root / "cli-result"),
                    "--list-mode", "router", "--install", "--router-password", "secret"])
            self.assertEqual(status, 0)
            self.assertEqual(api.lists, before)
            self.assertEqual(api.saved_files, ["nfqws2.conf"])

    def test_missing_router_list_stops_install_before_any_save(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            api = FakeApi()
            bundle = make_router_bundle(root, api)
            api.lists.pop("auto.list")
            with self.assertRaisesRegex(DeploymentError, "auto.list"):
                deploy_bundle(DeploymentSettings(bundle, password="secret", mode="exact", list_mode="router"), api=api)
            self.assertEqual(api.saved_files, [])

    def test_router_lists_install_writes_only_config_and_leaves_auto_list_untouched(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            api = FakeApi()
            bundle = make_router_bundle(root, api)
            old_lists = dict(api.lists)
            result = deploy_bundle(DeploymentSettings(bundle, password="secret", mode="exact", list_mode="router"), api=api)
            self.assertEqual(api.lists, old_lists)
            self.assertEqual(api.saved_files, ["nfqws2.conf"])
            self.assertEqual(result.files_uploaded, ["nfqws2.conf"])
            self.assertIn("MODE_AUTO=", api.conf["nfqws2.conf"])

    def test_changed_router_config_is_rejected_before_any_save(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            api = FakeApi()
            bundle = make_router_bundle(root, api)
            api.conf["nfqws2.conf"] += '\nPOLICY_NAME="new-policy"\n'
            expected = api.conf["nfqws2.conf"]
            with self.assertRaisesRegex(DeploymentError, "измен"):
                deploy_bundle(DeploymentSettings(bundle, password="secret", mode="exact", list_mode="router"), api=api)
            self.assertEqual(api.saved_files, [])
            self.assertEqual(api.conf["nfqws2.conf"], expected)

    def test_router_lists_failure_restores_config_without_saving_lists(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            api = FakeApi(fail_first_restart=True)
            bundle = make_router_bundle(root, api)
            old_lists = dict(api.lists)
            with self.assertRaisesRegex(DeploymentError, "восстановлена"):
                deploy_bundle(DeploymentSettings(bundle, password="secret", mode="exact", list_mode="router"), api=api)
            self.assertEqual(api.conf["nfqws2.conf"], ROUTER_CONFIG)
            self.assertEqual(api.lists, old_lists)
            self.assertEqual(api.saved_files, ["nfqws2.conf", "nfqws2.conf"])

    def test_router_snapshot_reads_config_without_changing_router(self):
        api = FakeApi()
        current, template = read_router_snapshot(DeploymentSettings(Path("unused"), password="secret"), api=api)
        self.assertEqual(current, "OLD_CONFIG\n")
        self.assertEqual(template, api.conf["nfqws2.conf-opkg"])
        self.assertEqual(api.saved_files, [])

    def test_normalizes_router_web_url(self) -> None:
        self.assertEqual(normalize_router_url("http://192.168.1.1:90/"), "http://192.168.1.1:90/index.php")
        self.assertEqual(
            normalize_router_url("https://router.local/nfqws"),
            "https://router.local/nfqws/index.php",
        )
        with self.assertRaises(DeploymentError):
            normalize_router_url("192.168.1.1:90")

    def test_exact_install_backs_up_uploads_and_verifies(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bundle = make_bundle(root)
            api = FakeApi()
            result = deploy_bundle(
                DeploymentSettings(
                    bundle=bundle,
                    password="secret",
                    mode="exact",
                    backup_root=root / "backups",
                ),
                api=api,
            )
            self.assertTrue(api.logged_in)
            self.assertEqual(api.conf["nfqws2.conf"], "NEW_CONFIG\n")
            self.assertEqual(api.lists["existing.list"], "new.example\n")
            self.assertEqual(api.lists["new.list"], "added.example\n")
            self.assertEqual((result.backup / "nfqws2.conf").read_text(), "OLD_CONFIG\n")
            self.assertEqual((result.backup / "lists" / "existing.list").read_text(), "old.example\n")
            self.assertEqual(result.service_version, "test")

    def test_failed_restart_restores_previous_files(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            bundle = make_bundle(root)
            api = FakeApi(fail_first_restart=True)
            with self.assertRaisesRegex(DeploymentError, "прежняя конфигурация восстановлена"):
                deploy_bundle(
                    DeploymentSettings(
                        bundle=bundle,
                        password="secret",
                        mode="exact",
                        backup_root=root / "backups",
                    ),
                    api=api,
                )
            self.assertEqual(api.conf["nfqws2.conf"], "OLD_CONFIG\n")
            self.assertEqual(api.lists["existing.list"], "old.example\n")
            self.assertNotIn("new.list", api.lists)
            self.assertEqual(api.restart_count, 2)


if __name__ == "__main__":
    unittest.main()
