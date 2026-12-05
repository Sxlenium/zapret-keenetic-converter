from __future__ import annotations

import queue
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from zapret_keenetic.converter import ConverterSettings
from zapret_keenetic.deployer import DeploymentSettings
from zapret_keenetic.gui import ConverterApp


class GuiErrorsTest(unittest.TestCase):
    def test_worker_keeps_failure_location_and_paths_in_journal(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            settings = ConverterSettings(
                source=Path(temp) / "flowseal", profile="general.bat",
                output=Path(temp) / "result", list_mode="router",
                router_config=Path(temp) / "nfqws2.conf",
            )
            deployment = DeploymentSettings(
                bundle=settings.output, router_url="http://router.invalid/",
                username="root", password="private-test-password",
            )
            app = SimpleNamespace(_worker_messages=queue.Queue())

            def fail_read(*_args):
                raise FileNotFoundError(2, "No such file or directory")

            with patch("zapret_keenetic.gui.read_router_snapshot", side_effect=fail_read):
                ConverterApp._convert_worker(app, settings, deployment)
            messages = []
            while not app._worker_messages.empty():
                messages.append(app._worker_messages.get_nowait())
            details = "\n".join(str(payload) for kind, payload in messages if kind == "diagnostic")
            self.assertIn("fail_read", details)
            self.assertIn(str(settings.source), details)
            self.assertIn(str(settings.output), details)
            self.assertIn(str(settings.router_config), details)
            self.assertIn("general.bat", details)
            self.assertNotIn(deployment.password, details)
            self.assertEqual(messages[-1][0], "error")


if __name__ == "__main__":
    unittest.main()
