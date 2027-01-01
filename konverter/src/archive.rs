//! Liest RAR (4 und 5, auch solide und mehrteilig), 7-Zip und ZIP, schreibt CBZ.

use std::collections::HashMap;
use std::fs::{self, File};
use std::io::{self, BufReader, BufWriter, Read, Write};
use std::path::{Path, PathBuf};

use sevenz_rust2::{ArchiveReader, Password};
use unrar_sys::{
    ERAR_BAD_PASSWORD, ERAR_EOPEN, ERAR_EREFERENCE, ERAR_MISSING_PASSWORD, ERAR_NO_MEMORY,
};
use zip::write::SimpleFileOptions;
use zip::{CompressionMethod, DateTime, ZipArchive, ZipWriter};

use crate::rar;

pub type Result<T> = std::result::Result<T, String>;

const PASSWORD: &str = "Das Archiv ist mit einem Passwort geschützt.";
const DAMAGED: &str = "Das Archiv ist beschädigt.";
const PARTS: &str = "Von diesem mehrteiligen Archiv fehlen Teile.";
/// Ab dieser Größe braucht ein Eintrag das ZIP64-Format.
const ZIP64: usize = 0xF000_0000;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    Rar,
    SevenZip,
    Zip,
}

pub struct Entry {
    pub name: String,
    pub data: Vec<u8>,
    pub modified: Option<DateTime>,
}

/// Erkennt das Format am Inhalt: Viele CBR sind in Wahrheit ZIP und umgekehrt.
pub fn detect(path: &Path) -> Result<Option<Kind>> {
    let mut magic = Vec::new();
    let file = File::open(path).map_err(|e| format!("Die Datei ist nicht lesbar: {e}"))?;
    file.take(8).read_to_end(&mut magic).map_err(|e| format!("Die Datei ist nicht lesbar: {e}"))?;
    Ok(if magic.starts_with(b"Rar!\x1a\x07") {
        Some(Kind::Rar)
    } else if magic.starts_with(b"7z\xbc\xaf\x27\x1c") {
        Some(Kind::SevenZip)
    } else if magic.starts_with(b"PK\x03\x04") {
        Some(Kind::Zip)
    } else {
        None
    })
}

/// „x.part2.rar“ → („x“, 2)
pub fn part(name: &str) -> Option<(&str, u32)> {
    let (stem, extension) = name.rsplit_once('.')?;
    if !["rar", "cbr"].contains(&extension.to_lowercase().as_str()) {
        return None;
    }
    let (base, number) = stem.rsplit_once('.')?;
    let digits = number.get(4..).filter(|_| number.to_lowercase().starts_with("part"))?;
    Some((base, digits.parse().ok()?))
}

/// „x.r07“ → („x“, 7)
fn old_part(name: &str) -> Option<(&str, u32)> {
    let (base, extension) = name.rsplit_once('.')?;
    let digits = extension.strip_prefix(['r', 'R']).filter(|d| d.len() == 2)?;
    Some((base, digits.parse().ok()?))
}

/// Alle Dateien, aus denen das Archiv besteht, der erste Teil zuerst.
pub fn volumes(path: &Path, kind: Kind) -> Result<Vec<PathBuf>> {
    if kind != Kind::Rar {
        return Ok(vec![path.into()]);
    }
    if !rar::Archive::open(path, true).map_err(rar_error)?.multipart {
        return Ok(vec![path.into()]);
    }
    let name = path.file_name().unwrap_or_default().to_string_lossy().into_owned();
    let (base, new_style, first) = match part(&name) {
        Some((_, number)) if number != 1 => {
            return Err("Das ist nicht der erste Teil des Archivs.".into());
        }
        Some((base, _)) => (base, true, 2),
        None => (name.rsplit_once('.').map_or(name.as_str(), |n| n.0), false, 0),
    };
    let mut found = Vec::new();
    for entry in fs::read_dir(path.parent().unwrap_or(Path::new("."))).map_err(|e| e.to_string())? {
        let entry = entry.map_err(|e| e.to_string())?;
        let other = entry.file_name().to_string_lossy().into_owned();
        let parsed = if new_style { part(&other) } else { old_part(&other) };
        if let Some((other_base, number)) = parsed
            && number >= first
            && other_base.to_lowercase() == base.to_lowercase()
        {
            found.push((number, entry.path()));
        }
    }
    found.sort();
    if found.is_empty() || !found.iter().map(|f| f.0).eq(first..first + found.len() as u32) {
        return Err(PARTS.into());
    }
    Ok([path.into()].into_iter().chain(found.into_iter().map(|f| f.1)).collect())
}

fn rar_error(error: rar::Error) -> String {
    match error.code {
        ERAR_MISSING_PASSWORD | ERAR_BAD_PASSWORD => PASSWORD.into(),
        ERAR_EOPEN if error.opening => "Die Datei lässt sich nicht öffnen.".into(),
        ERAR_EOPEN => PARTS.into(),
        ERAR_EREFERENCE => "Archive mit Verweisen auf andere Dateien gehen nicht.".into(),
        ERAR_NO_MEMORY => "Der Arbeitsspeicher reicht für dieses Archiv nicht aus.".into(),
        _ => DAMAGED.into(),
    }
}

fn seven_zip_error(error: sevenz_rust2::Error) -> String {
    use sevenz_rust2::Error::*;
    match error {
        PasswordRequired | MaybeBadPassword(_) => PASSWORD.into(),
        UnsupportedCompressionMethod(method) => {
            format!("Dieses Kompressionsverfahren wird nicht unterstützt: {method}")
        }
        Io(e, _) if e.kind() == io::ErrorKind::Interrupted => e.to_string(),
        _ => DAMAGED.into(),
    }
}

fn zip_error(error: zip::result::ZipError) -> String {
    use zip::result::ZipError::UnsupportedArchive;
    match error {
        UnsupportedArchive(e) if e.to_string().to_lowercase().contains("password") => {
            PASSWORD.into()
        }
        UnsupportedArchive(e) => format!("Dieses ZIP-Archiv wird nicht unterstützt: {e}"),
        _ => DAMAGED.into(),
    }
}

fn open_zip(path: &Path) -> Result<ZipArchive<BufReader<File>>> {
    let file = File::open(path).map_err(|e| e.to_string())?;
    let archive = ZipArchive::new(BufReader::new(file)).map_err(zip_error)?;
    if archive.has_duplicate_names() {
        return Err("Im Archiv kommt ein Dateiname doppelt vor.".into());
    }
    Ok(archive)
}

/// RAR unter Windows liefert Namen mit „\“. Absolute Pfade und „..“ haben im CBZ nichts verloren.
fn clean(name: &str) -> String {
    let parts = name.split(['/', '\\']).filter(|p| !["", ".", ".."].contains(p));
    parts.collect::<Vec<_>>().join("/")
}

/// Namen aller Dateien, ohne etwas zu entpacken.
pub fn names(path: &Path, kind: Kind) -> Result<Vec<String>> {
    match kind {
        Kind::Rar => {
            let mut archive = rar::Archive::open(path, true).map_err(rar_error)?;
            let mut names = Vec::new();
            while let Some(header) = archive.next().map_err(rar_error)? {
                if header.encrypted {
                    return Err(PASSWORD.into());
                }
                if !header.directory {
                    names.push(clean(&header.name));
                }
                archive.skip().map_err(rar_error)?;
            }
            Ok(names)
        }
        Kind::SevenZip => {
            let archive = sevenz_rust2::Archive::open(path).map_err(seven_zip_error)?;
            let files = archive.files.iter().filter(|f| !f.is_directory && !f.is_anti_item);
            Ok(files.map(|f| clean(&f.name)).collect())
        }
        Kind::Zip => {
            let archive = open_zip(path)?;
            let names = archive.file_names().map(|n| n.map(|n| n.into_owned()));
            let names = names.collect::<std::result::Result<Vec<_>, _>>().map_err(zip_error)?;
            Ok(names.into_iter().filter(|n| !n.ends_with('/')).collect())
        }
    }
}

/// Gibt jede Datei des Archivs der Reihe nach an `sink`. Die Prüfsummen prüfen die Bibliotheken.
/// Zurück kommt der Kommentar des Archivs; manche Programme legen dort Metadaten ab.
pub fn read(path: &Path, kind: Kind, sink: &mut dyn FnMut(Entry) -> Result<()>) -> Result<Vec<u8>> {
    match kind {
        Kind::Rar => {
            let mut archive = rar::Archive::open(path, false).map_err(rar_error)?;
            while let Some(header) = archive.next().map_err(rar_error)? {
                if header.directory {
                    archive.skip().map_err(rar_error)?;
                    continue;
                }
                let data = archive.read().map_err(rar_error)?;
                if data.len() as u64 != header.size {
                    return Err(DAMAGED.into());
                }
                let (date, time) = ((header.time >> 16) as u16, header.time as u16);
                let modified = DateTime::try_from_msdos(date, time).ok();
                sink(Entry { name: clean(&header.name), data, modified })?;
            }
            Ok(Vec::new())
        }
        Kind::SevenZip => {
            let mut archive =
                ArchiveReader::open(path, Password::empty()).map_err(seven_zip_error)?;
            let mut stopped = None;
            let result = archive.for_each_entries(|entry, reader| {
                if entry.is_directory || entry.is_anti_item {
                    return Ok(true);
                }
                let mut data = Vec::new();
                reader.read_to_end(&mut data)?;
                let modified = entry
                    .has_last_modified_date
                    .then(|| dos_time(u64::from(entry.last_modified_date)))
                    .flatten();
                match sink(Entry { name: clean(&entry.name), data, modified }) {
                    Ok(()) => Ok(true),
                    Err(error) => {
                        stopped = Some(error);
                        Ok(false)
                    }
                }
            });
            if let Some(error) = stopped {
                return Err(error);
            }
            result.map_err(seven_zip_error)?;
            Ok(Vec::new())
        }
        Kind::Zip => {
            let mut archive = open_zip(path)?;
            for index in 0..archive.len() {
                let mut file = archive.by_index(index).map_err(zip_error)?;
                if file.is_dir() {
                    continue;
                }
                let name = file.name().map_err(zip_error)?.into_owned();
                let modified = file.last_modified();
                let mut data = Vec::new();
                file.read_to_end(&mut data).map_err(|_| DAMAGED)?;
                sink(Entry { name, data, modified })?;
            }
            Ok(archive.comment().to_vec())
        }
    }
}

/// Windows-Zeit (100 ns seit 1601, UTC) als ZIP-Zeit.
fn dos_time(ticks: u64) -> Option<DateTime> {
    let seconds = ticks / 10_000_000;
    let (days, rest) = ((seconds / 86_400) as i64, seconds % 86_400);
    // Tage seit dem 1. März 0000, dann nach Howard Hinnants „civil_from_days“
    let z = days - 134_774 + 719_468;
    let (era, day_of_era) = (z.div_euclid(146_097), z.rem_euclid(146_097));
    let year_of_era =
        (day_of_era - day_of_era / 1460 + day_of_era / 36_524 - day_of_era / 146_096) / 365;
    let day_of_year = day_of_era - (365 * year_of_era + year_of_era / 4 - year_of_era / 100);
    let shifted = (5 * day_of_year + 2) / 153;
    let day = day_of_year - (153 * shifted + 2) / 5 + 1;
    let month = if shifted < 10 { shifted + 3 } else { shifted - 9 };
    let year = year_of_era + era * 400 + i64::from(month <= 2);
    DateTime::from_date_and_time(
        year.try_into().ok()?,
        month as u8,
        day as u8,
        (rest / 3600) as u8,
        (rest / 60 % 60) as u8,
        (rest % 60) as u8,
    )
    .ok()
}

/// Schreibt ein CBZ und merkt sich, was danach darin stehen muss.
pub struct Writer {
    zip: ZipWriter<BufWriter<File>>,
    expected: HashMap<String, (u32, u64)>,
}

impl Writer {
    pub fn create(path: &Path) -> Result<Self> {
        let file = File::create(path).map_err(write_error)?;
        Ok(Self { zip: ZipWriter::new(BufWriter::new(file)), expected: HashMap::new() })
    }

    /// Bilder sind schon komprimiert und kommen unverändert hinein, alles andere wird gepackt.
    pub fn add(&mut self, entry: &Entry, packed: bool) -> Result<()> {
        let seen = (crc32fast::hash(&entry.data), entry.data.len() as u64);
        if self.expected.insert(entry.name.clone(), seen).is_some() {
            return Err(format!("Im Archiv kommt ein Dateiname doppelt vor: {}", entry.name));
        }
        let options = SimpleFileOptions::default()
            .large_file(entry.data.len() >= ZIP64)
            .last_modified_time(entry.modified.unwrap_or_default());
        let options = if packed {
            options.compression_method(CompressionMethod::Deflated).compression_level(Some(9))
        } else {
            options.compression_method(CompressionMethod::Stored)
        };
        self.zip.start_file(entry.name.as_str(), options).map_err(|e| write_error(e.into()))?;
        self.zip.write_all(&entry.data).map_err(write_error)
    }

    /// Schließt die Datei ab, liest sie noch einmal von der Platte und vergleicht jeden Eintrag.
    pub fn finish(mut self, path: &Path, comment: Vec<u8>) -> Result<()> {
        self.zip.set_raw_comment(comment.into()).map_err(|e| write_error(e.into()))?;
        let buffer = self.zip.finish().map_err(|e| write_error(e.into()))?;
        let file = buffer.into_inner().map_err(|e| write_error(e.into_error()))?;
        file.sync_all().map_err(write_error)?;
        drop(file);

        let mut found = 0;
        read(path, Kind::Zip, &mut |entry| {
            found += 1;
            let seen = (crc32fast::hash(&entry.data), entry.data.len() as u64);
            if self.expected.get(&entry.name) == Some(&seen) { Ok(()) } else { Err(String::new()) }
        })
        .and_then(|_| if found == self.expected.len() { Ok(()) } else { Err(String::new()) })
        .map_err(|_| "Die Prüfung der neuen Datei ist fehlgeschlagen.".into())
    }
}

fn write_error(error: io::Error) -> String {
    match error.kind() {
        io::ErrorKind::StorageFull => "Auf dem Laufwerk ist kein Platz mehr.".into(),
        io::ErrorKind::PermissionDenied => {
            "In den Zielordner darf nicht geschrieben werden.".into()
        }
        _ => format!("Die neue Datei lässt sich nicht schreiben: {error}"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn part_names() {
        assert_eq!(part("Band 1.part02.rar"), Some(("Band 1", 2)));
        assert_eq!(part("x.PART1.CBR"), Some(("x", 1)));
        assert_eq!(part("x.partei.rar"), None);
        assert_eq!(part("Däté.rar"), None);
        assert_eq!(part("a.ééé.rar"), None);
        assert_eq!(old_part("x.r07"), Some(("x", 7)));
        assert_eq!(old_part("x.rar"), None);
    }

    #[test]
    fn names_stay_inside() {
        assert_eq!(clean("..\\a\\/b/../c.jpg"), "a/b/c.jpg");
    }

    #[test]
    fn windows_time() {
        // 2024-02-29 12:34:56 UTC
        let time = dos_time((1_709_210_096 + 11_644_473_600) * 10_000_000).unwrap();
        assert_eq!((time.year(), time.month(), time.day()), (2024, 2, 29));
        assert_eq!((time.hour(), time.minute(), time.second()), (12, 34, 56));
    }
}
