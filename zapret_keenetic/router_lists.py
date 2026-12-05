"""Reuse router-managed scopes without executing an imported shell config."""
from __future__ import annotations

import re
import hashlib
from dataclasses import dataclass
from pathlib import PurePosixPath

from .hybrid import HybridConfigError, _assignment, _config_value, _replace


class RouterConfigError(ValueError):
    pass


@dataclass
class RouterConfigResult:
    config: str
    notes: list[str]


FILE_FILTERS = {"hostlist", "hostlist-exclude", "ipset", "ipset-exclude"}


def config_digest(config: str) -> str:
    normalized = config.lstrip("\ufeff").replace("\r\n", "\n").rstrip("\n")
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _has(config: str, name: str) -> bool:
    return re.search(rf"(?m)^{re.escape(name)}=", config) is not None


def _value(config: str, name: str, default: str = "") -> str:
    return _assignment(config, name).value if _has(config, name) else default


def _set(config: str, name: str, args: list[str]) -> str:
    if _has(config, name):
        return _replace(config, name, args)
    return config.rstrip() + f"\n{name}={_config_value(args)}\n"


def _tokens(text: str) -> list[str]:
    # The init script expands an argument variable without eval: quotes inside
    # an argument are literal Lua data, not another layer of shell quoting.
    return [arg for line in text.splitlines() if not line.lstrip().startswith("#") for arg in line.split()]


def _name(arg: str) -> str:
    return arg.split("=", 1)[0].removeprefix("--")


def _strip_lists(profile: list[str]) -> list[str]:
    return [arg for arg in profile if _name(arg) not in FILE_FILTERS]


def _file_values(profile: list[str], key: str) -> list[str]:
    return [arg.split("=", 1)[1] for arg in profile if arg.startswith(f"--{key}=")]


def _stem(path: str) -> str:
    return PurePosixPath(path).stem.lower()


def _profiles(config: str) -> list[list[str]]:
    args = _tokens(_value(config, "NFQWS_ARGS_CUSTOM")) + ["--new"] + _tokens(_value(config, "NFQWS_ARGS"))
    result: list[list[str]] = []
    for arg in args:
        if arg == "--new":
            if result and not result[-1]:
                continue
            result.append([])
        else:
            if not result:
                result.append([])
            result[-1].append(arg)
    return [profile for profile in result if profile]


def _expanded(config: str, name: str, seen: frozenset[str] = frozenset()) -> str:
    if name in seen:
        raise RouterConfigError(f"Циклическая ссылка в параметре {name}")
    value = _value(config, name)
    def substitute(match: re.Match[str]) -> str:
        variable = match.group(1) or match.group(2)
        if not variable.startswith("MODE_"):
            raise RouterConfigError(f"Не удалось безопасно разобрать переменную {variable}")
        return _expanded(config, variable, seen | {name})
    return re.sub(r"\$\{([A-Za-z_][A-Za-z_0-9]*)\}|\$([A-Za-z_][A-Za-z_0-9]*)", substitute, value)


def router_list_paths(config: str) -> set[str]:
    names = ("NFQWS_EXTRA_ARGS", "NFQWS_ARGS_IPSET", "NFQWS_ARGS", "NFQWS_ARGS_QUIC", "NFQWS_ARGS_UDP", "NFQWS_ARGS_CUSTOM")
    result: set[str] = set()
    for name in names:
        for arg in _tokens(_expanded(config, name)):
            if _name(arg) in FILE_FILTERS | {"hostlist-auto"} and "=" in arg:
                result.add(arg.split("=", 1)[1])
    return result


def _port_union(*values: str) -> str:
    spans: list[tuple[int, int]] = []
    for value in values:
        for part in value.split(","):
            if not part.strip():
                continue
            match = re.fullmatch(r"\s*(\d+)(?:[:-](\d+))?\s*", part)
            if not match:
                raise RouterConfigError(f"Не удалось разобрать порт {part}")
            start, end = int(match[1]), int(match[2] or match[1])
            if not 0 <= start <= end <= 65535:
                raise RouterConfigError(f"Некорректный диапазон портов {part}")
            spans.append((start, end))
    merged: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return ",".join(str(a) if a == b else f"{a}:{b}" for a, b in merged)


def build_router_config(current: str, converted: str, *, template: str | None = None) -> RouterConfigResult:
    notes: list[str] = []
    try:
        result = current.lstrip("\ufeff")
        # Configs made by 0.4.0 removed MODE_*. Restore the package's definitions
        # verbatim so shell references expand once when the init script sources it.
        defaults = '''MODE_LIST="--hostlist=/opt/etc/nfqws2/lists/user.list"
MODE_ALL="--hostlist-exclude=/opt/etc/nfqws2/lists/exclude.list"
MODE_AUTO="$MODE_LIST --hostlist-auto=/opt/etc/nfqws2/lists/auto.list --hostlist-auto-debug=/opt/var/log/nfqws2.log $MODE_ALL"
NFQWS_EXTRA_ARGS="$MODE_AUTO"
NFQWS_ARGS_IPSET="--ipset=/opt/etc/nfqws2/lists/ipset.list --ipset-exclude=/opt/etc/nfqws2/lists/ipset_exclude.list"
NFQWS_ARGS_UDP=""
'''
        restored = not _has(result, "MODE_LIST") and not _has(result, "MODE_AUTO")
        fallback = template or defaults
        mode_definitions: list[str] = []
        for key in ("MODE_LIST", "MODE_ALL", "MODE_AUTO", "NFQWS_EXTRA_ARGS", "NFQWS_ARGS_IPSET", "NFQWS_ARGS_UDP"):
            if key.startswith("MODE_") and (restored or not _has(result, key)):
                source = result if _has(result, key) else fallback if _has(fallback, key) else defaults
                assignment = _assignment(source, key)
                mode_definitions.append(source[assignment.start:assignment.end])
                if _has(result, key):
                    previous = _assignment(result, key)
                    result = result[:previous.start] + result[previous.end:]
                continue
            if not _has(result, key) or (restored and key in {"NFQWS_EXTRA_ARGS", "NFQWS_ARGS_IPSET"}):
                source = fallback if _has(fallback, key) else defaults
                assignment = _assignment(source, key)
                raw = source[assignment.start:assignment.end]
                if _has(result, key):
                    previous = _assignment(result, key)
                    result = result[:previous.start] + raw + result[previous.end:]
                else:
                    result = result.rstrip() + "\n" + raw + "\n"
        if mode_definitions:
            before = _assignment(result, "NFQWS_EXTRA_ARGS").start
            result = result[:before] + "\n".join(mode_definitions) + "\n" + result[before:]
        if restored:
            notes.append("Восстановлены режимы списков nfqws2 и MODE_AUTO, отсутствовавшие в прежнем конфиге.")

        profiles = _profiles(converted)
        def general(profile: list[str]) -> bool:
            paths = _file_values(profile, "hostlist")
            return (not paths or any(_stem(path) == "list-general" for path in paths)) and not any(
                arg.startswith(("--hostlist-domains=", "--ipset=")) for arg in profile)
        tcp = [p for p in profiles if general(p) and any(a.startswith("--filter-tcp=") for a in p)]
        quic = [p for p in profiles if general(p) and (
            "--filter-udp=443" in p or any(a.startswith("--filter-l7=") and "quic" in a.split("=", 1)[1].split(",") for a in p))]
        if len(tcp) != 1 or len(quic) > 1:
            raise RouterConfigError("Неоднозначная общая TCP/QUIC-стратегия: используйте точный режим для этого BAT")

        # Namespace conflicting declarations, including every use in Lua args.
        base = _tokens(_value(result, "NFQWS_BASE_ARGS"))
        declarations = {a.split(":", 1)[0]: a for a in base if a.startswith("--blob=")}
        additions = _tokens(_value(converted, "NFQWS_BASE_ARGS"))
        source_names = {a.split(":", 1)[0] for a in additions if a.startswith("--blob=")}
        for arg in additions:
            if arg.startswith("--blob="):
                key, data = arg.split(":", 1)
                new_key = key
                if key in declarations and declarations[key] != arg:
                    stem = key.split("=", 1)[1]
                    new_name = f"zk_flowseal_{stem}"
                    while f"--blob={new_name}" in declarations or f"--blob={new_name}" in source_names:
                        new_name += "_"
                    new_key = f"--blob={new_name}"
                    pattern = rf"(:((?:blob|seqovl_pattern|pattern)=)){re.escape(stem)}(?=:|$)"
                    def rename(profile: list[str]) -> list[str]:
                        return [re.sub(pattern, lambda m: m[1] + new_name, a) for a in profile]
                    profiles = [rename(p) for p in profiles]
                    tcp = [rename(p) for p in tcp]
                    quic = [rename(p) for p in quic]
                declaration = new_key + ":" + data
                if declaration not in base:
                    base.append(declaration)
                    declarations[new_key] = declaration
            elif arg not in base and arg.startswith(("--lua-init=", "--ipcache-hostname=", "--ipcache-lifetime=")):
                base.append(arg)
        auto_init = "--lua-init=@/opt/etc/nfqws2/lua/zapret-auto.lua"
        if auto_init not in base and "--hostlist-auto=" in _expanded(result, "NFQWS_EXTRA_ARGS"):
            base.append(auto_init)

        referenced = {_stem(path): path
            for name in ("NFQWS_EXTRA_ARGS", "NFQWS_ARGS", "NFQWS_ARGS_QUIC", "NFQWS_ARGS_CUSTOM")
            for path in _file_values(_tokens(_expanded(result, name)), "hostlist")}
        ip_scope = _tokens(_expanded(result, "NFQWS_ARGS_IPSET"))
        excludes = [a for a in _tokens(_expanded(result, "MODE_ALL")) if _name(a) in {"hostlist-exclude", "hostlist-exclude-domains"}]
        custom: list[list[str]] = []
        for profile in profiles:
            if profile in tcp or profile in quic:
                continue
            clean = _strip_lists(profile)
            if _file_values(profile, "ipset"):
                if not any(a.startswith(("--ipset=", "--ipset-ip=")) for a in ip_scope):
                    notes.append("IP-профиль (в том числе игровой) пропущен: на роутере нет положительного IP-списка.")
                    continue
                clean = clean + ip_scope + excludes
            elif _file_values(profile, "hostlist"):
                paths = _file_values(profile, "hostlist")
                if not all(_stem(path) in referenced for path in paths):
                    if all(_stem(path) == "list-google" for path in paths):
                        notes.append("Отдельный список Google отсутствует на роутере; Google использует общую стратегию и списки роутера.")
                        continue
                    raise RouterConfigError("У специального профиля нет соответствующего списка на роутере")
                clean += [f"--hostlist={referenced[_stem(path)]}" for path in paths] + excludes
            else:
                clean += excludes
            custom.append(clean)
        custom_args: list[str] = []
        for profile in custom:
            if custom_args:
                custom_args.append("--new")
            custom_args.extend(profile)
        result = _set(result, "NFQWS_BASE_ARGS", base)
        result = _set(result, "NFQWS_ARGS", _strip_lists(tcp[0]))
        result = _set(result, "NFQWS_ARGS_QUIC", _strip_lists(quic[0]) if quic else [])
        result = _set(result, "NFQWS_ARGS_CUSTOM", custom_args)
        for transport in ("TCP", "UDP"):
            value = _port_union(_value(current, f"{transport}_PORTS"), _value(converted, f"{transport}_PORTS"))
            result = _set(result, f"{transport}_PORTS", [value] if value else [])
        notes.insert(0, "Сохранены списки, режим обработки, автообнаружение и настройки подключения роутера; Windows-списки не загружаются.")
        return RouterConfigResult(result, list(dict.fromkeys(notes)))
    except (HybridConfigError, ValueError) as error:
        if isinstance(error, RouterConfigError):
            raise
        raise RouterConfigError(f"Не удалось разобрать конфигурацию: {error}") from error
