from __future__ import annotations

import difflib
import hashlib
import http.client
import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Callable, Protocol

from .hybrid import HybridConfigError, build_hybrid_keenetic_config
from .router_lists import RouterConfigError, config_digest, router_list_paths


class DeploymentError(RuntimeError):
    """A bundle could not be installed or verified safely."""


@dataclass(frozen=True)
class DeploymentSettings:
    bundle: Path
    router_url: str = "http://192.168.1.1:90/"
    username: str = "root"
    password: str = ""
    mode: str = "hybrid"
    backup_root: Path | None = None
    timeout: float = 60.0
    check_services: bool = False
    list_mode: str = "source"


@dataclass(frozen=True)
class ConnectivityCheck:
    url: str
    ok: bool
    status: int | None = None
    error: str | None = None


@dataclass
class DeploymentResult:
    backup: Path
    installed_config: Path
    mode: str
    files_uploaded: list[str]
    service_version: str | None
    restart_output: list[str] = field(default_factory=list)
    connectivity: list[ConnectivityCheck] = field(default_factory=list)
    list_mode: str = "source"


ProgressCallback = Callable[[str], None]


class ApiLike(Protocol):
    def login(self, username: str, password: str) -> None: ...

    def call(self, command: str, **fields: str) -> dict[str, object]: ...

    def read(self, filename: str) -> str: ...

    def save(self, filename: str, content: str) -> None: ...


def normalize_router_url(url: str) -> str:
    value = url.strip()
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise DeploymentError("Адрес роутера должен начинаться с http:// или https://")
    path = parsed.path or "/"
    if path.endswith("/"):
        path += "index.php"
    elif not path.lower().endswith(".php"):
        path += "/index.php"
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, path, parsed.query, ""))


class RouterApi:
    def __init__(self, endpoint: str, timeout: float = 60.0) -> None:
        self.endpoint = normalize_router_url(endpoint)
        self.timeout = timeout
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))

    def call(self, command: str, **fields: str) -> dict[str, object]:
        body = urllib.parse.urlencode({"cmd": command, **fields}).encode("utf-8")
        request = urllib.request.Request(self.endpoint, data=body)
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8", errors="replace")
        except (OSError, urllib.error.URLError) as error:
            raise DeploymentError(f"Роутер недоступен: {error}") from error
        try:
            result = json.loads(raw)
        except json.JSONDecodeError as error:
            raise DeploymentError(f"Некорректный ответ Web API для команды {command}: {raw[:200]}") from error
        if not isinstance(result, dict) or result.get("status") != 0:
            raise DeploymentError(f"Команда Web API {command} завершилась ошибкой: {result}")
        return result

    def login(self, username: str, password: str) -> None:
        self.call("login", user=username, password=password)

    def read(self, filename: str) -> str:
        result = self.call("filecontent", filename=filename)
        content = result.get("content")
        if not isinstance(content, str):
            raise DeploymentError(f"Web API не вернул содержимое {filename}")
        return content

    def save(self, filename: str, content: str) -> None:
        # PHP empty() rejects an empty form value. A newline is an equivalent
        # empty list for nfqws2 and remains editable in the web interface.
        self.call("filesave", filename=filename, content=content if content else "\n")


def _emit(callback: ProgressCallback | None, message: str) -> None:
    if callback:
        callback(message)


def _file_names(api: ApiLike, file_type: str) -> set[str]:
    result = api.call("filenames", type=file_type)
    files = result.get("files")
    if not isinstance(files, list) or not all(isinstance(item, str) for item in files):
        raise DeploymentError(f"Web API не вернул список файлов типа {file_type}")
    return set(files)


def _same_text(left: str, right: str) -> bool:
    return left.replace("\r\n", "\n").rstrip("\n") == right.replace("\r\n", "\n").rstrip("\n")


def _unique_backup(root: Path) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = root / f"router-backup-{stamp}"
    suffix = 2
    while candidate.exists():
        candidate = root / f"router-backup-{stamp}-{suffix}"
        suffix += 1
    candidate.mkdir(parents=True, exist_ok=False)
    return candidate


def _connectivity_checks(timeout: float) -> list[ConnectivityCheck]:
    urls = (
        "https://www.youtube.com/",
        "https://discord.com/api/v10/gateway",
    )
    try:
        context = ssl.create_default_context()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context))
    except OSError as error:
        return [ConnectivityCheck(url, False, error=str(error)) for url in urls]
    checks: list[ConnectivityCheck] = []
    for url in urls:
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with opener.open(request, timeout=min(timeout, 10.0)) as response:
                sample = response.read(32768)
                ok = bool(sample) and 200 <= response.status < 300
                if "youtube.com" in url:
                    ok = ok and b"youtube" in sample.lower() and sample.lstrip().startswith(b"<")
                if "discord.com" in url:
                    data = json.loads(sample)
                    ok = ok and isinstance(data, dict) and str(data.get("url", "")).startswith("wss://")
                checks.append(ConnectivityCheck(url, ok, response.status, None if ok else "Неожиданный ответ сервиса"))
        except urllib.error.HTTPError as error:
            checks.append(ConnectivityCheck(url, False, error.code, f"HTTP {error.code}"))
        except (OSError, ValueError, EOFError, http.client.HTTPException) as error:
            checks.append(ConnectivityCheck(url, False, error=str(error)))
    return checks


def read_router_snapshot(settings: DeploymentSettings, *, api: ApiLike | None = None) -> tuple[str, str | None]:
    """Read a conversion snapshot; never run commands from its shell contents."""
    client = api or RouterApi(settings.router_url, settings.timeout)
    client.login(settings.username.strip(), settings.password)
    names = _file_names(client, "conf")
    if "nfqws2.conf" not in names:
        raise DeploymentError("На роутере не найден nfqws2.conf")
    current = client.read("nfqws2.conf")
    template = client.read("nfqws2.conf-opkg") if "nfqws2.conf-opkg" in names else None
    return current, template


class InstallationCancelled(DeploymentError):
    pass


def config_diff(current: str, proposed: str, *, tofile: str = "После установки", compact: bool = True) -> str:
    def readable(config):
        if not compact:
            return config.splitlines()
        def shorten(match):
            raw = bytes.fromhex(match[0])
            return f"[{len(raw)} байт, SHA256 {hashlib.sha256(raw).hexdigest()}]"
        return [re.sub(r"(?<![0-9a-fA-F])(?:[0-9a-fA-F]{2}){64,}(?![0-9a-fA-F])", shorten, line)
                for line in config.splitlines()]
    return "\n".join(difflib.unified_diff(readable(current), readable(proposed),
                       fromfile="Сейчас на роутере", tofile=tofile, lineterm="")) or "Конфиг совпадает."


def _restart(client):
    restart = client.call("restart")
    for attempt in range(5):
        status = client.call("status")
        if status.get("service") is True and status.get("nfqws2") is True:
            return restart, status
        if attempt < 4:
            time.sleep(0.5)
    raise DeploymentError(f"После перезапуска nfqws2 не работает: {status}")


def _write_state(client, before, after):
    """Values are file contents; None denotes an absent list."""
    for name in after:
        value = after[name]
        if value is not None and before[name] is not None and _same_text(before[name], value):
            continue
        if value is None:
            if before[name] is not None:
                client.call("fileremove", filename=name)
                if name in _file_names(client, "list"):
                    raise DeploymentError(f"Не удалось удалить {name}")
            continue
        if before[name] is None:
            client.call("filecreate", filename=name)
        client.save(name, value)
        if not _same_text(client.read(name), value):
            raise DeploymentError(f"Не прошла проверка записи {name}")
    return _restart(client)


def _live_state(client, names):
    existing = _file_names(client, "list") if any(n != "nfqws2.conf" for n in names) else set()
    return {n: client.read(n) if n in existing or n == "nfqws2.conf" else None for n in names}


def _apply(client, before, after, backup):
    try:
        return _write_state(client, before, after)
    except Exception as error:
        try:
            _write_state(client, _live_state(client, before), before)
        except Exception as rollback:
            raise DeploymentError(f"Ошибка записи: {error}. Ошибка отката: {rollback}. Копия: {backup}") from error
        raise DeploymentError(f"Операция отменена, прежняя конфигурация восстановлена: {error}") from error


def _fingerprint(value):
    return config_digest(value) if value is not None else None


def restore_backup(settings, backup: Path, *, api=None):
    """Read and validate the entire backup before modifying the router."""
    try:
        manifest = json.loads((backup / "manifest.json").read_text(encoding="utf-8"))
        if manifest["router_url"] != normalize_router_url(settings.router_url):
            raise DeploymentError("Копия была создана для другого адреса роутера.")
        expected = manifest.get("installed_hashes")
        if not isinstance(expected, dict):
            raise DeploymentError("Для этой старой копии доступен ручной откат: отсутствуют контрольные суммы установки.")
        restored, created = manifest["restored_files"], manifest["created_files"]
        names = restored + created
        if len(set(names)) != len(names) or any(not re.fullmatch(r"[a-zA-Z0-9_-]+\.list", n) for n in names):
            raise DeploymentError("Недопустимое имя списка в копии.")
        target = {n: (backup / "lists" / n).read_text(encoding="utf-8") for n in restored}
        target.update(dict.fromkeys(created))
        target["nfqws2.conf"] = (backup / "nfqws2.conf").read_text(encoding="utf-8")
        if {n: _fingerprint(v) for n,v in target.items()} != manifest["backup_hashes"] or set(target) != set(expected):
            raise DeploymentError("Состав или содержимое резервной копии изменились.")
    except (OSError, KeyError, TypeError, ValueError) as error:
        raise DeploymentError(f"Не удалось прочитать резервную копию: {error}") from error
    client = api or RouterApi(settings.router_url, settings.timeout)
    client.login(settings.username.strip(), settings.password)
    before = _live_state(client, target)
    if {n: _fingerprint(v) for n,v in before.items()} != expected:
        raise DeploymentError("После установки конфиг или списки изменились. Автоматический откат остановлен.")
    _apply(client, before, target, backup)


def test_strategy(settings, installed_digest, *, api=None):
    client = api or RouterApi(settings.router_url, settings.timeout)
    client.login(settings.username.strip(), settings.password)
    if config_digest(client.read("nfqws2.conf")) != installed_digest:
        raise DeploymentError("На роутере сейчас другой конфиг.")
    status = client.call("status")
    if status.get("service") is not True or status.get("nfqws2") is not True:
        raise DeploymentError("Служба nfqws2 не запущена.")
    return _connectivity_checks(settings.timeout)


def deploy_bundle(
    settings: DeploymentSettings,
    *,
    progress: ProgressCallback | None = None,
    review: Callable[[str, str, list[str]], bool] | None = None,
    api: ApiLike | None = None,
) -> DeploymentResult:
    bundle = settings.bundle.resolve()
    web_root = bundle / "web-import"
    source_config_path = web_root / "nfqws2.conf"
    lists_root = web_root / "lists"
    if settings.mode not in {"exact", "hybrid"}:
        raise DeploymentError("Режим установки должен быть exact или hybrid")
    if settings.list_mode not in {"source", "router"}:
        raise DeploymentError("Режим списков должен быть source или router")
    if settings.list_mode == "router" and settings.mode != "exact":
        raise DeploymentError("Списки роутера не объединяются с гибридной установкой")
    if not settings.username.strip():
        raise DeploymentError("Не указано имя пользователя роутера")
    if not settings.password:
        raise DeploymentError("Не указан пароль роутера")
    if not source_config_path.is_file() or not lists_root.is_dir():
        raise DeploymentError("В результате конвертации отсутствует полный каталог web-import")

    list_paths = sorted(lists_root.glob("*.list"), key=lambda path: path.name.lower())
    if not list_paths and settings.list_mode == "source":
        raise DeploymentError("В web-import/lists не найдено ни одного списка")
    report_path = bundle / "report.json"
    try:
        metadata = json.loads(report_path.read_text(encoding="utf-8")) if report_path.is_file() else {}
    except (ValueError, OSError) as error:
        raise DeploymentError("Не удалось прочитать report.json результата") from error
    if metadata.get("list_mode", "source") != settings.list_mode:
        raise DeploymentError("Режим списков установки не совпадает с режимом конвертации")
    if settings.list_mode == "router" and list_paths:
        raise DeploymentError("В режиме списков роутера загрузка Windows-списков не допускается")
    client = api or RouterApi(settings.router_url, settings.timeout)

    _emit(progress, "Подключение к Web API роутера…")
    client.login(settings.username.strip(), settings.password)
    conf_names = _file_names(client, "conf")
    list_names = _file_names(client, "list")
    if "nfqws2.conf" not in conf_names:
        raise DeploymentError("На роутере не найден nfqws2.conf; сначала установите nfqws2-keenetic")

    current_config = client.read("nfqws2.conf")
    converted_config = source_config_path.read_text(encoding="utf-8")
    if settings.list_mode == "router":
        if metadata.get("router_config_sha256") != config_digest(current_config):
            raise DeploymentError("Конфиг роутера изменился после чтения; заново выполните конвертацию")
        try:
            paths = router_list_paths(converted_config)
        except RouterConfigError as error:
            raise DeploymentError(str(error)) from error
        missing = sorted(path for path in paths if not path.startswith("/opt/etc/nfqws2/lists/")
                         or Path(path).name not in list_names)
        if missing:
            raise DeploymentError("На роутере не найдены нужные списки: " + ", ".join(missing))
        _emit(progress, "Списки роутера сохраняются; Windows-списки загружаться не будут.")
    if settings.mode == "hybrid":
        if "nfqws2.conf-opkg" not in conf_names:
            raise DeploymentError("Для гибридного режима на роутере нужен nfqws2.conf-opkg")
        try:
            install_config = build_hybrid_keenetic_config(client.read("nfqws2.conf-opkg"), converted_config)
        except HybridConfigError as error:
            raise DeploymentError(str(error)) from error
        installed_config_path = web_root / "nfqws2-hybrid.conf"
        installed_config_path.write_text(install_config, encoding="utf-8", newline="\n")
    else:
        install_config = converted_config
        installed_config_path = source_config_path

    existing_lists = {path.name: client.read(path.name) for path in list_paths if path.name in list_names}
    created_lists = [path.name for path in list_paths if path.name not in list_names]
    before = {path.name: existing_lists.get(path.name) for path in list_paths}
    before["nfqws2.conf"] = current_config
    after = {path.name: path.read_text(encoding="utf-8-sig") for path in list_paths}
    after["nfqws2.conf"] = install_config
    reviewed = dict(before)
    unchanged = [name for name in existing_lists if _same_text(before[name], after[name])]
    for name in unchanged:
        del before[name], after[name], existing_lists[name]
    changed_lists = [name for name in after if name != "nfqws2.conf"]
    if review:
        if not review(current_config, install_config, changed_lists):
            raise InstallationCancelled("Установка отменена до записи.")
        if _live_state(client, reviewed) != reviewed:
            raise DeploymentError("После сравнения конфиг или списки изменились. Выполните сравнение заново.")
    backup_root = (settings.backup_root or (bundle / "router-backups")).resolve()
    backup = _unique_backup(backup_root)
    (backup / "nfqws2.conf").write_text(current_config, encoding="utf-8", newline="\n")
    backup_lists = backup / "lists"
    backup_lists.mkdir()
    for filename, content in existing_lists.items():
        (backup_lists / filename).write_text(content, encoding="utf-8", newline="\n")
    manifest = {
        "installed_hashes": {n: _fingerprint(v) for n,v in after.items()},
        "backup_hashes": {n: _fingerprint(v) for n,v in before.items()},
        "created_at": datetime.now().astimezone().isoformat(),
        "router_url": normalize_router_url(settings.router_url),
        "mode": settings.mode,
        "restored_files": sorted(existing_lists),
        "created_files": created_lists,
    }
    (backup / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    _emit(progress, f"Резервная копия: {backup}")

    _emit(progress, "Запись файлов, перезапуск и проверка nfqws2…")
    restart, status = _apply(client, before, after, backup)

    restart_output = restart.get("output", [])
    if not isinstance(restart_output, list):
        restart_output = []
    connectivity = _connectivity_checks(settings.timeout) if settings.check_services else []
    _emit(progress, "Установка завершена, служба nfqws2 работает.")
    return DeploymentResult(
        backup=backup,
        installed_config=installed_config_path,
        mode=settings.mode,
        files_uploaded=[name for name in after if before[name] is None or not _same_text(before[name], after[name])],
        service_version=str(status.get("version")) if status.get("version") is not None else None,
        restart_output=[str(line) for line in restart_output],
        connectivity=connectivity,
        list_mode=settings.list_mode,
    )


def deployment_report(result: DeploymentResult) -> dict[str, object]:
    return {
        "backup": str(result.backup),
        "installed_config": str(result.installed_config),
        "mode": result.mode,
        "list_mode": result.list_mode,
        "files_uploaded": result.files_uploaded,
        "service_version": result.service_version,
        "restart_output": result.restart_output,
        "connectivity": [asdict(check) for check in result.connectivity],
    }
