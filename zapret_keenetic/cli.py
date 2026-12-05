from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from tempfile import TemporaryDirectory
from pathlib import Path

from . import __version__
from .converter import ConversionError, ConverterSettings, convert
from .deployer import DeploymentError, DeploymentSettings, config_diff, InstallationCancelled, deploy_bundle, deployment_report, read_router_snapshot


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="zapret-keenetic",
        description="Конвертация профилей zapret-discord-youtube (winws) в пакет nfqws2-keenetic/OpenWrt.",
    )
    parser.add_argument("source", type=Path, help="каталог распакованного zapret-discord-youtube")
    parser.add_argument("profile", help="имя .bat-профиля, например 'general (ALT11).bat'")
    parser.add_argument("-o", "--output", type=Path, help="новый или пустой выходной каталог")
    parser.add_argument("--dry-run", action="store_true", help="показать конфиг без установки и сохранения комплекта")
    parser.add_argument("--target", choices=("keenetic", "openwrt"), default="keenetic")
    parser.add_argument("--interface", default="eth3", help="WAN-интерфейс роутера (по умолчанию: eth3)")
    parser.add_argument(
        "--game-filter",
        choices=("disabled", "all", "tcp", "udp"),
        default="disabled",
        help="эквивалент Game Filter Flowseal (по умолчанию: disabled)",
    )
    parser.add_argument(
        "--ipset-mode",
        choices=("loaded", "current"),
        default="loaded",
        help="loaded использует ipset-all.txt.backup, если основной список пуст или отключён заглушкой",
    )
    parser.add_argument("--no-ipv6", action="store_true", help="отключить обработку IPv6")
    parser.add_argument("--list-mode", choices=("source", "router"), default="source",
                        help="source: списки Flowseal; router: сохранить списки и режим автообнаружения роутера")
    parser.add_argument("--router-config", type=Path,
                        help="сохранённый nfqws2.conf для ручной конвертации со списками роутера")
    parser.add_argument("--policy-name", default="nfqws", help="имя политики доступа Keenetic")
    parser.add_argument("--policy-exclude", action="store_true", help="обрабатывать всех, кроме устройств политики")
    parser.add_argument("--queue-num", type=int, default=300, help="номер NFQUEUE (по умолчанию: 300)")
    parser.add_argument("--strict", action="store_true", help="не создавать результат при предупреждениях")
    parser.add_argument("--archive", action="store_true", help="дополнительно создать ZIP рядом с каталогом")
    parser.add_argument("--tls-fake-mode", choices=("source", "clone"), default="source",
                        help="clone: экспериментальная замена TLS fake-шаблонов живым ClientHello")
    parser.add_argument("--fake-repeats-limit", type=int,
                        help="экспериментальный предел повторов fake-пакетов; меняет исходную стратегию")
    install = parser.add_argument_group("автоматическая установка на Keenetic")
    install.add_argument("--install", action="store_true", help="после конвертации установить результат через Web API")
    install.add_argument(
        "--install-mode",
        choices=("hybrid", "exact"),
        default="exact",
        help="hybrid: Discord из Flowseal + адаптивный YouTube nfqws2; exact: весь выбранный профиль",
    )
    install.add_argument("--router-url", default="http://192.168.1.1:90/", help="адрес web-интерфейса nfqws2")
    install.add_argument("--router-user", default="root", help="пользователь web-интерфейса nfqws2")
    install.add_argument(
        "--router-password",
        help="пароль (безопаснее не указывать: программа запросит его без отображения)",
    )
    install.add_argument(
        "--router-password-env",
        default="NFQWS2_ROUTER_PASSWORD",
        help="имя переменной окружения с паролем",
    )
    install.add_argument("--router-timeout", type=float, default=60.0, help="тайм-аут Web API в секундах")
    install.add_argument("--backup-dir", type=Path, help="каталог локальных резервных копий роутера")
    install.add_argument(
        "--check-services",
        action="store_true",
        help="после установки проверить с этого компьютера YouTube и Discord",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.dry_run:
        if args.install or args.archive or args.output:
            parser.error("--dry-run несовместим с --install, --archive и --output")
        with TemporaryDirectory() as temporary:
            args.output = Path(temporary)
            return run(args)
    if not args.output:
        parser.error("укажите каталог --output или выберите --dry-run")
    return run(args)


def run(args: argparse.Namespace) -> int:
    if args.install and args.target != "keenetic":
        print("Ошибка: автоматическая установка через Web API поддерживается только для Keenetic", file=sys.stderr)
        return 2
    if args.list_mode == "router" and (args.target != "keenetic" or args.install_mode == "hybrid"):
        print("Ошибка: списки роутера доступны для Keenetic без гибридного режима", file=sys.stderr)
        return 2
    if args.router_config and (args.list_mode != "router" or args.install):
        print("Ошибка: --router-config нужен только для ручного режима --list-mode router", file=sys.stderr)
        return 2
    password = ""
    if args.install:
        password = args.router_password or os.environ.get(args.router_password_env, "")
        if not password and sys.stdin.isatty():
            password = getpass.getpass("Пароль web-интерфейса nfqws2: ")
        if not password:
            print(
                f"Ошибка: задайте пароль интерактивно, через --router-password или переменную {args.router_password_env}",
                file=sys.stderr,
            )
            return 2
    try:
        snapshot = template = None
        if args.install and args.list_mode == "router":
            snapshot, template = read_router_snapshot(DeploymentSettings(
                bundle=args.output, router_url=args.router_url, username=args.router_user,
                password=password, timeout=args.router_timeout,
            ))
        result = convert(
            ConverterSettings(
                source=args.source,
                profile=args.profile,
                output=args.output,
                target=args.target,
                interface=args.interface,
                game_filter=args.game_filter,
                ipset_mode=args.ipset_mode,
                ipv6=not args.no_ipv6,
                policy_name=args.policy_name,
                policy_exclude=args.policy_exclude,
                queue_num=args.queue_num,
                strict=args.strict,
                archive=args.archive,
                tls_fake_mode=args.tls_fake_mode,
                fake_repeats_limit=args.fake_repeats_limit,
                list_mode=args.list_mode,
                router_config=args.router_config,
                router_config_text=snapshot,
                router_template_text=template,
            )
        )
    except (ConversionError, DeploymentError, OSError) as error:
        print(f"Ошибка: {error}", file=sys.stderr)
        return 2

    if args.dry_run:
        preview = result.output / "web-import" / "nfqws2.conf" if args.target == "keenetic" else result.config
        print(preview.read_text(encoding="utf-8"))
        return 0
    print(f"Готово: {result.output}")
    print(f"Профили: {result.profiles_written}/{result.profiles_read}; предупреждения: {result.warning_count}")
    print(f"Конфиг: {result.config}")
    print(f"Отчёт: {result.report}")
    if result.archive:
        print(f"Архив: {result.archive}")
    if args.install:
        def review(current, proposed, lists):
            print(config_diff(current, proposed))
            print("Списки для записи: " + (", ".join(lists) or "нет"))
            return input("Установить и перезапустить nfqws2? [да/нет] ").strip().lower() in {"да", "yes", "y"}
        try:
            deployment = deploy_bundle(
                DeploymentSettings(
                    bundle=result.output,
                    router_url=args.router_url,
                    username=args.router_user,
                    password=password,
                    mode=args.install_mode,
                    backup_root=args.backup_dir,
                    timeout=args.router_timeout,
                    check_services=args.check_services,
                    list_mode=args.list_mode,
                ),
                review=review if sys.stdin.isatty() else None,
                progress=lambda message: print(f"[роутер] {message}"),
            )
        except (InstallationCancelled, EOFError):
            print("Установка отменена.")
            return 0
        except (DeploymentError, OSError) as error:
            print(f"Ошибка установки: {error}", file=sys.stderr)
            print(f"Конвертированный результат сохранён: {result.output}", file=sys.stderr)
            return 3
        report_path = result.output / "deployment.json"
        report_path.write_text(
            json.dumps(deployment_report(deployment), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        print(f"Установлено на роутер; nfqws2 {deployment.service_version or 'работает'}")
        print(f"Резервная копия: {deployment.backup}")
        for check in deployment.connectivity:
            outcome = f"HTTP {check.status}" if check.ok else f"ошибка: {check.error}"
            print(f"Проверка {check.url}: {outcome}")
    return 0
