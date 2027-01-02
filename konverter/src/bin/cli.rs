//! Dasselbe wie das Fenster, für die Eingabeaufforderung und die Aufgabenplanung.

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::sync::atomic::AtomicBool;

use konverter::job::{self, Options, Outcome};
use konverter::series::{self, Episode};
use konverter::title::{Title, is_year};

const HELP: &str = "\
Wandelt CBR und CB7 verlustfrei in CBZ um.

Aufruf: yomibako-konverter-cli [Optionen] DATEI|ORDNER ...

  --komprimieren   Seiten verlustfrei verkleinern, auch in vorhandenen CBZ
  --webp           dabei PNG-Seiten als verlustfreies WebP speichern
  --umbenennen     Seiten nach dem Archiv benennen, auch in vorhandenen CBZ:
                   aus „Band 1.cbz“ kommen „Band 1 - 001.jpg“, „Band 1 - 002.jpg“ …
  --serie NAME     Archive umbenennen in „SERIE - TITEL (VERLAG, JAHR).cbz“.
  --titel NAME     Nicht Angegebenes kommt aus dem bisherigen Dateinamen,
  --verlag NAME    --titel geht nur bei einem einzelnen Buch.
  --jahr JJJJ
  --erweitert      Archive nach Serien umbenennen: SERIE - NUMMER - TITEL. Nummern
                   bleiben erhalten und beginnen mit einer Null. Dazu passen --serie,
                   --verlag und --jahr.
  --stellen ZAHL   dabei Nummern auf so viele Stellen auffüllen
  --vorschau       nur zeigen, wie alles heißen würde, und nichts ändern
  --loeschen       Originale nach erfolgreicher Prüfung löschen
                   (sonst heißen sie danach „Name.cbr.original“)
  --ziel ORDNER    Ergebnisse dort ablegen, Originale nicht anfassen
  --hilfe          diese Hilfe";

fn main() -> ExitCode {
    let (mut options, mut inputs) = (Options::default(), Vec::new());
    let (mut advanced, mut digits, mut preview) = (false, 0, false);
    let (mut series, mut title, mut publisher, mut year) = (None, None, None, None);
    let mut arguments = std::env::args_os().skip(1);
    while let Some(argument) = arguments.next() {
        match argument.to_str() {
            Some("--komprimieren") => options.compress = true,
            Some("--webp") => (options.compress, options.webp) = (true, true),
            Some("--umbenennen") => options.rename = true,
            Some(name @ ("--serie" | "--titel" | "--verlag" | "--jahr")) => {
                let Some(value) = arguments.next().and_then(|v| v.into_string().ok()) else {
                    return usage(&format!("Nach {name} fehlt der Text."));
                };
                options.retitle = true;
                let field = match name {
                    "--serie" => &mut series,
                    "--titel" => &mut title,
                    "--verlag" => &mut publisher,
                    _ if !is_year(&value) => return usage("Das Jahr braucht vier Ziffern."),
                    _ => &mut year,
                };
                *field = Some(value);
            }
            Some("--erweitert") => (advanced, options.retitle) = (true, true),
            Some("--vorschau") => preview = true,
            Some("--stellen") => {
                let value = arguments.next().and_then(|v| v.to_str()?.parse().ok());
                match value.filter(|digits| (1..=9).contains(digits)) {
                    Some(value) => digits = value,
                    None => return usage("Nach --stellen fehlt eine Zahl von 1 bis 9."),
                }
            }
            Some("--loeschen") => options.delete = true,
            Some("--ziel") => match arguments.next() {
                Some(target) => options.target = Some(target.into()),
                None => return usage("Nach --ziel fehlt der Ordner."),
            },
            Some("--hilfe" | "--help" | "-h" | "/?") => {
                println!("{HELP}");
                return ExitCode::SUCCESS;
            }
            Some(other) if other.starts_with("--") => {
                return usage(&format!("Unbekannte Option: {other}"));
            }
            _ => inputs.push(PathBuf::from(argument)),
        }
    }
    if inputs.is_empty() {
        return usage("Es fehlt eine Datei oder ein Ordner.");
    }
    if let Some(missing) = inputs.iter().find(|i| !i.exists()) {
        return usage(&format!("Nicht gefunden: {}", missing.display()));
    }

    let mut items = job::collect(&inputs, &options);
    if title.is_some() && items.len() > 1 {
        return usage("--titel geht nur bei einem einzelnen Buch.");
    }
    if advanced && title.is_some() {
        return usage("--titel und --erweitert passen nicht zusammen.");
    }
    if digits > 0 && !advanced {
        return usage("--stellen geht nur mit --erweitert.");
    }
    if advanced {
        let mut groups = BTreeMap::new();
        for (index, item) in items.iter().enumerate() {
            let folder = item.path.parent().unwrap_or(Path::new(""));
            let name = folder.file_name().unwrap_or_default().to_string_lossy();
            let mut episode = Episode::parse(&job::stem(&item.path), &name);
            let fields = [
                (&mut episode.series, &series),
                (&mut episode.publisher, &publisher),
                (&mut episode.year, &year),
            ];
            for (field, value) in fields {
                if let Some(value) = value {
                    field.clone_from(value);
                }
            }
            let key = (folder.to_path_buf(), episode.series.to_lowercase());
            groups.entry(key).or_insert_with(Vec::new).push((index, episode));
        }
        for group in groups.values() {
            let width = match digits {
                0 => series::width(group.iter().map(|(_, episode)| episode.number.as_str())),
                digits => digits,
            };
            for (index, episode) in group {
                items[*index].name = episode.file_name(width);
            }
        }
    } else if options.retitle {
        for item in &mut items {
            let stem = job::stem(&item.path);
            let old = Title::parse(&stem);
            let guess = series.as_ref().map(|series| Title::guess(&stem, series));
            let new = Title {
                series: series.clone().unwrap_or(old.series),
                title: title.clone().or(guess).unwrap_or(old.title),
                publisher: publisher.clone().unwrap_or(old.publisher),
                year: year.clone().unwrap_or(old.year),
            };
            item.name = new.file_name();
        }
    }
    if preview {
        for item in &items {
            let old = item.path.file_name().unwrap_or_default().to_string_lossy();
            let new = item.name.clone().unwrap_or_else(|| job::stem(&item.path));
            println!("{old} → {new}.cbz");
            if options.rename {
                match job::page_names(item, &options) {
                    Ok(pages) => pages.iter().for_each(|(old, new)| println!("    {old} → {new}")),
                    Err(error) => println!("    FEHLER. {error}"),
                }
            }
        }
        return ExitCode::SUCCESS;
    }
    let (mut failed, mut before, mut after) = (0, 0, 0);
    for (number, item) in items.iter().enumerate() {
        print!("[{}/{}] {}: ", number + 1, items.len(), item.path.display());
        let _ = std::io::Write::flush(&mut std::io::stdout());
        match job::process(item, &options, &AtomicBool::new(false), &|_, _| ()) {
            Ok(Outcome::Done { output, before: b, after: a, note }) => {
                if options.retitle {
                    print!("{}, ", output.file_name().unwrap_or_default().to_string_lossy());
                }
                (before, after) = (before + b, after + a);
                println!("{}", job::comparison(b, a));
                if let Some(note) = note {
                    println!("    {note}");
                    failed += 1;
                }
            }
            Ok(Outcome::Skipped(reason)) => println!("übersprungen. {reason}"),
            Err(error) => {
                failed += 1;
                println!("FEHLER. {error}");
            }
        }
    }
    println!("{} Bücher, {} Fehler, {}", items.len(), failed, job::comparison(before, after));
    if failed > 0 { ExitCode::FAILURE } else { ExitCode::SUCCESS }
}

fn usage(error: &str) -> ExitCode {
    eprintln!("{error}\n\n{HELP}");
    ExitCode::from(2)
}
