import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError

from tests.test_deployer import FakeApi, make_bundle
from zapret_keenetic import deployer as d


class ReviewAndRestoreTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.settings = d.DeploymentSettings(make_bundle(Path(temp.name)), password="test", mode="exact")
        self.api = FakeApi()

    def install(self, **kwargs):
        return d.deploy_bundle(self.settings, api=self.api, **kwargs)

    def test_cancel_before_write(self):
        def review(old, new, lists):
            self.assertEqual((old, new), ("OLD_CONFIG\n", "NEW_CONFIG\n"))
            self.assertEqual(set(lists), {"new.list", "existing.list"})
            return False
        with self.assertRaises(d.InstallationCancelled):
            self.install(review=review)
        self.assertEqual(self.api.saved_files, [])
        self.assertEqual(self.api.restart_count, 0)

    def test_concurrent_list_edit_prevents_install(self):
        def review(*args):
            self.api.lists["existing.list"] = "new user edit"
            return True
        with self.assertRaisesRegex(d.DeploymentError, "изменились"):
            self.install(review=review)
        self.assertEqual(self.api.saved_files, [])

    def test_restore_with_unchanged_and_unrelated_lists(self):
        self.api.lists["existing.list"] = "new.example\n"
        result = self.install()
        self.assertNotIn("existing.list", self.api.saved_files)
        self.api.lists["existing.list"] = "later edit"
        self.api.lists["auto.list"] = "later discovery"
        d.restore_backup(self.settings, result.backup, api=self.api)
        self.assertEqual(self.api.conf["nfqws2.conf"], "OLD_CONFIG\n")
        self.assertEqual(self.api.lists, {"existing.list": "later edit", "auto.list": "later discovery"})
        self.assertEqual(self.api.restart_count, 2)

    def test_restore_restart_failure_returns_to_installed_state(self):
        result = self.install()
        expected = dict(self.api.lists)
        self.api.restart_count = 0
        self.api.fail_first_restart = True
        with self.assertRaisesRegex(d.DeploymentError, "восстановлена"):
            d.restore_backup(self.settings, result.backup, api=self.api)
        self.assertEqual(self.api.lists, expected)
        self.assertEqual(self.api.conf["nfqws2.conf"], "NEW_CONFIG\n")

    def test_restore_rejects_drift_then_corrupt_backup(self):
        result = self.install()
        self.api.lists["new.list"] = "edited"
        with self.assertRaisesRegex(d.DeploymentError, "изменились"):
            d.restore_backup(self.settings, result.backup, api=self.api)
        self.api.lists["new.list"] = "added.example\n"
        (result.backup / "nfqws2.conf").write_text("corrupt")
        with self.assertRaisesRegex(d.DeploymentError, "копии"):
            d.restore_backup(self.settings, result.backup, api=self.api)
        self.assertEqual(self.api.restart_count, 1)

    def test_strategy_requires_matching_installed_config(self):
        with patch.object(d, "_connectivity_checks", return_value=[]) as checks:
            with self.assertRaises(d.DeploymentError):
                d.test_strategy(self.settings, "wrong", api=self.api)
            checks.assert_not_called()
            self.assertEqual(d.test_strategy(self.settings, d.config_digest("OLD_CONFIG"), api=self.api), [])
            checks.assert_called_once()

    def test_network_checks_report_server_failure_and_wrong_discord_content(self):
        response = io.BytesIO(b"{}")
        response.status = 200
        with patch("urllib.request.build_opener") as build:
            build.return_value.open.side_effect = [HTTPError("test", 503, "busy", {}, None), response]
            checks = d._connectivity_checks(1)
        self.assertEqual([x.status for x in checks], [503, 200])
        self.assertFalse(any(x.ok for x in checks))

    def test_diff_distinguishes_large_blobs(self):
        diff = d.config_diff("--blob=x:0x" + "ef"*2000, "--blob=x:0x" + "ff"*2000)
        self.assertLess(len(diff), 400)
        self.assertIn("-"+"--blob=x:", diff)
        self.assertIn("+"+"--blob=x:", diff)
