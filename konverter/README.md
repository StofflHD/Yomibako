# Yomibako Konverter

Programm für Windows 10 und 11 (64 Bit). Es wandelt CBR und CB7 in CBZ um, verkleinert CBZ und benennt Archive und Seiten um, alles ohne Qualitätsverlust. Zu installieren ist nichts.

## Benutzen

1. `yomibako-konverter.exe` starten und Dateien oder ganze Ordner hineinziehen. Auch direkt auf die EXE ziehen geht.
2. Haken setzen und **Starten**.

| Einstellung | Wirkung |
|---|---|
| Seiten verlustfrei verkleinern | JPG und PNG werden neu gepackt, auch in vorhandenen CBZ. Ohne diesen Haken bleibt jede Datei darin Byte für Byte gleich. |
| PNG als verlustfreies WebP | Spart bei PNG deutlich mehr. Die Pixel bleiben gleich, aber die Seiten sind danach keine PNG mehr. Textnotizen in der PNG-Datei entfallen. |
| Seiten nach dem Archiv benennen | Die Seiten in `Band 1.cbz` heißen danach `Band 1 - 001.jpg`, `Band 1 - 002.jpg` und so weiter. Gezählt wird in der Reihenfolge, in der Yomibako sie zeigt. |
| Archive umbenennen | Aus Serie, Titel, Verlag und Jahr entsteht der Dateiname, zum Beispiel `Asterix - Band 01 (Ehapa, 1968).cbz`. |
| Originale löschen | Löscht sie endgültig, nicht in den Papierkorb. Ohne den Haken heißen sie danach `Band 1.cbr.original`. Yomibako übersieht diese Dateien. |
| In einem anderen Ordner | Legt die Ergebnisse dort mit denselben Unterordnern ab. Die Originale bleiben unberührt. |

## Archive umbenennen

Den Haken bei **Archive umbenennen** setzen und die Felder ausfüllen. Der Name lautet danach `SERIE - TITEL (VERLAG, ERSCHEINUNGSJAHR)`.

- **Serie, Verlag und Erscheinungsjahr** gelten für alle Bücher in der Liste. Der **Titel** steht bei jedem Buch einzeln, dort geht auch ein abweichendes Jahr.
- Was schon im Dateinamen steht, ist vorausgefüllt. Unter jedem Buch siehst du vorab den neuen Namen.
- Leere Felder fallen weg, etwa `Asterix (1968)`. Zeichen, die Windows nicht erlaubt, werden ersetzt: Aus `Batman: Jahr Eins` wird `Batman - Jahr Eins`.
- Lass die Bandnummer im Titel stehen, zum Beispiel `Band 03 - Die Goten`. Yomibako sortiert danach und erkennt damit fehlende Bände.
- Sind sonst keine Haken gesetzt, ändert sich bei CBZ nur der Dateiname. Yomibako erkennt das Buch wieder und behält Lesestand und Lesezeichen.
- Kommt Umwandeln, Verkleinern oder das Benennen der Seiten dazu, hält Yomibako das Ergebnis für ein neues Buch. Soll der Lesestand bleiben, mach es in zwei Schritten: erst umwandeln, Yomibako scannen lassen, dann umbenennen.
- Ein vorhandenes Buch wird nie überschrieben. Heißen zwei gleich, wird das zweite übersprungen.

## Erweitert umbenennen

Für ganze Serien auf einmal. Oben auf **Erweitert umbenennen** wechseln und die Ordner hineinziehen. Der Konverter erkennt in den Dateinamen Serie, Folgennummer, Titel, Verlag und Jahr und fasst die Bücher nach Serien zusammen. Der Name lautet danach `SERIE - NUMMER - TITEL (VERLAG, ERSCHEINUNGSJAHR)`.

| Vorher | Nachher |
|---|---|
| `Asterix 3 - Die Goten (1970).cbz` | `Asterix - 03 - Die Goten (1970).cbz` |
| `Blume_v1.cbz` | `Blume - v01.cbz` |
| `03 - Die Goten.cbz` im Ordner `Asterix` | `Asterix - 03 - Die Goten.cbz` |

- **Serie:** Einmal ändern, und alle Bücher darunter heißen so. Ein Eintrag bei Verlag oder Jahr gilt ebenfalls für alle. Serien ohne Haken bleiben, wie sie sind.
- **Folgennummern** bleiben erhalten und beginnen mit einer Null: bis Folge 9 `01`, bis Folge 99 `001`, darüber `0001`. So sortiert sie jedes Programm richtig. Unter **Folgennummern** lassen sich stattdessen 2, 3 oder 4 Stellen festlegen. Dann bekommt eine Null nur, wer weniger Stellen hat. Wörter wie `Band` und `v` vor der Nummer bleiben stehen.
- **Vorschau:** Unter jedem Buch steht der neue Name. Nummer, Titel und Jahr lassen sich dort einzeln ändern. Geändert wird erst mit **Starten**. Rot markierte Bücher werden ausgelassen, etwa wenn zwei gleich heißen würden.
- **Seiten in den Archiven:** Mit dem Haken bei **Auch die Seiten in den Archiven umbenennen** heißen sie wie das Archiv, zum Beispiel `Asterix - 03 - Die Goten - 001.jpg`. **Seiten…** zeigt vorher die neuen Namen.
- Zusätze in Klammern hinter der Nummer, etwa `(Digital)`, fallen weg. CBR und CB7 werden beim Umbenennen zu CBZ.

Für den Lesestand in Yomibako gilt dasselbe wie oben: Er bleibt, wenn sich bei CBZ nur der Dateiname ändert.

## Seiten umbenennen

- Nur umbenennen geht auch: den Haken bei „Seiten verlustfrei verkleinern“ wegnehmen und den bei „Seiten nach dem Archiv benennen“ setzen. Die Bilder selbst bleiben dann Byte für Byte gleich.
- Der Name kommt vom Archiv. Mit **Archive umbenennen** zusammen gilt schon der neue.
- Unterordner im Archiv fallen weg, die Seiten werden über alle hinweg durchgezählt. So bleibt die Reihenfolge sicher gleich, und damit auch Lesestand und Lesezeichen.
- `ComicInfo.xml` und andere Dateien behalten ihren Namen.
- Heißen die Seiten schon so, bleibt das Archiv unverändert.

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

Nur umbenennen: `yomibako-konverter-cli.exe --umbenennen "D:\Manga"`. Archive umbenennen:

```bat
yomibako-konverter-cli.exe --serie "Asterix" --verlag "Ehapa" --jahr 1968 "D:\Comics\Asterix"
```

Ganze Serien umbenennen, erst als Vorschau. Ohne `--vorschau` wird es ausgeführt, mit `--umbenennen` auch für die Seiten:

```bat
yomibako-konverter-cli.exe --erweitert --serie "Asterix" --vorschau "D:\Comics\Asterix"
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
