from __future__ import annotations

import unittest
import tempfile
import json
import shutil
import subprocess
from pathlib import Path

from zapret_keenetic.converter import ConversionError, ConverterSettings, convert
from zapret_keenetic.cli import build_parser
from lupa import LuaRuntime
import tests.test_compatibility as compatibility_fixtures
from zapret_keenetic.hybrid import _assignment, _config_value
from zapret_keenetic.router_lists import RouterConfigError, build_router_config


ROUTER_CONFIG = '''ISP_INTERFACE="ppp0"
NFQWS_BASE_ARGS="--lua-init=@/opt/etc/nfqws2/lua/zapret-lib.lua
                 --lua-init=@/opt/etc/nfqws2/lua/zapret-antidpi.lua
                 --lua-init=@/opt/etc/nfqws2/lua/zapret-auto.lua
                 --blob=tls:0x1111"
NFQWS_ARGS="--filter-tcp=80,443 --lua-desync=old_tcp"
NFQWS_ARGS_QUIC="--filter-udp=443 --lua-desync=old_quic"
NFQWS_ARGS_UDP="--filter-udp=3478-3481 --lua-desync=old_udp"
MODE_LIST="--hostlist=/opt/etc/nfqws2/lists/user.list"
MODE_ALL="--hostlist-exclude=/opt/etc/nfqws2/lists/exclude.list"
MODE_AUTO="$MODE_LIST --hostlist-auto=/opt/etc/nfqws2/lists/auto.list --hostlist-auto-debug=/opt/var/log/nfqws2.log $MODE_ALL"
NFQWS_EXTRA_ARGS="$MODE_AUTO"
NFQWS_ARGS_IPSET="--ipset=/opt/etc/nfqws2/lists/ipset.list --ipset-exclude=/opt/etc/nfqws2/lists/ipset_exclude.list"
NFQWS_ARGS_CUSTOM=""
TCP_PORTS=80,443
UDP_PORTS=443,590:600,3478:3481
POLICY_NAME="my-policy"
POLICY_EXCLUDE=1
IPV6_ENABLED=1
NFQUEUE_NUM=321
'''


def source_config() -> str:
    profiles = [
        ["--filter-udp=443", "--hostlist=/opt/etc/nfqws2/lists/list-general.list",
         "--payload=quic_initial", "--lua-desync=fake:blob=0xabcdef:repeats=11"],
        ["--filter-udp=19294-19344,50000-50100", "--filter-l7=discord,stun",
         "--payload=stun", "--lua-desync=fake:blob=0xdddd"],
        ["--filter-tcp=2053,8443", "--hostlist-domains=discord.media",
         "--payload=tls_client_hello", "--lua-desync=fake:blob=0xeeee"],
        ["--filter-tcp=443", "--hostlist=/opt/etc/nfqws2/lists/list-google.list",
         "--payload=tls_client_hello", "--lua-desync=fake:blob=0x676f6f676c65"],
        ["--filter-tcp=80,443", "--hostlist=/opt/etc/nfqws2/lists/list-general.list",
         "--hostlist=/opt/etc/nfqws2/lists/list-general-user.list",
         "--hostlist-exclude=/opt/etc/nfqws2/lists/list-exclude.list",
         "--payload=tls_client_hello", "--lua-desync=fake:blob=tls:repeats=8"],
        ["--filter-tcp=80,443,8443", "--ipset=/opt/etc/nfqws2/lists/ipset-all.list",
         "--payload=tls_client_hello", "--lua-desync=fake:blob=tls:repeats=8"],
        ["--filter-tcp=1024-65535", "--ipset=/opt/etc/nfqws2/lists/ipset-all.list",
         "--payload=all", "--lua-desync=fake:blob=0xaaaa"],
        ["--filter-udp=1024-65535", "--ipset=/opt/etc/nfqws2/lists/ipset-all.list",
         "--payload=unknown", "--lua-desync=fake:blob=0xbbbb"],
    ]
    custom = []
    for profile in profiles[:-1]:
        if custom:
            custom.append("--new")
        custom.extend(profile)
    return ('NFQWS_BASE_ARGS="--lua-init=@/opt/etc/nfqws2/lua/zapret-lib.lua\n'
            '                 --blob=tls:0x2222"\n'
            f'NFQWS_ARGS_CUSTOM={_config_value(custom)}\n'
            f'NFQWS_ARGS={_config_value(profiles[-1])}\n'
            'TCP_PORTS=80,443,2053,8443,1024:65535\n'
            'UDP_PORTS=443,19294:19344,50000:50100,1024:65535\n')


class RouterListsTest(unittest.TestCase):
    def test_keeps_router_modes_and_scope_but_replaces_tcp_quic_strategy(self):
        result = build_router_config(ROUTER_CONFIG, source_config())
        for name in ("MODE_LIST", "MODE_ALL", "MODE_AUTO", "NFQWS_EXTRA_ARGS", "NFQWS_ARGS_IPSET",
                     "ISP_INTERFACE", "POLICY_NAME", "POLICY_EXCLUDE", "NFQUEUE_NUM", "NFQWS_ARGS_UDP"):
            self.assertEqual(_assignment(result.config, name).value, _assignment(ROUTER_CONFIG, name).value)
        tcp = _assignment(result.config, "NFQWS_ARGS").value
        self.assertIn("repeats=8", tcp)
        self.assertNotIn("--hostlist=", tcp)
        self.assertNotIn("old_tcp", result.config)
        self.assertNotIn("old_quic", result.config)
        self.assertIn("repeats=11", _assignment(result.config, "NFQWS_ARGS_QUIC").value)
        self.assertNotIn("list-general", result.config)
        self.assertNotIn("ipset-all", result.config)

    def test_discord_and_games_remain_scoped_by_router_ip_lists(self):
        result = build_router_config(ROUTER_CONFIG, source_config())
        custom = _assignment(result.config, "NFQWS_ARGS_CUSTOM").value
        self.assertIn("--hostlist-domains=discord.media", custom)
        self.assertIn("--filter-l7=discord,stun", custom)
        self.assertIn("--filter-tcp=1024-65535", custom)
        self.assertIn("--filter-udp=1024-65535", custom)
        self.assertIn("--ipset=/opt/etc/nfqws2/lists/ipset.list", custom)
        self.assertIn("590:600", _assignment(result.config, "UDP_PORTS").value)

    def test_google_without_router_specific_list_uses_general_strategy_with_note(self):
        result = build_router_config(ROUTER_CONFIG, source_config())
        self.assertNotIn("0x676f6f676c65", result.config)
        self.assertTrue(any("Google" in note for note in result.notes))

    def test_google_specific_list_already_referenced_on_router_is_kept(self):
        router = ROUTER_CONFIG.replace('NFQWS_ARGS_CUSTOM=""',
            'NFQWS_ARGS_CUSTOM="--filter-tcp=443 --hostlist=/opt/etc/nfqws2/lists/list-google.list --lua-desync=old"')
        result = build_router_config(router, source_config())
        self.assertIn("--hostlist=/opt/etc/nfqws2/lists/list-google.list", result.config)
        self.assertIn("0x676f6f676c65", result.config)

    def test_google_exclusion_file_is_not_reused_as_positive_google_list(self):
        router = ROUTER_CONFIG.replace("--hostlist-exclude=/opt/etc/nfqws2/lists/exclude.list",
                                      "--hostlist-exclude=/opt/etc/nfqws2/lists/list-google.list")
        result = build_router_config(router, source_config())
        self.assertNotIn("0x676f6f676c65", result.config)

    def test_no_positive_router_ip_list_does_not_broaden_game_rules(self):
        router = ROUTER_CONFIG.replace('--ipset=/opt/etc/nfqws2/lists/ipset.list ', '')
        result = build_router_config(router, source_config())
        custom = _assignment(result.config, "NFQWS_ARGS_CUSTOM").value
        self.assertNotIn("0xaaaa", custom)
        self.assertNotIn("0xbbbb", custom)
        self.assertTrue(any("IP" in note for note in result.notes))

    def test_explicit_list_only_mode_stays_list_only(self):
        router = ROUTER_CONFIG.replace('NFQWS_EXTRA_ARGS="$MODE_AUTO"', 'NFQWS_EXTRA_ARGS="$MODE_LIST"')
        result = build_router_config(router, source_config())
        self.assertEqual(_assignment(result.config, "NFQWS_EXTRA_ARGS").value, "$MODE_LIST")

    def test_old_generated_config_restores_modes_from_package_template(self):
        old = source_config() + '\nISP_INTERFACE="ppp0"\nPOLICY_NAME="my-policy"\n'
        result = build_router_config(old, source_config(), template=ROUTER_CONFIG)
        self.assertEqual(_assignment(result.config, "NFQWS_EXTRA_ARGS").value, "$MODE_AUTO")
        self.assertIn("/lists/auto.list", result.config)
        self.assertTrue(result.notes)

    def test_blob_collision_renames_only_flowseal_reference(self):
        result = build_router_config(ROUTER_CONFIG, source_config())
        base = _assignment(result.config, "NFQWS_BASE_ARGS").value
        self.assertIn("--blob=tls:0x1111", base)
        self.assertIn("--blob=zk_flowseal_tls:0x2222", base)
        self.assertIn("blob=zk_flowseal_tls:repeats=8", _assignment(result.config, "NFQWS_ARGS").value)

    def test_blob_rename_does_not_change_l7_protocol_filter(self):
        converted = source_config().replace("--filter-tcp=80,443\n", "--filter-tcp=80,443\n--filter-l7=tls\n")
        result = build_router_config(ROUTER_CONFIG, converted)
        self.assertIn("--filter-l7=tls", _assignment(result.config, "NFQWS_ARGS").value)
        self.assertNotIn("--filter-l7=zk_flowseal_tls", result.config)

    def test_blob_collision_avoids_other_source_blob_names(self):
        converted = source_config().replace('--blob=tls:0x2222', '--blob=tls:0x2222\n--blob=zk_flowseal_tls:0x3333')
        converted = converted.replace('--lua-desync=fake:blob=tls:repeats=8',
            '--lua-desync=fake:blob=tls:repeats=8\n--lua-desync=fake:blob=zk_flowseal_tls:repeats=3')
        result = build_router_config(ROUTER_CONFIG, converted)
        tcp = _assignment(result.config, "NFQWS_ARGS").value
        base = _assignment(result.config, "NFQWS_BASE_ARGS").value
        self.assertIn("--blob=zk_flowseal_tls:0x3333", base)
        self.assertIn("--blob=zk_flowseal_tls_:0x2222", base)
        self.assertIn("blob=zk_flowseal_tls_:repeats=8", tcp)
        self.assertIn("blob=zk_flowseal_tls:repeats=3", tcp)

    def test_auto_mode_expands_to_actual_list_paths_in_shell(self):
        shell = shutil.which("sh")
        if not shell and shutil.which("git"):
            candidate = Path(shutil.which("git")).resolve().parents[1] / "usr/bin/sh.exe"
            if candidate.is_file():
                shell = str(candidate)
        if not shell:
            self.skipTest("POSIX shell required")
        legacy = (source_config() + '\nISP_INTERFACE="ppp0"\nNFQWS_EXTRA_ARGS=""\n'
                  'NFQWS_ARGS_IPSET=""\nNFQWS_ARGS_UDP=""\n')
        for current, template in ((ROUTER_CONFIG, None), (legacy, ROUTER_CONFIG), (legacy, None)):
            with self.subTest(legacy=current == legacy, template=template is not None):
                result = build_router_config(current, source_config(), template=template)
                with tempfile.TemporaryDirectory() as temp:
                    config = Path(temp) / "nfqws2.conf"
                    config.write_text(result.config, encoding="utf-8")
                    expanded = subprocess.run([shell, "-c", '. "$1"; printf "%s" "$NFQWS_EXTRA_ARGS"',
                        "sh", config.as_posix()], capture_output=True, check=True).stdout.decode()
                self.assertIn("--hostlist-auto=/opt/etc/nfqws2/lists/auto.list", expanded)
                self.assertIn("--hostlist=/opt/etc/nfqws2/lists/user.list", expanded)
                self.assertNotIn("$MODE", expanded)

    def test_alt13_initializer_survives_router_merge_and_shell_expansion(self):
        shell = shutil.which("sh")
        if not shell and shutil.which("git"):
            candidate = Path(shutil.which("git")).resolve().parents[1] / "usr/bin/sh.exe"
            if candidate.is_file():
                shell = str(candidate)
        if not shell:
            self.skipTest("POSIX shell required")
        fixture = compatibility_fixtures.CompatibilityTest()
        self.addCleanup(fixture.doCleanups)
        converted, native = fixture.alt13()
        for source in (native, (converted.output / "web-import/nfqws2.conf").read_text(encoding="utf-8")):
            result = build_router_config(ROUTER_CONFIG, source)
            with tempfile.TemporaryDirectory() as temp:
                config = Path(temp) / "nfqws2.conf"
                config.write_text(result.config, encoding="utf-8")
                argv = subprocess.run([shell, "-c", '. "$1"; printf "%s\\0" $NFQWS_BASE_ARGS',
                    "sh", config.as_posix()], capture_output=True, check=True).stdout.decode().split("\0")
            initializer = next(a for a in argv if a.startswith("--lua-init=") and not a.startswith("--lua-init=@"))
            lua = LuaRuntime()
            lua.execute(initializer[len("--lua-init="):])
            self.assertEqual(lua.eval("type(zk_hostfakesplit_alt1)"), "function")

    def test_ambiguous_general_profiles_are_rejected(self):
        converted = source_config().replace(
            '--hostlist=/opt/etc/nfqws2/lists/list-google.list',
            '--hostlist=/opt/etc/nfqws2/lists/list-general.list',
        )
        with self.assertRaisesRegex(RouterConfigError, "TCP"):
            build_router_config(ROUTER_CONFIG, converted)


class RouterBundleTest(unittest.TestCase):
    def test_cli_accepts_offline_router_config(self):
        args = build_parser().parse_args(["source", "test.bat", "-o", "out", "--list-mode", "router",
                                          "--router-config", "saved.conf"])
        self.assertEqual(args.list_mode, "router")
        self.assertEqual(args.router_config, Path("saved.conf"))

    def test_offline_bundle_uses_router_lists_without_copying_windows_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "flowseal"
            source.mkdir()
            (source / "test.bat").write_text(
                'winws.exe --filter-udp=443 --hostlist="%LISTS%list-general.txt" '
                '--dpi-desync=fake --dpi-desync-fake-quic=0x1234 --new '
                '--filter-tcp=80,443 --hostlist="%LISTS%list-general.txt" --dpi-desync=fake',
                encoding="utf-8",
            )
            snapshot = root / "nfqws2.conf"
            snapshot.write_text(ROUTER_CONFIG, encoding="utf-8")
            result = convert(ConverterSettings(source, "test.bat", root / "out",
                list_mode="router", router_config=snapshot, strict=True))
            text = result.config.read_text(encoding="utf-8")
            self.assertIn("MODE_AUTO=", text)
            self.assertEqual(_assignment(text, "ISP_INTERFACE").value, "ppp0")
            self.assertIn("WAN-интерфейс: `ppp0`", result.report.read_text(encoding="utf-8"))
            self.assertFalse(any((result.output / "web-import/lists").iterdir()))
            self.assertFalse(any((result.output / "lists").glob("*")))
            self.assertNotIn("list-general", text)
            metadata = json.loads((result.output / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(metadata["list_mode"], "router")
            self.assertEqual(len(metadata["router_config_sha256"]), 64)
            self.assertNotIn(ROUTER_CONFIG, str(metadata))

    def test_router_mode_requires_config_before_creating_output(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaisesRegex(ConversionError, "конфиг"):
                convert(ConverterSettings(root, "test.bat", root / "out", list_mode="router"))
            self.assertFalse((root / "out").exists())


if __name__ == "__main__":
    unittest.main()
