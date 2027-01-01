//! Dasselbe wie das Fenster, für die Eingabeaufforderung und die Aufgabenplanung.

use std::path::PathBuf;
use std::process::ExitCode;
use std::sync::atomic::AtomicBool;

use konverter::job::{self, Options, Outcome};

const HELP: &str = "\
Wandelt CBR und CB7 verlustfrei in CBZ um.

Aufruf: yomibako-konverter-cli [Optionen] DATEI|ORDNER ...

  --komprimieren   Seiten verlustfrei verkleinern, auch in vorhandenen CBZ
  --webp           dabei PNG-Seiten als verlustfreies WebP speichern
  --umbenennen     Seiten nach dem Archiv benennen, auch in vorhandenen CBZ:
                   aus „Band 1.cbz“ kommen „Band 1 - 001.jpg“, „Band 1 - 002.jpg“ …
  --loeschen       Originale nach erfolgreicher Prüfung löschen
                   (sonst heißen sie danach „Name.cbr.original“)
  --ziel ORDNER    Ergebnisse dort ablegen, Originale nicht anfassen
  --hilfe          diese Hilfe";

fn main() -> ExitCode {
    let (mut options, mut inputs) = (Options::default(), Vec::new());
    let mut arguments = std::env::args_os().skip(1);
    while let Some(argument) = arguments.next() {
        match argument.to_str() {
            Some("--komprimieren") => options.compress = true,
            Some("--webp") => (options.compress, options.webp) = (true, true),
            Some("--umbenennen") => options.rename = true,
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

    let items = job::collect(&inputs, &options);
    let (mut failed, mut before, mut after) = (0, 0, 0);
    for (number, item) in items.iter().enumerate() {
        print!("[{}/{}] {}: ", number + 1, items.len(), item.path.display());
        let _ = std::io::Write::flush(&mut std::io::stdout());
        match job::process(item, &options, &AtomicBool::new(false), &|_, _| ()) {
            Ok(Outcome::Done { before: b, after: a, note, .. }) => {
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
