# Yomibako Konverter

Programm für Windows 10 und 11 (64 Bit). Es wandelt CBR und CB7 in CBZ um und verkleinert CBZ, beides ohne Qualitätsverlust. Zu installieren ist nichts.

## Benutzen

1. `yomibako-konverter.exe` starten und Dateien oder ganze Ordner hineinziehen. Auch direkt auf die EXE ziehen geht.
2. Haken setzen und **Starten**.

| Einstellung | Wirkung |
|---|---|
| Seiten verlustfrei verkleinern | JPG und PNG werden neu gepackt, auch in vorhandenen CBZ. Ohne den Haken werden nur CBR, CB7, RAR, 7Z und ZIP umgewandelt, und jede Datei darin bleibt Byte für Byte gleich. |
| PNG als verlustfreies WebP | Spart bei PNG deutlich mehr. Die Pixel bleiben gleich, aber die Seiten sind danach keine PNG mehr. Textnotizen in der PNG-Datei entfallen. |
| Originale löschen | Löscht sie endgültig, nicht in den Papierkorb. Ohne den Haken heißen sie danach `Band 1.cbr.original`. Yomibako übersieht diese Dateien. |
| In einem anderen Ordner | Legt die Ergebnisse dort mit denselben Unterordnern ab. Die Originale bleiben unberührt. |

## Was „verlustfrei“ hier heißt

- **JPG:** Nur die Kodierung wird neu berechnet, die Bilddaten bleiben gleich. Farbprofil, EXIF und Kommentare bleiben erhalten. Die Seiten sind danach „progressive“ JPGs.
- **PNG:** Gleiche Pixel, kleiner gepackt. Farbprofile und übrige Angaben bleiben erhalten.
- **WebP, GIF, AVIF und animierte PNG** bleiben unverändert, ebenso beschädigte Bilder.
- Jede verkleinerte Seite wird wieder dekodiert und Pixel für Pixel mit dem Original verglichen. Stimmt etwas nicht, bleibt die Seite, wie sie war.
- Das fertige CBZ wird noch einmal eingelesen und geprüft. Erst danach wird das Original umbenannt oder gelöscht.
- `ComicInfo.xml` und alle anderen Dateien im Archiv kommen mit. Kommentare von RAR-Archiven und leere Ordner nicht.

Wie viel gespart wird, hängt von den Scans ab. Ein CBZ, das nicht kleiner würde, bleibt unverändert. Beim Umwandeln aus CBR oder CB7 kann die Datei auch etwas größer werden, weil ZIP schwächer packt.

## Grenzen

- Archive mit Passwort gehen nicht.
- Gibt es am Ziel schon ein CBZ mit demselben Namen, wird das Buch übersprungen.
- ZIP, RAR und 7Z, in denen nicht überwiegend Bilder liegen, werden übersprungen.

## Eingabeaufforderung

```bat
yomibako-konverter-cli.exe --komprimieren "D:\Manga"
```

`--hilfe` zeigt alle Optionen.

## Selbst bauen

Mit [Rust](https://rustup.rs) und den C++-Buildtools von Visual Studio, in diesem Ordner:

```bat
cargo build --release
```

Die Programme liegen danach in `target\release`. Die CI baut sie bei jedem Lauf und hängt sie als `yomibako-konverter` an.

## Lizenzen

Der Konverter steht wie Yomibako unter MIT. Für die Bilder nutzt er mozjpeg, oxipng und libwebp. Zum Entpacken von RAR enthält er die offizielle UnRAR-Bibliothek von Alexander Roshal, für die gilt:

> UnRAR source code may be used in any software to handle RAR archives without limitations free of charge, but cannot be used to develop RAR (WinRAR) compatible archiver and to re-create RAR compression algorithm, which is proprietary. Distribution of modified UnRAR source code in separate form or as a part of other software is permitted, provided that full text of this paragraph, starting from "UnRAR source code" words, is included in license, or in documentation if license is not available, and in source code comments of resulting package.
