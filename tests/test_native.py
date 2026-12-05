import tempfile
import unittest
from pathlib import Path

from zapret_keenetic.converter import ConverterSettings, convert
from zapret_keenetic.gui import discover_profiles


class NativeProfileTest(unittest.TestCase):
    def test_native_order_template_scope_and_capture_ports(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "general.bat").write_text(
                'start "zapret" /min "%BIN%winws2.exe" --wf-tcp-out=80,443 '
                '--wf-udp-out=443 --template=h --hostlist-exclude-domains=except.example --new '
                '--name="Domain TLS" --filter-tcp=443 --import=h --payload=tls_client_hello '
                '--lua-desync=fake:blob=fake_default_tls:repeats=5 --out-range=-n4 '
                '--lua-desync=fake:blob=fake_default_tls:repeats=5\n', encoding="utf-8")
            self.assertEqual(discover_profiles(root), ["general.bat"])
            result = convert(ConverterSettings(root, "general.bat", root/"output", strict=True))
            self.assertEqual(result.tcp_ports, ["80", "443"])
            self.assertEqual(result.udp_ports, ["443"])
            text = result.config.read_text(encoding="utf-8")
            action = "--lua-desync=fake:blob=fake_default_tls:repeats=5"
            self.assertEqual(text.count(action), 2)
            self.assertLess(text.index(action), text.index("--out-range=-n4"))
            self.assertLess(text.index("--out-range=-n4"), text.rindex(action))
            self.assertIn("--hostlist-exclude-domains=except.example", text)
