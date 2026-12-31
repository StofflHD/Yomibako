import argparse
import getpass
import logging
import secrets
import sys

from . import __version__, auth
from . import db as database
from .config import Config


def main() -> None:
    parser = argparse.ArgumentParser(prog="yomibako", description="Manga-Reader für den Browser")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("serve", help="Server starten")
    add = sub.add_parser("user-add", help="Benutzer anlegen")
    add.add_argument("username")
    add.add_argument("--admin", action="store_true")
    add.add_argument("--generate", action="store_true", help="Passwort erzeugen und ausgeben")
    reset = sub.add_parser("user-password", help="Passwort neu setzen")
    reset.add_argument("username")
    reset.add_argument("--generate", action="store_true", help="Passwort erzeugen und ausgeben")
    for command in (add, reset):
        command.add_argument("--stdin", action="store_true", help="Passwort von stdin lesen")
    sub.add_parser("user-list", help="Benutzer auflisten")
    args = parser.parse_args()

    config = Config()
    if args.command == "serve":
        serve(config)
        return

    database.migrate(config.db_path)
    db = database.connect(config.db_path)
    try:
        if args.command == "user-list":
            for row in db.execute(
                "SELECT username, role FROM users WHERE NOT guest ORDER BY username"
            ):
                print(f"{row['username']}\t{row['role']}")
        elif args.command == "user-add":
            password = ask_password(args)
            role = "admin" if args.admin else "reader"
            auth.create_user(db, args.username, password, role)
            print(f"Benutzer „{args.username}“ angelegt.")
        else:
            row = db.execute(
                "SELECT id FROM users WHERE username = ? AND NOT guest", (args.username,)
            ).fetchone()
            if not row:
                raise ValueError("Diesen Benutzer gibt es nicht.")
            auth.set_password(db, row["id"], ask_password(args))
            print("Passwort geändert, alle Geräte wurden abgemeldet.")
    except ValueError as exc:
        sys.exit(f"Fehler: {exc}")
    finally:
        db.close()


def ask_password(args: argparse.Namespace) -> str:
    if args.stdin:
        return sys.stdin.readline().rstrip("\n")
    if args.generate:
        password = secrets.token_urlsafe(12)
        print(f"Passwort: {password}")
        return password
    password = getpass.getpass("Passwort: ")
    if password != getpass.getpass("Wiederholen: "):
        raise ValueError("Die Passwörter stimmen nicht überein.")
    return password


def serve(config: Config) -> None:
    import uvicorn

    from .app import create_app

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    uvicorn.run(
        create_app(config),
        host=config.host,
        port=config.port,
        proxy_headers=True,
        forwarded_allow_ips=config.trusted_proxies,
        access_log=False,
    )
