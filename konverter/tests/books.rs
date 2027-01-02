//! Ganze Bücher, mit den RAR-Beispielen von Yomibako.

use std::collections::BTreeMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::AtomicBool;

use konverter::archive::{self, Entry, Kind, Writer};
use konverter::job::{self, Options, Outcome};
use konverter::series::Episode;

type Files = BTreeMap<String, Vec<u8>>;

struct Folder(PathBuf);

impl Folder {
    fn new(name: &str) -> Self {
        let path = std::env::temp_dir().join(format!("konverter-{}-{name}", std::process::id()));
        let _ = fs::remove_dir_all(&path);
        fs::create_dir_all(&path).unwrap();
        Self(path)
    }

    fn names(&self) -> Vec<String> {
        let entries = fs::read_dir(&self.0).unwrap();
        let mut names: Vec<_> =
            entries.map(|e| e.unwrap().file_name().into_string().unwrap()).collect();
        names.sort();
        names
    }

    fn example(&self, source: &str, name: &str) -> PathBuf {
        let data = Path::new(env!("CARGO_MANIFEST_DIR")).join("../tests/data").join(source);
        let target = self.0.join(name);
        fs::copy(data, &target).unwrap();
        target
    }
}

impl Drop for Folder {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn content(path: &Path) -> Files {
    let kind = archive::detect(path).unwrap().unwrap();
    let mut files = Files::new();
    archive::read(path, kind, &mut |entry| {
        files.insert(entry.name, entry.data);
        Ok(())
    })
    .unwrap();
    files
}

fn run(input: &Path, options: &Options) -> Vec<Result<Outcome, String>> {
    job::collect(&[input.into()], options)
        .iter()
        .map(|item| job::process(item, options, &AtomicBool::new(false), &|_, _| ()))
        .collect()
}

fn png(seed: u32) -> Vec<u8> {
    let mut out = Vec::new();
    let mut encoder = png::Encoder::new(&mut out, 90, 120);
    encoder.set_color(png::ColorType::Rgb);
    encoder.set_compression(png::Compression::Fastest);
    let pixels: Vec<u8> = (0..90 * 120 * 3).map(|i| ((i * seed / 70) ^ (i / 99)) as u8).collect();
    encoder.write_header().unwrap().write_image_data(&pixels).unwrap();
    out
}

fn book(path: &Path, files: &[(&str, Vec<u8>)], comment: &[u8]) {
    let mut writer = Writer::create(path).unwrap();
    for (name, data) in files {
        let entry = Entry { name: name.to_string(), data: data.clone(), modified: None };
        writer.add(&entry, false).unwrap();
    }
    writer.finish(path, comment.to_vec()).unwrap();
}

fn done(results: &[Result<Outcome, String>]) -> bool {
    !results.is_empty() && results.iter().all(|r| matches!(r, Ok(Outcome::Done { note: None, .. })))
}

#[test]
fn rar_keeps_every_byte() {
    let folder = Folder::new("rar");
    for (source, name) in [("rar4-solid.rar", "Bänd 4.cbr"), ("rar5-solid.rar", "漫画 5.cbr")] {
        let old = content(&folder.example(source, name));
        assert!(old.len() >= 5 && old.contains_key("ComicInfo.xml"), "{:?}", old.keys());
        assert!(done(&run(&folder.0.join(name), &Options::default())));
        let new = folder.0.join(name).with_extension("cbz");
        assert_eq!(archive::detect(&new).unwrap(), Some(Kind::Zip));
        assert_eq!(content(&new), old);
    }
    assert_eq!(
        folder.names(),
        ["Bänd 4.cbr.original", "Bänd 4.cbz", "漫画 5.cbr.original", "漫画 5.cbz"]
    );
}

#[test]
fn split_rar() {
    for (parts, first) in [
        (&["v4.part1.rar", "v4.part2.rar", "v4.part3.rar"][..], "v4.part1.rar"),
        (&["v5.part1.rar", "v5.part2.rar", "v5.part3.rar"][..], "v5.part1.rar"),
        (&["alt.rar", "alt.r00", "alt.r01"][..], "alt.rar"),
    ] {
        let folder = Folder::new(first);
        for part in parts {
            folder.example(&format!("teile/{part}"), part);
        }
        let old = content(&folder.0.join(first));
        let options = Options { delete: true, ..Default::default() };
        assert!(done(&run(&folder.0, &options)));
        let name = format!("{}.cbz", first.split('.').next().unwrap());
        assert_eq!(folder.names(), std::slice::from_ref(&name));
        assert_eq!(content(&folder.0.join(name)), old);

        // Fehlt ein Teil, bleibt alles, wie es ist.
        let folder = Folder::new(&format!("{first}-luecke"));
        for part in [parts[0], parts[2]] {
            folder.example(&format!("teile/{part}"), part);
        }
        let before = folder.names();
        let result = run(&folder.0, &options);
        assert!(matches!(&result[..], [Err(e)] if e.contains("fehlen Teile")), "{result:?}");
        assert_eq!(folder.names(), before);
    }
}

#[test]
fn seven_zip() {
    let folder = Folder::new("7z");
    let pages = folder.0.join("seiten");
    fs::create_dir(&pages).unwrap();
    fs::write(pages.join("1.png"), png(3)).unwrap();
    fs::write(pages.join("2.png"), png(5)).unwrap();
    fs::write(pages.join("leer.txt"), "").unwrap();
    sevenz_rust2::compress_to_path(&pages, folder.0.join("a.cb7")).unwrap();
    fs::remove_dir_all(&pages).unwrap();
    assert!(done(&run(&folder.0, &Options::default())));
    let new = content(&folder.0.join("a.cbz"));
    let names: Vec<_> = new.keys().map(String::as_str).collect();
    assert_eq!(names, ["1.png", "2.png", "leer.txt"]);
    assert_eq!((&new["1.png"], &new["2.png"]), (&png(3), &png(5)));
}

#[test]
fn password_and_damage_change_nothing() {
    let folder = Folder::new("kaputt");
    folder.example("rar4-passwort.rar", "a.cbr");
    folder.example("rar5-passwort.rar", "b.cbr");
    let whole = fs::read(folder.example("rar5-solid.rar", "c.cbr")).unwrap();
    fs::write(folder.0.join("c.cbr"), &whole[..whole.len() / 2]).unwrap();
    fs::write(folder.0.join("d.cbr"), "kein Archiv").unwrap();
    let options = Options { compress: true, webp: true, delete: true, ..Default::default() };
    let errors: Vec<_> = run(&folder.0, &options).into_iter().map(|r| r.unwrap_err()).collect();
    assert!(errors[0].contains("Passwort") && errors[1].contains("Passwort"), "{errors:?}");
    assert!(errors[2].contains("beschädigt") && errors[3].contains("kein"), "{errors:?}");
    assert_eq!(folder.names(), ["a.cbr", "b.cbr", "c.cbr", "d.cbr"]);
}

#[test]
fn compress_in_place() {
    let folder = Folder::new("kleiner");
    let path = folder.0.join("a.cbz");
    let info = b"<ComicInfo/>".to_vec();
    let files = [("1.png", png(3)), ("x/2.PNG", png(5)), ("ComicInfo.xml", info.clone())];
    book(&path, &files, b"Kommentar");
    let size = fs::metadata(&path).unwrap().len();

    assert!(run(&folder.0, &Options::default()).is_empty(), "CBZ nur auf Wunsch anfassen");
    let options = Options { compress: true, ..Default::default() };
    assert!(done(&run(&folder.0, &options)));
    assert_eq!(folder.names(), ["a.cbz", "a.cbz.original"]);
    assert!(fs::metadata(&path).unwrap().len() < size);
    let new = content(&path);
    assert_eq!(new["ComicInfo.xml"], info);
    assert!(new["1.png"].len() < png(3).len() && new.contains_key("x/2.PNG"));
    assert_eq!(archive::read(&path, Kind::Zip, &mut |_| Ok(())).unwrap(), b"Kommentar");

    // Ein zweiter Lauf findet nichts mehr und legt nichts Neues an.
    let again = run(&folder.0, &options);
    assert!(matches!(&again[..], [Ok(Outcome::Skipped(_))]), "{again:?}");
    assert_eq!(folder.names(), ["a.cbz", "a.cbz.original"]);
}

#[test]
fn webp_never_changes_page_order() {
    let folder = Folder::new("webp");
    let path = folder.0.join("a.cbz");
    book(&path, &[("1.png", png(3)), ("2.png", png(5)), ("2.webp", b"andere Seite".to_vec())], b"");
    let options = Options { compress: true, webp: true, delete: true, ..Default::default() };
    assert!(done(&run(&path, &options)));
    let new = content(&path);
    let names: Vec<_> = new.keys().map(String::as_str).collect();
    assert_eq!(names, ["1.webp", "2.png", "2.webp"]);
    assert_eq!(new["2.webp"], b"andere Seite");
    assert_eq!(folder.names(), ["a.cbz"]);
}

#[test]
fn other_folder_leaves_originals_alone() {
    let (folder, target) = (Folder::new("quelle"), Folder::new("ziel"));
    fs::create_dir(folder.0.join("Serie")).unwrap();
    folder.example("rar4-solid.rar", "Serie/1.cbr");
    book(&folder.0.join("Serie/2.cbz"), &[("1.jpg", b"winzig".to_vec())], b"");
    let options = Options {
        compress: true,
        delete: true,
        target: Some(target.0.clone()),
        ..Default::default()
    };
    assert!(done(&run(&folder.0, &options)));
    let output = target.0.join(folder.0.file_name().unwrap()).join("Serie");
    assert!(output.join("1.cbz").exists() && output.join("2.cbz").exists());
    assert!(folder.0.join("Serie/1.cbr").exists() && folder.0.join("Serie/2.cbz").exists());
    // Vorhandenes wird nicht überschrieben.
    let again = run(&folder.0, &options);
    assert!(again.iter().all(|r| matches!(r, Ok(Outcome::Skipped(_)))), "{again:?}");
}

#[test]
fn wrong_extensions_and_other_archives() {
    let folder = Folder::new("endungen");
    folder.example("rar5-solid.rar", "a.cbz");
    book(&folder.0.join("b.cbr"), &[("1.png", png(3))], b"");
    book(
        &folder.0.join("programm.zip"),
        &[("icon.png", png(3)), ("a.dll", vec![1]), ("b.dll", vec![2])],
        b"",
    );
    let results = run(&folder.0, &Options::default());
    assert!(matches!(&results[2], Ok(Outcome::Skipped(_))) && done(&results[..2]), "{results:?}");
    assert_eq!(
        folder.names(),
        ["a.cbz", "a.cbz.original", "b.cbr.original", "b.cbz", "programm.zip"]
    );
    assert_eq!(archive::detect(&folder.0.join("a.cbz")).unwrap(), Some(Kind::Zip));
}

#[test]
fn cancel_leaves_no_traces() {
    let folder = Folder::new("abbruch");
    folder.example("rar5-solid.rar", "a.cbr");
    let options = Options { delete: true, ..Default::default() };
    let item = &job::collect(std::slice::from_ref(&folder.0), &options)[0];
    let cancel = AtomicBool::new(false);
    let stop = |done, _| cancel.store(done >= 2, std::sync::atomic::Ordering::Relaxed);
    assert!(job::process(item, &options, &cancel, &stop).is_err());
    assert_eq!(folder.names(), ["a.cbr"]);
}

#[test]
fn pages_are_named_after_the_archive() {
    let folder = Folder::new("namen");
    let path = folder.0.join("Bänd 1.cbz");
    let info = ("ComicInfo.xml", b"<ComicInfo/>".to_vec());
    let pages = [("b/10.jpg", b"drei".to_vec()), ("b/9.JPG", b"zwei".to_vec())];
    book(&path, &[pages[0].clone(), info, pages[1].clone(), ("a.png", png(3))], b"Kommentar");
    let options = Options { rename: true, delete: true, ..Default::default() };
    assert!(done(&run(&folder.0, &options)));
    let new = content(&path);
    let names: Vec<_> = new.keys().map(String::as_str).collect();
    assert_eq!(
        names,
        ["Bänd 1 - 001.png", "Bänd 1 - 002.JPG", "Bänd 1 - 003.jpg", "ComicInfo.xml"]
    );
    assert_eq!((&new[names[0]], &new[names[1]][..]), (&png(3), &b"zwei"[..]));
    assert_eq!(archive::read(&path, Kind::Zip, &mut |_| Ok(())).unwrap(), b"Kommentar");

    let again = run(&folder.0, &options);
    assert!(matches!(&again[..], [Ok(Outcome::Skipped(_))]), "{again:?}");
    assert_eq!(folder.names(), ["Bänd 1.cbz"]);

    // Anderer Archivname, andere Seitennamen; die Bilder werden dabei zu WebP.
    fs::rename(&path, folder.0.join("Neu.cbz")).unwrap();
    let options = Options { compress: true, webp: true, ..options };
    assert!(done(&run(&folder.0, &options)));
    let new = content(&folder.0.join("Neu.cbz"));
    assert!(new.contains_key("Neu - 001.webp") && new.contains_key("Neu - 003.jpg"), "{new:?}");
}

#[test]
fn split_rar_pages_get_the_common_name() {
    let folder = Folder::new("namen-teile");
    for part in ["v5.part1.rar", "v5.part2.rar", "v5.part3.rar"] {
        folder.example(&format!("teile/{part}"), part);
    }
    let old = content(&folder.0.join("v5.part1.rar"));
    let options = Options { rename: true, ..Default::default() };
    assert!(done(&run(&folder.0, &options)));
    let new = content(&folder.0.join("v5.cbz"));
    assert_eq!(new.len(), old.len());
    assert!(
        new.contains_key("v5 - 001.jpg") || new.contains_key("v5 - 001.png"),
        "{:?}",
        new.keys()
    );
}

#[test]
fn renamed_books_go_to_the_other_folder() {
    let (folder, target) = (Folder::new("namen-quelle"), Folder::new("namen-ziel"));
    book(&folder.0.join("a.cbz"), &[("1.jpg", b"eins".to_vec())], b"");
    book(&folder.0.join("b.cbz"), &[("b - 001.jpg", b"eins".to_vec())], b"");
    let options = Options { rename: true, target: Some(target.0.clone()), ..Default::default() };
    assert!(done(&run(&folder.0, &options)));
    let output = target.0.join(folder.0.file_name().unwrap());
    for name in ["a", "b"] {
        let new = content(&output.join(format!("{name}.cbz")));
        assert!(new.contains_key(&format!("{name} - 001.jpg")));
    }
    assert!(content(&folder.0.join("a.cbz")).contains_key("1.jpg"));
}

#[test]
fn same_size_gets_a_new_date() {
    let folder = Folder::new("datum");
    let old = std::time::UNIX_EPOCH + std::time::Duration::from_secs(1_000_000_000);
    for (name, page, kept) in [("a.cbz", "x - 001.jpg", false), ("b.cbz", "1.jpg", true)] {
        let path = folder.0.join(name);
        book(&path, &[(page, b"eins".to_vec())], b"");
        fs::File::options().write(true).open(&path).unwrap().set_modified(old).unwrap();
        let size = fs::metadata(&path).unwrap().len();
        let options = Options { rename: true, delete: true, ..Default::default() };
        assert!(done(&run(&path, &options)));
        let new = fs::metadata(&path).unwrap();
        assert_eq!(new.len() != size, kept);
        assert_eq!(new.modified().unwrap() == old, kept);
    }
}

fn retitle(path: &Path, name: &str, options: Options) -> Result<Outcome, String> {
    let options = Options { retitle: true, ..options };
    let mut items = job::collect(&[path.into()], &options);
    items[0].name = Some(name.into());
    job::process(&items[0], &options, &AtomicBool::new(false), &|_, _| ())
}

#[test]
fn a_new_archive_name_alone_only_moves_the_file() {
    let folder = Folder::new("archivname");
    let path = folder.0.join("alt.cbz");
    book(&path, &[("1.png", png(3)), ("2.png", png(5))], b"");
    let (data, date) = (fs::read(&path).unwrap(), fs::metadata(&path).unwrap().modified().unwrap());
    let name = "Asterix - Der Gallier (Ehapa, 1968)";
    assert!(done(&[retitle(&path, name, Options::default())]));
    assert_eq!(folder.names(), [format!("{name}.cbz")]);
    let new = folder.0.join(format!("{name}.cbz"));
    assert_eq!(fs::read(&new).unwrap(), data);
    assert_eq!(fs::metadata(&new).unwrap().modified().unwrap(), date);
    assert_eq!(
        retitle(&new, name, Options::default()),
        Ok(Outcome::Skipped("Heißt schon so.".into()))
    );

    // Nur Groß- und Kleinschreibung: unter Windows dieselbe Datei
    assert!(done(&[retitle(&new, &name.to_uppercase(), Options::default())]));
    assert_eq!(folder.names(), [format!("{}.cbz", name.to_uppercase())]);

    // Ein vorhandenes Buch wird nie überschrieben.
    let other = folder.0.join("anderes.cbz");
    book(&other, &[("1.png", png(9))], b"");
    let result = retitle(&other, &name.to_uppercase(), Options::default());
    assert!(matches!(result, Ok(Outcome::Skipped(reason)) if reason.contains("gibt es schon")));
    assert_eq!(folder.names().len(), 2);
}

#[test]
fn new_archive_name_with_everything_else() {
    let folder = Folder::new("archivname-alles");
    let path = folder.example("rar5-solid.rar", "scan.cbr");
    let options = Options { rename: true, compress: true, ..Default::default() };
    assert!(done(&[retitle(&path, "A - B (C, 1999)", options.clone())]));
    assert_eq!(folder.names(), ["A - B (C, 1999).cbz", "scan.cbr.original"]);
    let pages = content(&folder.0.join("A - B (C, 1999).cbz"));
    assert!(
        pages.contains_key("A - B (C, 1999) - 001.jpg")
            || pages.keys().any(|n| n.starts_with("A - B (C, 1999) - 001."))
    );

    // Wird es nicht kleiner, zieht das Original um, statt doppelt dazuliegen.
    let small = folder.0.join("A - B (C, 1999).cbz");
    let options = Options { compress: true, ..Default::default() };
    assert!(done(&[retitle(&small, "D", options)]));
    assert_eq!(folder.names(), ["D.cbz", "scan.cbr.original"]);

    // Im Zielordner liegt eine Kopie, das Original behält seinen Namen.
    let target = folder.0.join("neu");
    let options = Options { target: Some(target.clone()), ..Default::default() };
    assert!(done(&[retitle(&folder.0.join("D.cbz"), "E", options)]));
    assert!(target.join("E.cbz").exists() && folder.0.join("D.cbz").exists());
}

#[test]
fn the_preview_shows_what_really_happens() {
    let folder = Folder::new("vorschau");
    let path = folder.0.join("serie 3 - titel.cbz");
    book(
        &path,
        &[("b/2.png", png(3)), ("b/10.png", png(5)), ("a/1.png", png(7)), ("x.txt", b"x".into())],
        b"",
    );
    let options = Options { rename: true, retitle: true, ..Default::default() };
    let mut items = job::collect(&[path], &options);
    items[0].name = Episode::parse("serie 3 - titel", "").file_name(2);
    let preview = job::page_names(&items[0], &options).unwrap();
    let old: Vec<&str> = preview.iter().map(|(old, _)| old.as_str()).collect();
    assert_eq!(old, ["a/1.png", "b/2.png", "b/10.png"]);
    assert_eq!(folder.names(), ["serie 3 - titel.cbz"]); // noch nichts geändert

    assert!(done(&[job::process(&items[0], &options, &AtomicBool::new(false), &|_, _| ())]));
    let new = content(&folder.0.join("serie - 03 - titel.cbz"));
    let mut expected: Vec<String> = preview.into_iter().map(|(_, new)| new).collect();
    expected.push("x.txt".into());
    assert_eq!(new.keys().cloned().collect::<Vec<_>>(), expected);
}
