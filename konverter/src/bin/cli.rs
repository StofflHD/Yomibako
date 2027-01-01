//! Dasselbe wie das Fenster, für die Eingabeaufforderung und die Aufgabenplanung.

use std::path::PathBuf;
use std::process::ExitCode;
use std::sync::atomic::AtomicBool;

use konverter::job::{self, Options, Outcome};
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
  --loeschen       Originale nach erfolgreicher Prüfung löschen
                   (sonst heißen sie danach „Name.cbr.original“)
  --ziel ORDNER    Ergebnisse dort ablegen, Originale nicht anfassen
  --hilfe          diese Hilfe";

fn main() -> ExitCode {
    let (mut options, mut inputs) = (Options::default(), Vec::new());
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
    if options.retitle {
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
