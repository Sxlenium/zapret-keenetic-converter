"""Read the declarative parts of a Flowseal 2.0.0 profile without running BAT or Lua."""
import hashlib
import re
from pathlib import Path

from .compat import inline_lua
from .router_lists import RouterConfigError, _port_union

from .converter import (ConversionError, ConvertedProfile, Diagnostic, FILE_OPTIONS,
                        Option, PASS_OPTIONS, _profile_is_disabled_game)

# Only these release scripts are inlined into the router configuration.
HELPERS = {
    "quic-upgrade.lua": "e91df8c8d7b8c66042c7bde083445c5806c7a8f4cdd80c462cccbec431220797",
    "wssize-compensate.lua": "1cefc77c0f06897db9710e07035d15611ad66fdcc9b5b734b50750b2191e3acf",
    "wssize-retry.lua": "e7741078ea28d4100c0ccf1c2e308a740ceb2c35494001a810179f8a27926200",
}
WS_ACTIONS = {
    "disabled": [],
    "ws-disorder": ["multidisorder:pos=1,midsld-1:ip_id=zero"],
    "ws-disorder2": ["multidisorder:pos=1,sld+2,midsld+2,endhost-3:ip_id=zero"],
    "ws-fake": ["fake:blob=gz:tcp_seq=-10000:tcp_ack=-66000:ip_id=zero:repeats=5",
                "multidisorder:pos=1,midsld:ip_id=zero"],
}


def game_ranges(source: Path) -> dict[str, str]:
    flag = source / "utils" / "game_filter.enabled"
    ranges = {}
    if flag.is_file():
        for transport, value in re.findall(r"^(tcp|udp)=(.+)$", flag.read_text(encoding="utf-8-sig"), re.M | re.I):
            try:
                ports = _port_union(value.replace(" ", ""))
            except RouterConfigError as error:
                raise ConversionError(f"Некорректные порты в {flag}: {value}") from error
            ranges[f"gamefilter{transport.lower()}"] = ports.replace(":", "-")
    return ranges


def youtube_ws(source):
    flag = source / "utils" / "youtube_ws.enabled"
    if not flag.exists():
        return "ws-disorder"
    modes = re.findall(r"^mode=([a-z0-9-]+)$", flag.read_text(encoding="utf-8-sig").lower(), re.M)
    return modes[-1] if modes and modes[-1] in WS_ACTIONS else "disabled"


def ws_profile(mode):
    return [Option("name", "GooglevideoWS"), Option("filter-tcp", "443"),
            Option("hostlist-domains", "googlevideo.com"), Option("payload", "all"),
            Option("in-range", "-s1"), Option("lua-desync", "wssize_first_retry"),
            Option("lua-desync", "wssize_compensate"), Option("in-range", "x"),
            Option("lua-desync", "wssize:wsize=1:scale=1"), Option("payload", "tls_client_hello"),
            *(Option("lua-desync", action) for action in WS_ACTIONS[mode])]


def split_options(options):
    base, profiles, profile, templates = [], [], [], {}
    for item in [*options, Option("new", None)]:
        if item.name.startswith("wf-") or item.name in {"blob", "lua-init", "ipcache-hostname", "ipcache-lifetime"}:
            base.append(item)
        elif item.name == "import":
            if item.value not in templates:
                raise ConversionError(f"Неизвестный шаблон winws2: {item.value}")
            profile.extend(templates[item.value])
        elif item.name == "new":
            if profile and profile[0].name == "template":
                templates[profile[0].value] = profile[1:]
            elif profile:
                profiles.append(profile)
            profile = []
        else:
            profile.append(item)
    return base, profiles


class NativeProfile:
    def __init__(self, base, bundle):
        self.bundle = bundle
        self.base = []
        self.aliases = {}
        self.inline = {}
        settings = bundle.settings
        if settings.tls_fake_mode != "source":
            raise ConversionError("Для Flowseal 2.0 отключите эксперимент «TLS fake из живого ClientHello».")
        for item in base:
            value = item.value or ""
            if item.name in {"wf-tcp-out", "wf-udp-out"}:
                continue
            if item.name == "ws-mode":
                bundle.diagnostics.append(Diagnostic("info", "youtube-ws", f"YouTube WS: {value}"))
                if value != "disabled":
                    self.base.append("--ipcache-hostname=1")
                    for helper in ("wssize-compensate.lua", "wssize-retry.lua"):
                        self.helper(helper)
                    if value == "ws-fake":
                        self.inline["gz"] = "0x00000000"
            elif item.name == "blob" and re.fullmatch(r"\w+:0x(?:[\da-fA-F]{2})+", value):
                name, data = value.split(":")
                self.inline[name] = data
            elif item.name == "lua-init":
                if value == "zero256=string.rep(string.char(0),256)":
                    self.inline["zero256"] = "0x" + "00"*256
                    continue
                match = re.fullmatch(r'@"?%LUA%([\w-]+\.lua)"?', value, re.I)
                if not match:
                    raise ConversionError(f"Неподдерживаемый lua-init: {value}")
                name = match[1]
                if name == "blobs.lua":
                    table = (settings.source / "lua" / name).read_text(encoding="utf-8-sig")
                    self.aliases = dict(re.findall(r'^\s*(\w+)\s*=\s*"([\w.-]+\.bin)"\s*,', table, re.M))
                elif name not in ("zapret-lib.lua", "zapret-antidpi.lua"):
                    self.helper(name)
            elif item.name.startswith("ipcache-") and value.isdecimal():
                arg = f"--{item.name}={value}"
                if arg not in self.base:
                    self.base.append(arg)
            else:
                raise ConversionError(f"Неподдерживаемый параметр winws2: --{item.name}")

    def helper(self, name):
        if name not in HELPERS:
            raise ConversionError(f"Неизвестный вспомогательный Lua-файл: {name}")
        data = (self.bundle.settings.source / "lua" / name).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(data).hexdigest() != HELPERS[name]:
            raise ConversionError(f"{name} отличается от файла релиза Flowseal 2.0.0")
        self.base.append(inline_lua(data))

    def profile(self, options, number):
        if _profile_is_disabled_game(options):
            return None
        args = []
        for item in options:
            value = item.value or ""
            if item.name == "name":
                # Profile labels are optional and older nfqws2 builds lack --name.
                continue
            elif item.name in FILE_OPTIONS:
                value = self.bundle.copy_list(value, number, item.name)
            elif item.name == "lua-desync":
                def blob(match):
                    key, name = match.groups()
                    if name in self.inline:
                        return f":{key}={self.inline[name]}"
                    if name == "fake_default_tls":
                        return match[0]
                    if name not in self.aliases:
                        raise ConversionError(f"Неизвестный шаблон {name}")
                    path = self.bundle.settings.source / "bin" / self.aliases[name]
                    if not path.is_file():
                        raise ConversionError(f"Отсутствует шаблон Flowseal: {path}")
                    return f":{key}={self.bundle.blob(str(path), number, item.name)}"
                value = re.sub(r":(blob|seqovl_pattern|pattern)=([^:]+)", blob, value)
                limit = self.bundle.settings.fake_repeats_limit
                if limit and value.startswith("fake:"):
                    value = re.sub(r":repeats=(\d+)(?=:|$)", lambda m: f":repeats={min(limit,int(m[1]))}", value)
            elif item.name not in PASS_OPTIONS | {"payload", "in-range", "out-range"}:
                raise ConversionError(f"Неизвестный параметр профиля winws2: --{item.name}")
            if not re.fullmatch(r"[a-zA-Z0-9/.,:=_+@-]+", value):
                raise ConversionError(f"Неподдерживаемое значение --{item.name}: {value}")
            args.append(f"--{item.name}={value}")
        return ConvertedProfile(number, args)
