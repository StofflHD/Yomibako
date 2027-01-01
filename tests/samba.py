"""Startet für Tests einen eigenen Samba-Server mit einer Freigabe „manga“.

smbd braucht root: in der CI über sudo, sonst werden die Tests übersprungen.
Auch von Hand benutzbar, etwa für die Browser-Tests:
    python tests/samba.py ORDNER PORT
"""

import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PASSWORD = "nas-geheim"
SUDO = [] if os.geteuid() == 0 else ["sudo", "-n"]


def can_start(program: str) -> bool:
    if not shutil.which(program, path="/usr/sbin:/usr/bin"):
        return False
    return subprocess.run([*SUDO, "true"], capture_output=True).returncode == 0


def available() -> bool:
    return can_start("smbd")


class Process:
    """Ein Server im Vordergrund mit eigenem Ordner self.state und self.port."""

    def start(self) -> None:
        self.process = subprocess.Popen(
            [*SUDO, "env", "PATH=/usr/sbin:/usr/bin", *self.command],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        for _ in range(200):
            try:
                socket.create_connection(("127.0.0.1", self.port), 1).close()
                return
            except OSError:
                time.sleep(0.05)
        raise RuntimeError(f"{self.command[0]} startet nicht.")

    def signal(self, number: int) -> None:
        group = f"-{os.getpgid(self.process.pid)}"
        subprocess.run([*SUDO, "kill", f"-{number}", "--", group], check=False)

    def stop(self) -> None:
        self.signal(signal.SIGKILL)
        self.process.wait()

    def close(self) -> None:
        self.stop()
        subprocess.run([*SUDO, "rm", "-rf", str(self.state)], check=False)

    def run_until_terminated(self) -> None:
        signal.signal(signal.SIGTERM, lambda *_: sys.exit())
        try:
            signal.pause()
        finally:
            signal.signal(
                signal.SIGTERM, signal.SIG_IGN
            )  # sonst bräche ein zweites das Aufräumen ab
            self.close()


class Samba(Process):
    """Das Konto heißt root, damit kein Systembenutzer angelegt werden muss."""

    def __init__(self, folder: Path, port: int | None = None):
        self.state = Path(tempfile.mkdtemp(prefix="samba-"))
        for name in ("private", "lock", "lock/nc", "state", "cache", "pid", "log"):
            (self.state / name).mkdir()
        if port is None:
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
        self.port, self.config = port, self.state / "smb.conf"
        self.login = {"kind": "smb", "share": "manga", "username": "root", "password": PASSWORD}
        self.command = ["smbd", "-s", str(self.config), "-F", "--no-process-group"]
        self.command.append("--debug-stdout")
        share = f"path = {folder}\nread only = yes\n"
        self.config.write_text(
            f"[global]\nserver role = standalone server\nsmb ports = {port}\n"
            "interfaces = lo\nbind interfaces only = yes\nmap to guest = Bad User\n"
            "disable spoolss = yes\nload printers = no\n"
            f"private dir = {self.state}/private\nlock directory = {self.state}/lock\n"
            f"state directory = {self.state}/state\ncache directory = {self.state}/cache\n"
            f"pid directory = {self.state}/pid\nncalrpc dir = {self.state}/lock/nc\n"
            f"log file = {self.state}/log/smbd\n"
            f"[manga]\n{share}valid users = root\n[offen]\n{share}guest ok = yes\n"
            "force user = root\n"
        )
        subprocess.run(
            [*SUDO, "smbpasswd", "-c", str(self.config), "-s", "-a", "root"],
            input=f"{PASSWORD}\n{PASSWORD}\n".encode(),
            check=True,
            capture_output=True,
        )
        self.start()

    @property
    def address(self) -> str:
        return f"127.0.0.1:{self.port}"


if __name__ == "__main__":
    server = Samba(Path(sys.argv[1]).resolve(), int(sys.argv[2]))
    server.run_until_terminated()
