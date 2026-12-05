"""Presentation of the router and bundle configuration comparison."""
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from .deployer import config_diff


def _profile(config):
    match = re.search(r"(?im)^[ \t]*#[ \t]*Source profile:[ \t]*([^\r\n]+)", config)
    if match:
        return re.split(r"[/\\]", match[1].strip())[-1]
    return ""


@dataclass(frozen=True)
class Comparison:
    router_profile: str
    package_profile: str
    summary: tuple[str, ...]
    diff: str
    matches: bool


_LABELS = {
    "ISP_INTERFACE": "Сетевой интерфейс", "TCP_PORTS": "Порты TCP", "UDP_PORTS": "Порты UDP",
    "--ipcache-hostname": "Запоминание имён сайтов", "--lua-init": "Команды при запуске",
}


def _settings(config):
    """Read the converter's line-oriented format as text, without evaluating it."""
    records = defaultdict(list)
    order = defaultdict(list)
    section = quote = ""
    for raw in config.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        assignment = re.match(r"^(\w+)=(.*)$", line) if not quote else None
        key = ""
        if assignment:
            section, line = assignment.groups()
            key = section
            if line.startswith(('"', "'")):
                quote, line = line[0], line[1:]
        closes = bool(quote and line.endswith(quote) and not line.endswith("\\" + quote))
        if closes:
            line = line[:-1]
        if line.startswith("--"):
            key, _, value = line.partition("=")
            if key == "--blob" and ":" in value:
                name, value = value.split(":", 1)
                key = "Шаблон " + name
        else:
            value = line
            key = key or "Строки конфигурации"
        records[section, key].append(value)
        order[section].append((key, value))
        if closes or not quote:
            quote = section = ""
    return records, order


def _describe(key, value):
    if key.startswith("Шаблон "):
        if re.fullmatch(r"0x(?:[\da-fA-F]{2})+", value):
            size = (len(value) - 2) // 2
            unit = "байта" if size % 10 in (2, 3, 4) and size % 100 not in (12, 13, 14) else "байт"
            return f"{size} {unit}"
        return "внешний файл или данные"
    if key == "--lua-init":
        return value[1:].rsplit("/", 1)[-1] if value.startswith("@") else "встроенная команда"
    if key == "--ipcache-hostname" and value in ("0", "1"):
        return "включено" if value == "1" else "выключено"
    return value if len(value) <= 64 else value[:61] + "…"


def _values(key, counts):
    labels = Counter()
    for value, count in counts.items():
        labels[_describe(key, value) or "без значения"] += count
    return ", ".join(label if n == 1 else f"{label} × {n}" for label, n in labels.items())


def compare_configs(current, proposed, package="", tofile="После установки"):
    diff = config_diff(current, proposed, tofile=tofile, compact=False)
    matches = current.splitlines() == proposed.splitlines()
    old, old_order = _settings(current)
    new, new_order = _settings(proposed)
    groups = {"Добавлено": [], "Убрано": [], "Изменено": []}
    for section, key in dict.fromkeys((*new, *old)):
        before, after = Counter(old[section, key]), Counter(new[section, key])
        removed, added = before - after, after - before
        if not (removed or added):
            continue
        label = _LABELS.get(key, key)
        if section and key.startswith("--") and key not in _LABELS:
            label += f" ({section})"
        if removed and added:
            left, right = _values(key, removed), _values(key, added)
            change = f"{left} → {right}" if left != right else f"другое содержимое ({right})"
            groups["Изменено"].append(f"{label} — {change}")
        elif added:
            groups["Добавлено"].append(f"{label} — {_values(key, added)}")
        else:
            groups["Убрано"].append(f"{label} — {_values(key, removed)}")
    for section in old_order:
        if section not in new_order:
            continue
        a, b = old_order[section], new_order[section]
        if a != b and Counter(a) == Counter(b):
            groups["Изменено"].append("Порядок параметров" + (f" в {section}" if section else ""))
    summary = []
    for title, items in groups.items():
        if items:
            summary.extend((title, *("• " + item for item in items)))
    if not summary:
        summary.append("Конфигурации совпадают построчно." if matches else
                       "Значения параметров совпадают. Различается запись конфигурации.")
    return Comparison(_profile(current), package or _profile(proposed), tuple(summary), diff, matches)


