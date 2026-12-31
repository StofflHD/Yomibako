"""Hilfsprogramm: gibt ein mehrteiliges RAR5-Archiv als tar auf stdout aus.

bsdtar kann nur ein einzelnes Archiv öffnen, die Bibliothek dahinter
(libarchive) auch mehrere Teile. Läuft als eigener Prozess, damit ein
beschädigtes Archiv nie den Server mitreißen kann.
"""

import ctypes
import locale
import sys
import tarfile

REGULAR = 0o100000


class Reader:
    """Der Inhalt des aktuellen Eintrags als Datei."""

    def __init__(self, lib, archive):
        self.lib, self.archive = lib, archive

    def read(self, size: int) -> bytes:
        buffer, data = ctypes.create_string_buffer(size), b""
        while len(data) < size:
            count = self.lib.archive_read_data(self.archive, buffer, size - len(data))
            if count < 0:
                fail(self.lib, self.archive)
            if not count:
                break
            data += buffer.raw[:count]
        return data


def fail(lib, archive):
    sys.exit((lib.archive_error_string(archive) or b"Lesefehler").decode(errors="replace"))


def main(paths: list[str]) -> None:
    locale.setlocale(locale.LC_ALL, "")
    lib = ctypes.CDLL("libarchive.so.13")
    pointer, text = ctypes.c_void_p, ctypes.c_char_p
    for name, result, arguments in (
        ("archive_read_new", pointer, []),
        ("archive_read_support_format_all", ctypes.c_int, [pointer]),
        ("archive_read_open_filenames", ctypes.c_int, [pointer, pointer, ctypes.c_size_t]),
        ("archive_read_next_header", ctypes.c_int, [pointer, pointer]),
        ("archive_read_data", ctypes.c_ssize_t, [pointer, pointer, ctypes.c_size_t]),
        ("archive_error_string", text, [pointer]),
        ("archive_entry_filetype", ctypes.c_uint, [pointer]),
        ("archive_entry_size", ctypes.c_int64, [pointer]),
        ("archive_entry_pathname_utf8", text, [pointer]),
    ):
        function = getattr(lib, name)
        function.restype, function.argtypes = result, arguments

    archive = lib.archive_read_new()
    lib.archive_read_support_format_all(archive)
    names = (text * (len(paths) + 1))(*[p.encode() for p in paths], None)
    if lib.archive_read_open_filenames(archive, names, 65536):
        fail(lib, archive)
    entry = pointer()
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|", format=tarfile.PAX_FORMAT) as out:
        while (status := lib.archive_read_next_header(archive, ctypes.byref(entry))) != 1:
            if status < 0:
                fail(lib, archive)
            name = lib.archive_entry_pathname_utf8(entry)
            if name and lib.archive_entry_filetype(entry) == REGULAR:
                info = tarfile.TarInfo(name.decode(errors="replace"))
                info.size = lib.archive_entry_size(entry)
                out.addfile(info, Reader(lib, archive))


if __name__ == "__main__":
    main(sys.argv[1:])
