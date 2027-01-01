"""Startet für Tests einen eigenen NFS-Server (NFS-Ganesha).

Wie ein NAS nimmt er nur Absender-Ports unter 1024 an, sofern die Tests welche haben dürfen.

Braucht root und rpcbind. Auch von Hand benutzbar, etwa für die Browser-Tests:
    python tests/ganesha.py ORDNER
"""

import fcntl
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

from samba import SUDO, Process, can_start


def available() -> bool:
    return can_start("ganesha.nfsd") and can_start("rpcbind")


def low_ports() -> bool:
    """Ob die Tests, wie später der Dienst, Ports unter 1024 benutzen dürfen"""
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", 601))
        except PermissionError:
            return False
        except OSError:
            pass  # nur gerade belegt
    return True


def answers(port: int) -> bool:
    try:
        socket.create_connection(("127.0.0.1", port), 1).close()
        return True
    except OSError:
        return False


class Ganesha(Process):
    address = "127.0.0.1"

    def __init__(self, folder: Path, squash: str = "No_Root_Squash", clients: str = "*"):
        # Der Portmapper kennt je Rechner nur einen NFS-Server: nacheinander, auch bei pytest -n.
        self.turn = open(Path(tempfile.gettempdir(), "yomibako-nfs-test.lock"), "w")
        fcntl.flock(self.turn, fcntl.LOCK_EX)
        if not answers(111):
            subprocess.run([*SUDO, "rpcbind", "-w"], check=True)
        self.state = Path(tempfile.mkdtemp(prefix="ganesha-"))
        with socket.socket() as one, socket.socket() as two:
            one.bind(("127.0.0.1", 0))
            two.bind(("127.0.0.1", 0))
            self.port, mount = one.getsockname()[1], two.getsockname()[1]
        self.share = str(folder)
        self.login = {"kind": "nfs", "share": self.share, "username": "", "password": ""}
        config = self.state / "ganesha.conf"
        config.write_text(
            f"NFS_CORE_PARAM {{ NFS_Port={self.port}; MNT_Port={mount}; Protocols=3;"
            " Bind_addr=127.0.0.1; Enable_NLM=false; Enable_RQUOTA=false; }\n"
            # Die Tests ändern Dateien am Server vorbei, also nichts zwischenspeichern.
            "MDCACHE { Dir_Chunk=0; }\n"
            "NFS_KRB5 { Active_krb5=false; }\n"
            f'EXPORT {{ Export_Id=1; Path="{folder}"; Pseudo=/manga; Access_Type=NONE;'
            " Attr_Expiration_Time=0;"
            f" Squash={squash}; SecType=sys; Protocols=3; Transports=TCP;"
            f" PrivilegedPort={str(low_ports()).lower()};"
            f" CLIENT {{ Clients={clients}; Access_Type=RO; }} FSAL {{ Name=VFS; }} }}\n"
        )
        self.command = ["ganesha.nfsd", "-F", "-f", str(config), "-N", "EVENT"]
        self.command += ["-L", str(self.state / "log"), "-p", str(self.state / "pid")]
        self.start()

    def close(self) -> None:
        super().close()
        self.turn.close()


if __name__ == "__main__":
    server = Ganesha(Path(sys.argv[1]).resolve())
    server.run_until_terminated()
