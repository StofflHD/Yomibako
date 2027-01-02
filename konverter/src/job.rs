//! Sucht Bücher zusammen und verarbeitet eins nach dem anderen.
//!
//! Regel: Ein Original wird erst angefasst, wenn die neue Datei vollständig geschrieben,
//! wieder eingelesen und Eintrag für Eintrag verglichen ist.

use std::fs::{self, File};
use std::panic::{AssertUnwindSafe, catch_unwind};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};

use rayon::prelude::*;

use crate::archive::{self, Entry, Kind, Result, Writer};
use crate::image::{self, Format};
use crate::names;

/// Diese Endungen sind sicher Bücher, die übrigen nur, wenn überwiegend Bilder darin sind.
const COMICS: [&str; 3] = ["cbz", "cbr", "cb7"];
const ARCHIVES: [&str; 3] = ["zip", "rar", "7z"];
/// Dieselben Bildarten wie im Reader (yomibako/archive.py)
const IMAGES: [&str; 6] = ["jpg", "jpeg", "png", "webp", "gif", "avif"];
/// So viel wird höchstens auf einmal im Speicher gehalten, bevor geschrieben wird.
const BATCH: usize = 192 * 1024 * 1024;

#[derive(Clone, Debug, Default)]
pub struct Options {
    /// Seiten verlustfrei verkleinern; ohne dies und `rename` bleiben CBZ unberührt.
    pub compress: bool,
    /// PNG-Seiten als verlustfreies WebP speichern
    pub webp: bool,
    /// Seiten nach dem Archiv benennen: „Band 1 - 001.jpg“
    pub rename: bool,
    /// Archive bekommen den Namen aus `Item::name`.
    pub retitle: bool,
    /// Originale nach erfolgreicher Prüfung löschen statt umbenennen
    pub delete: bool,
    /// Anderer Zielordner; die Originale bleiben dann unberührt.
    pub target: Option<PathBuf>,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Item {
    pub path: PathBuf,
    /// Unterordner im Zielordner
    pub folder: PathBuf,
    /// Neuer Name ohne Endung; None behält den alten.
    pub name: Option<String>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum Outcome {
    Done { output: PathBuf, before: u64, after: u64, note: Option<String> },
    Skipped(String),
}

fn extension(path: &Path) -> String {
    path.extension().unwrap_or_default().to_string_lossy().to_lowercase()
}

fn is_image(name: &str) -> bool {
    let file = name.rsplit('/').next().unwrap_or(name);
    !file.starts_with('.')
        && !name.split('/').any(|p| p == "__MACOSX")
        && IMAGES.contains(&extension(Path::new(file)).as_str())
}

/// Alle Bücher in den angegebenen Dateien und Ordnern, samt Unterordnern.
pub fn collect(inputs: &[PathBuf], options: &Options) -> Vec<Item> {
    let mut found = Vec::new();
    for input in inputs {
        // Ein abschließender Strich oder „.“ ergäbe sonst keinen Ordnernamen.
        let input = &std::path::absolute(input).unwrap_or(input.clone());
        if input.is_dir() {
            let name = input.file_name().map(PathBuf::from).unwrap_or_default();
            visit(input, &name, options, &mut found);
        } else if input.is_file() && wanted(input, options) {
            found.push(Item { path: input.clone(), folder: PathBuf::new(), name: None });
        }
    }
    let mut seen = std::collections::HashSet::new();
    found.retain(|item| seen.insert(item.path.clone()));
    found
}

fn visit(directory: &Path, folder: &Path, options: &Options, found: &mut Vec<Item>) {
    let own_output = options.target.as_ref().is_some_and(|target| {
        matches!((target.canonicalize(), directory.canonicalize()), (Ok(a), Ok(b)) if a == b)
    });
    if own_output {
        return;
    }
    let Ok(entries) = fs::read_dir(directory) else { return };
    let mut entries: Vec<_> = entries.flatten().collect();
    entries.sort_by_key(|e| e.file_name());
    for entry in entries {
        let name = entry.file_name().to_string_lossy().into_owned();
        let Ok(kind) = entry.file_type() else { continue };
        // Papierkörbe und Verwaltungsordner von NAS-Systemen, wie in Yomibako
        if name.starts_with(['.', '@', '$']) || name.starts_with("#recycle") || name == "__MACOSX" {
            continue;
        }
        if kind.is_dir() {
            visit(&entry.path(), &folder.join(&name), options, found);
        } else if kind.is_file() && wanted(&entry.path(), options) {
            found.push(Item { path: entry.path(), folder: folder.into(), name: None });
        }
    }
}

fn wanted(path: &Path, options: &Options) -> bool {
    let extension = extension(path);
    if !COMICS.contains(&extension.as_str()) && !ARCHIVES.contains(&extension.as_str()) {
        return false;
    }
    // Ein CBZ ist schon fertig, außer es ist in Wahrheit ein umbenanntes RAR.
    if extension == "cbz"
        && !options.compress
        && !options.rename
        && !options.retitle
        && !matches!(archive::detect(path), Ok(Some(Kind::Rar | Kind::SevenZip)))
    {
        return false;
    }
    // Spätere Teile gehören zum ersten. Fehlt der, wird beim Verarbeiten der Grund genannt.
    let name = path.file_name().unwrap_or_default().to_string_lossy();
    match archive::part(&name) {
        Some((base, number)) if number > 1 => {
            let digits = name.len() - base.len() - ".part.rar".len();
            let end = &name[name.len() - 4..];
            !(1..=digits.max(1))
                .any(|width| path.with_file_name(format!("{base}.part{:0width$}{end}", 1)).exists())
        }
        _ => true,
    }
}

/// Löscht die angefangene Datei, wenn etwas schiefgeht oder abgebrochen wird.
struct Temporary(PathBuf);

impl Drop for Temporary {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}

pub fn process(
    item: &Item,
    options: &Options,
    cancel: &AtomicBool,
    progress: &(dyn Fn(usize, usize) + Sync),
) -> Result<Outcome> {
    // Eine beschädigte Datei darf die übrigen nicht aufhalten.
    catch_unwind(AssertUnwindSafe(|| run(item, options, cancel, progress)))
        .unwrap_or_else(|_| Err("Das Archiv ist beschädigt.".into()))
}

fn run(
    item: &Item,
    options: &Options,
    cancel: &AtomicBool,
    progress: &(dyn Fn(usize, usize) + Sync),
) -> Result<Outcome> {
    let source = &item.path;
    let Some(kind) = archive::detect(source)? else {
        return Err("Das ist kein RAR-, 7-Zip- oder ZIP-Archiv.".into());
    };
    let volumes = archive::volumes(source, kind)?;
    let names = archive::names(source, kind)?;
    let images = names.iter().filter(|n| is_image(n)).count();
    if images == 0 {
        return Ok(Outcome::Skipped("Keine Bilder darin.".into()));
    }
    let extension = extension(source);
    if ARCHIVES.contains(&extension.as_str()) && images * 2 < names.len() {
        return Ok(Outcome::Skipped("Überwiegend andere Dateien, wohl kein Buch.".into()));
    }
    let mut before = 0;
    for volume in &volumes {
        before += fs::metadata(volume).map_err(|e| e.to_string())?.len();
    }
    let output = output_path(item, options)?;
    let in_place = same_file(&output, source);
    let title = output.file_stem().unwrap_or_default().to_string_lossy();
    let renamed =
        if options.rename { names::plan(&names, &title, is_image) } else { Default::default() };
    let new_name = |old: &str| renamed.get(old).cloned().unwrap_or_else(|| old.into());
    let new_names: Vec<String> = names.iter().map(|n| new_name(n)).collect();
    // Nur kleiner machen, oder auch Namen oder Format ändern?
    let only_shrink = kind == Kind::Zip && extension == "cbz" && new_names == names;
    // Unter Windows ist „asterix.cbz“ dieselbe Datei wie „Asterix.cbz“.
    let moves = source.file_name() != output.file_name();
    if only_shrink && in_place && !moves && !options.compress {
        return Ok(Outcome::Skipped("Heißt schon so.".into()));
    }
    if output.exists() && !in_place {
        return Ok(Outcome::Skipped(format!(
            "„{}“ gibt es schon.",
            output.file_name().unwrap_or_default().to_string_lossy()
        )));
    }
    // Ändert sich nur der Name des Archivs, wird es nicht neu geschrieben. Yomibako erkennt es
    // dann an Größe und Datum wieder und behält Lesestand und Lesezeichen.
    let only_move = || {
        fs::rename(source, &output).map_err(|e| format!("Umbenennen nicht möglich: {e}"))?;
        Ok(Outcome::Done { output: output.clone(), before, after: before, note: None })
    };
    if only_shrink && moves && !options.compress && options.target.is_none() {
        return only_move();
    }

    let mut temporary = output.clone().into_os_string();
    temporary.push(".teil");
    let temporary = Temporary(temporary.into());
    let mut writer = Writer::create(&temporary.0)?;
    let mut batch: Vec<Entry> = Vec::new();
    let (mut size, mut done) = (0, 0);

    let mut flush = |batch: &mut Vec<Entry>| -> Result<()> {
        if options.compress {
            batch.par_iter_mut().for_each(|entry| {
                if !cancel.load(Ordering::Relaxed) && is_image(&entry.name) {
                    shrink(entry, options.webp, &new_names);
                }
            });
        }
        for entry in batch.drain(..) {
            stop_if(cancel)?;
            writer.add(&entry, !is_image(&entry.name))?;
            done += 1;
            progress(done, names.len());
        }
        Ok(())
    };
    // Genug Seiten sammeln, damit alle Kerne zu tun haben, aber nicht das ganze Buch.
    let pages = if options.compress { rayon::current_num_threads() * 2 } else { 1 };
    let comment = archive::read(source, kind, &mut |mut entry| {
        stop_if(cancel)?;
        entry.name = new_name(&entry.name);
        size += entry.data.len();
        batch.push(entry);
        if batch.len() >= pages || size >= BATCH {
            size = 0;
            flush(&mut batch)?;
        }
        Ok(())
    })?;
    flush(&mut batch)?;
    if done != names.len() {
        return Err("Das Archiv ist beschädigt.".into());
    }
    writer.finish(&temporary.0, comment)?;
    stop_if(cancel)?;

    let after = fs::metadata(&temporary.0).map_err(|e| e.to_string())?.len();
    if only_shrink && after >= before {
        if options.target.is_none() && moves {
            return only_move();
        }
        if in_place {
            return Ok(Outcome::Skipped("Schon so klein wie möglich.".into()));
        }
        // Im Zielordner soll die Sammlung trotzdem vollständig sein.
        fs::copy(source, &temporary.0).map_err(|e| e.to_string())?;
    }
    let after = after.min(if only_shrink { before } else { after });
    // Das Datum der Datei behalten, das Sortieren im Explorer bleibt so sinnvoll. Ist auch die
    // Größe gleich, würde Yomibako die neuen Namen darin aber nicht bemerken.
    let unnoticed = after == before && new_names != names;
    if !unnoticed && let Ok(modified) = fs::metadata(source).and_then(|m| m.modified()) {
        let _ =
            File::options().write(true).open(&temporary.0).and_then(|f| f.set_modified(modified));
    }
    let note = replace(&temporary.0, &output, &volumes, in_place, options)?;
    Ok(Outcome::Done { output, before, after, note })
}

fn stop_if(cancel: &AtomicBool) -> Result<()> {
    if cancel.load(Ordering::Relaxed) { Err("Abgebrochen.".into()) } else { Ok(()) }
}

fn shrink(entry: &mut Entry, webp: bool, names: &[String]) {
    // Umbenannt wird nur, wenn die Reihenfolge der Seiten sicher gleich bleibt.
    let stem = entry.name.rsplit_once('.').map_or("", |n| n.0);
    let is_png = entry.name.to_lowercase().ends_with(".png");
    let unique = names
        .iter()
        .filter(|n| n.to_lowercase().starts_with(&format!("{}.", stem.to_lowercase())))
        .count()
        == 1;
    if let Some((data, format)) = image::optimize(&entry.data, webp && is_png && unique) {
        entry.data = data;
        if format == Format::WebP {
            entry.name = format!("{stem}.webp");
        }
    }
}

/// Name ohne Endung; aus „Band 1.part1.rar“ wird „Band 1“.
pub fn stem(path: &Path) -> String {
    let name = path.file_name().unwrap_or_default().to_string_lossy();
    match archive::part(&name) {
        Some((base, _)) if matches!(archive::detect(path), Ok(Some(Kind::Rar))) => base.to_string(),
        _ => name.rsplit_once('.').map_or(name.as_ref(), |n| n.0).to_string(),
    }
}

/// Der Ordner, in dem das Ergebnis landet
pub fn directory(item: &Item, options: &Options) -> PathBuf {
    match &options.target {
        Some(target) => target.join(&item.folder),
        None => item.path.parent().unwrap_or(Path::new(".")).into(),
    }
}

/// Vorschau: bisherige und neue Namen der Seiten, in Lesereihenfolge. Ändert nichts.
pub fn page_names(item: &Item, options: &Options) -> Result<Vec<(String, String)>> {
    let Some(kind) = archive::detect(&item.path)? else {
        return Err("Das ist kein RAR-, 7-Zip- oder ZIP-Archiv.".into());
    };
    let names = archive::names(&item.path, kind)?;
    let plan = names::plan(&names, &new_stem(item, options), is_image);
    let mut pages: Vec<_> = plan.into_iter().map(|(old, new)| (old.to_string(), new)).collect();
    pages.sort_by(|a, b| a.1.cmp(&b.1));
    Ok(pages)
}

fn new_stem(item: &Item, options: &Options) -> String {
    match &item.name {
        Some(name) if options.retitle => name.clone(),
        _ => stem(&item.path),
    }
}

fn output_path(item: &Item, options: &Options) -> Result<PathBuf> {
    let stem = new_stem(item, options);
    let directory = directory(item, options);
    fs::create_dir_all(&directory)
        .map_err(|e| format!("Der Zielordner lässt sich nicht anlegen: {e}"))?;
    Ok(directory.join(format!("{stem}.cbz")))
}

fn same_file(a: &Path, b: &Path) -> bool {
    matches!((a.canonicalize(), b.canonicalize()), (Ok(a), Ok(b)) if a == b)
}

/// Setzt die geprüfte Datei an ihren Platz und räumt das Original weg.
fn replace(
    temporary: &Path,
    output: &Path,
    volumes: &[PathBuf],
    in_place: bool,
    options: &Options,
) -> Result<Option<String>> {
    let failed = |e: std::io::Error| format!("Die neue Datei lässt sich nicht ablegen: {e}");
    if in_place {
        if options.target.is_some() {
            return Err("Der Zielordner ist derselbe wie der Ordner des Originals.".into());
        }
        if options.delete {
            fs::rename(temporary, output).map_err(failed)?;
            return Ok(None);
        }
        let backup = backup_path(output);
        fs::rename(output, &backup).map_err(failed)?;
        if let Err(error) = fs::rename(temporary, output) {
            let _ = fs::rename(&backup, output);
            return Err(failed(error));
        }
        return Ok(None);
    }
    fs::rename(temporary, output).map_err(failed)?;
    if options.target.is_some() {
        return Ok(None);
    }
    for volume in volumes {
        let result = if options.delete {
            fs::remove_file(volume)
        } else {
            fs::rename(volume, backup_path(volume))
        };
        if let Err(error) = result {
            let verb = if options.delete { "löschen" } else { "umbenennen" };
            return Ok(Some(format!("Das Original ließ sich nicht {verb}: {error}")));
        }
    }
    Ok(None)
}

/// „Band 1.cbr.original“: Diese Endung übersieht Yomibako, es gibt also keine doppelten Bände.
fn backup_path(path: &Path) -> PathBuf {
    let candidate = |suffix: String| {
        let mut name = path.as_os_str().to_owned();
        name.push(suffix);
        PathBuf::from(name)
    };
    (1..)
        .map(|n| candidate(if n == 1 { ".original".into() } else { format!(".original{n}") }))
        .find(|p| !p.exists())
        .expect("unendlich viele Namen")
}

/// 1536000 → „1,5 MB“
pub fn readable(bytes: u64) -> String {
    let (mut value, mut unit) = (bytes as f64 / 1024.0, "KB");
    for next in ["MB", "GB", "TB"] {
        if value < 1000.0 {
            break;
        }
        (value, unit) = (value / 1024.0, next);
    }
    format!("{value:.1} {unit}").replace('.', ",")
}

/// „vorher 12,0 MB, jetzt 9,0 MB (-25 %)“
pub fn comparison(before: u64, after: u64) -> String {
    let change = (after as f64 / before.max(1) as f64 - 1.0) * 100.0;
    let sign = if change < -0.5 {
        "-"
    } else if change > 0.5 {
        "+"
    } else {
        "±"
    };
    let percent = change.abs().round();
    format!("vorher {}, jetzt {} ({sign}{percent} %)", readable(before), readable(after))
}
