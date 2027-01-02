//! Das Fenster: Dateien oder Ordner hineinziehen, Haken setzen, starten.
#![windows_subsystem = "windows"]

mod advanced;

use std::path::PathBuf;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{Receiver, channel};

use eframe::egui::{self, Color32, RichText};
use konverter::job::{self, Item, Options, Outcome};
use konverter::series::Episode;
use konverter::title::Title;

fn main() -> eframe::Result {
    let icon =
        eframe::icon_data::from_png_bytes(include_bytes!("../../frontend/public/icon-192.png"));
    let mut viewport = egui::ViewportBuilder::default()
        .with_title("Yomibako Konverter")
        .with_inner_size([860.0, 760.0])
        .with_min_inner_size([560.0, 480.0]);
    if let Ok(icon) = icon {
        viewport = viewport.with_icon(icon);
    }
    let options = eframe::NativeOptions { viewport, centered: true, ..Default::default() };
    eframe::run_native(
        "Yomibako Konverter",
        options,
        Box::new(|context| {
            load_fonts(&context.egui_ctx);
            // Auf die EXE gezogene Dateien kommen als Argumente an.
            let inputs = std::env::args_os().skip(1).map(PathBuf::from).collect();
            Ok(Box::new(App::new(inputs)))
        }),
    )
}

/// Die eingebaute Schrift kennt keine japanischen Zeichen, die von Windows schon.
fn load_fonts(context: &egui::Context) {
    let windows = std::env::var_os("WINDIR").map_or(PathBuf::from("C:\\Windows"), PathBuf::from);
    let mut fonts = egui::FontDefinitions::default();
    for (file, first) in [
        ("segoeui.ttf", true),
        ("YuGothM.ttc", false),
        ("msgothic.ttc", false),
        ("msyh.ttc", false),
        ("malgun.ttf", false),
    ] {
        let Ok(data) = std::fs::read(windows.join("Fonts").join(file)) else { continue };
        fonts.font_data.insert(file.into(), Arc::new(egui::FontData::from_owned(data)));
        let family = fonts.families.entry(egui::FontFamily::Proportional).or_default();
        family.insert(if first { 0 } else { family.len() }, file.into());
    }
    context.set_fonts(fonts);
}

enum State {
    Waiting,
    Running(usize, usize),
    Done(String),
    Note(String),
    Failed(String),
}

enum Message {
    Progress(usize, usize, usize),
    Result(usize, Result<Outcome, String>),
    Finished,
}

struct Book {
    item: Item,
    state: State,
    /// Bisheriger Name ohne Endung
    stem: String,
    /// Selbst eingetragen; sonst gilt, was sich aus dem bisherigen Namen ergibt.
    title: Option<String>,
    year: Option<String>,
    /// Für das erweiterte Umbenennen
    episode: Episode,
    problem: Option<&'static str>,
}

struct App {
    /// Erweitert umbenennen statt umwandeln
    renaming: bool,
    advanced: advanced::Advanced,
    advanced_pages: bool,
    inputs: Vec<PathBuf>,
    books: Vec<Book>,
    /// Serie, Verlag und Jahr für alle Bücher
    common: Title,
    options: Options,
    other_folder: bool,
    work: Option<(Receiver<Message>, Arc<AtomicBool>)>,
    total: (u64, u64),
    /// Es gibt Ergebnisse, die Liste wird erst mit neuen Dateien wieder geleert.
    finished: bool,
}

impl App {
    fn new(inputs: Vec<PathBuf>) -> Self {
        let options = Options { compress: true, ..Default::default() };
        let mut app = Self {
            renaming: false,
            advanced: Default::default(),
            advanced_pages: false,
            inputs,
            books: Vec::new(),
            common: Title::default(),
            options,
            other_folder: false,
            work: None,
            total: (0, 0),
            finished: false,
        };
        app.refresh();
        app
    }

    fn add(&mut self, paths: impl IntoIterator<Item = PathBuf>) {
        if self.finished {
            self.inputs.clear();
        }
        self.inputs.extend(paths);
        self.refresh();
    }

    fn refresh(&mut self) {
        self.finished = false;
        let found = job::collect(&self.inputs, &self.chosen());
        let mut old = std::mem::take(&mut self.books);
        let empty = old.is_empty();
        self.books = found
            .into_iter()
            .map(|item| {
                // Haken setzen verwirft nichts Eingetragenes.
                match old.iter().position(|book| book.item.path == item.path) {
                    Some(known) => Book { item, state: State::Waiting, ..old.swap_remove(known) },
                    None => {
                        let stem = job::stem(&item.path);
                        let year = Some(Title::parse(&stem).year).filter(|y| !y.is_empty());
                        let folder = item.path.parent().and_then(|f| f.file_name());
                        let episode =
                            Episode::parse(&stem, &folder.unwrap_or_default().to_string_lossy());
                        let (state, problem) = (State::Waiting, None);
                        Book { item, state, stem, title: None, year, episode, problem }
                    }
                }
            })
            .collect();
        if empty {
            self.common = self.known();
            for book in &mut self.books {
                book.year.take_if(|year| *year == self.common.year);
            }
        }
        if self.renaming {
            self.group();
        }
    }

    /// Serie, Verlag und Jahr, sofern sie in allen bisherigen Namen gleich lauten.
    fn known(&self) -> Title {
        let mut all = self.books.iter().map(|book| Title::parse(&book.stem));
        let Some(mut same) = all.next() else { return Title::default() };
        for other in all {
            for (value, other) in [
                (&mut same.series, other.series),
                (&mut same.publisher, other.publisher),
                (&mut same.year, other.year),
            ] {
                if *value != other {
                    value.clear();
                }
            }
        }
        same.title.clear();
        same
    }

    /// Alle Angaben zu einem Buch: eigene, sonst die für alle.
    fn details(&self, book: &Book) -> Title {
        let all = &self.common;
        let own = book.year.as_ref().filter(|year| !year.is_empty());
        // Bei einem einzelnen Buch gibt es nur das eine Feld für das Jahr.
        let year = if self.books.len() == 1 && !all.year.is_empty() { None } else { own };
        Title {
            series: all.series.clone(),
            title: book.title.clone().unwrap_or_else(|| Title::guess(&book.stem, &all.series)),
            publisher: all.publisher.clone(),
            year: year.unwrap_or(&all.year).clone(),
        }
    }

    /// Die Optionen, wie sie nach den sichtbaren Haken gelten.
    fn chosen(&self) -> Options {
        let mut options = self.options.clone();
        if self.renaming {
            options.compress = false;
            options.rename = self.advanced_pages;
            options.retitle = true;
        }
        options.webp &= options.compress;
        if !self.other_folder {
            options.target = None;
        }
        options
    }

    fn start(&mut self, context: egui::Context) {
        let (sender, receiver) = channel();
        let cancel = Arc::new(AtomicBool::new(false));
        let options = self.chosen();
        let mut left_out = Default::default();
        if self.renaming {
            left_out = self.left_out(); // die Namen stehen schon fest
        } else {
            let names: Vec<_> = self.books.iter().map(|b| self.details(b).file_name()).collect();
            for (book, name) in self.books.iter_mut().zip(names) {
                book.item.name = name;
            }
        }
        let mut items: Vec<(usize, Item)> = Vec::new();
        for (index, book) in self.books.iter_mut().enumerate() {
            book.state = match left_out.get(&index) {
                Some(reason) => State::Note(reason.to_string()),
                None => State::Waiting,
            };
            if !left_out.contains_key(&index) {
                items.push((index, book.item.clone()));
            }
        }
        self.total = (0, 0);
        self.work = Some((receiver, cancel.clone()));
        std::thread::spawn(move || {
            for (number, item) in items {
                if cancel.load(Ordering::Relaxed) {
                    break;
                }
                let report = |done, all| {
                    let _ = sender.send(Message::Progress(number, done, all));
                    context.request_repaint();
                };
                report(0, 0);
                let result = job::process(&item, &options, &cancel, &report);
                let _ = sender.send(Message::Result(number, result));
            }
            let _ = sender.send(Message::Finished);
            context.request_repaint();
        });
    }

    fn receive(&mut self) {
        let Some((receiver, _)) = &self.work else { return };
        let (mut finished, retitle) = (false, self.chosen().retitle);
        for message in receiver.try_iter() {
            match message {
                Message::Progress(item, done, all) => {
                    self.books[item].state = State::Running(done, all)
                }
                Message::Result(item, result) => {
                    self.books[item].state = match result {
                        Ok(Outcome::Done { output, before, after, note }) => {
                            self.total = (self.total.0 + before, self.total.1 + after);
                            let mut text = job::comparison(before, after);
                            if retitle {
                                let name = output.file_name().unwrap_or_default();
                                text = format!("{}, {text}", name.to_string_lossy());
                            }
                            match note {
                                Some(note) => State::Failed(format!("{text}. {note}")),
                                None => State::Done(text),
                            }
                        }
                        Ok(Outcome::Skipped(reason)) => State::Note(reason),
                        Err(error) => State::Failed(error),
                    }
                }
                Message::Finished => finished = true,
            }
        }
        if finished {
            self.work = None;
            self.finished = true;
        }
    }

    fn choices(&mut self, ui: &mut egui::Ui) {
        let before = (self.options.compress, self.options.rename, self.options.retitle);
        ui.checkbox(
            &mut self.options.compress,
            "Seiten verlustfrei verkleinern, auch in vorhandenen CBZ",
        )
        .on_hover_text(
            "JPG und PNG werden neu gepackt. Jede Seite wird danach Pixel für Pixel verglichen.",
        );
        ui.add_enabled_ui(self.options.compress, |ui| {
            ui.indent("webp", |ui| {
                ui.checkbox(
                    &mut self.options.webp,
                    "PNG als verlustfreies WebP speichern (noch kleiner)",
                )
                .on_hover_text(
                    "Die Pixel bleiben gleich, aber die Seiten sind danach keine PNG mehr.",
                );
            });
        });
        ui.checkbox(
            &mut self.options.rename,
            "Seiten nach dem Archiv benennen, auch in vorhandenen CBZ",
        )
        .on_hover_text(
            "Aus „scan_07.jpg“ in „Band 1.cbz“ wird „Band 1 - 007.jpg“. \
             Die Reihenfolge bleibt gleich, Unterordner im Archiv fallen weg.",
        );
        ui.checkbox(&mut self.options.retitle, "Archive umbenennen").on_hover_text(
            "Der Name lautet danach „SERIE - TITEL (VERLAG, ERSCHEINUNGSJAHR)“. \
             Was leer bleibt, fällt weg.",
        );
        if before != (self.options.compress, self.options.rename, self.options.retitle) {
            self.refresh(); // CBZ kommen dazu oder fallen weg
        }
        if self.options.retitle {
            ui.indent("namen", |ui| self.fields(ui));
        }
    }

    /// Wohin die Ergebnisse kommen und was aus den Originalen wird
    fn places(&mut self, ui: &mut egui::Ui) {
        ui.add_space(6.0);
        ui.horizontal(|ui| {
            ui.label("Ergebnis:");
            let before = self.other_folder;
            ui.radio_value(&mut self.other_folder, false, "neben dem Original");
            ui.radio_value(&mut self.other_folder, true, "in einem anderen Ordner");
            let clicked = self.other_folder && !before;
            let change = self.other_folder && !clicked && ui.button("Ändern…").clicked();
            if clicked || change {
                match rfd::FileDialog::new().set_title("Zielordner").pick_folder() {
                    Some(folder) => self.options.target = Some(folder),
                    None if self.options.target.is_none() => self.other_folder = false,
                    None => {}
                }
                self.refresh();
            }
        });
        match &self.options.target {
            Some(target) if self.other_folder => {
                ui.weak(format!("{}  (Originale bleiben unberührt)", target.display()));
            }
            _ => {
                ui.checkbox(
                    &mut self.options.delete,
                    "Originale nach erfolgreicher Prüfung löschen",
                );
                let chosen = self.chosen();
                let only_names = chosen.retitle
                    && !chosen.compress
                    && !chosen.rename
                    && self
                        .books
                        .iter()
                        .all(|b| b.item.path.extension().is_some_and(|e| e == "cbz"));
                ui.weak(if only_names {
                    "Nur der Dateiname ändert sich, es entsteht keine Kopie."
                } else if self.options.delete {
                    "Gelöscht wird endgültig, nicht in den Papierkorb."
                } else {
                    "Originale heißen danach zum Beispiel „Band 1.cbr.original“, Yomibako übersieht sie dann."
                });
            }
        }
    }

    fn fields(&mut self, ui: &mut egui::Ui) {
        let single = self.books.len() == 1;
        let wide = (ui.available_width() - 130.0).min(460.0);
        egui::Grid::new("felder").num_columns(2).show(ui, |ui| {
            let mut field = |label: &str, value: &mut String, width: f32| {
                let label = ui.label(label);
                let edit = egui::TextEdit::singleline(value).desired_width(width);
                let changed = ui.add(edit).labelled_by(label.id).changed();
                ui.end_row();
                changed
            };
            field("Serie", &mut self.common.series, wide);
            if single {
                let book = &mut self.books[0];
                let guess = || Title::guess(&book.stem, &self.common.series);
                let mut title = book.title.clone().unwrap_or_else(guess);
                if field("Titel", &mut title, wide) {
                    book.title = Some(title);
                }
            }
            field("Verlag", &mut self.common.publisher, wide);
            if field("Erscheinungsjahr", &mut self.common.year, 60.0) {
                only_year(&mut self.common.year);
            }
        });
        if !single {
            ui.weak("Gilt für alle Bücher. Titel und abweichende Jahre stehen in der Liste.");
        }
    }

    fn list(&mut self, ui: &mut egui::Ui) {
        let (retitle, idle) = (self.options.retitle, self.work.is_none());
        let editable = retitle && !self.finished && self.books.len() > 1;
        let line = ui.text_style_height(&egui::TextStyle::Body);
        let height = line * 2.0 + 8.0 + if editable { line + 12.0 } else { 0.0 };
        egui::ScrollArea::vertical().auto_shrink(false).show_rows(
            ui,
            height,
            self.books.len(),
            |ui, rows| {
                for index in rows {
                    let details = self.details(&self.books[index]);
                    let Book { item, state, title, year, .. } = &mut self.books[index];
                    ui.allocate_ui(egui::vec2(ui.available_width(), height), |ui| {
                        ui.vertical(|ui| {
                            ui.spacing_mut().item_spacing.y = 1.0;
                            let name = item.path.file_name().unwrap_or_default().to_string_lossy();
                            ui.add(egui::Label::new(RichText::new(name).strong()).truncate())
                                .on_hover_text(item.path.display().to_string());
                            if editable {
                                ui.add_enabled_ui(idle, |ui| {
                                    ui.push_id(&item.path, |ui| {
                                        row_fields(ui, &details, title, year, &self.common.year);
                                    });
                                });
                            }
                            let text = match state {
                                State::Waiting if retitle => match details.file_name() {
                                    Some(name) => RichText::new(format!("wird zu {name}.cbz")),
                                    None => RichText::new("behält seinen Namen").weak(),
                                },
                                state => state_text(state, ui),
                            };
                            let full = text.text().to_owned();
                            ui.add(egui::Label::new(text).truncate()).on_hover_text(full);
                        });
                    });
                }
            },
        );
    }

    fn footer(&mut self, ui: &mut egui::Ui) {
        ui.add_space(8.0);
        let ended =
            self.books.iter().filter(|b| !matches!(b.state, State::Waiting | State::Running(..)));
        let failed = self.books.iter().filter(|b| matches!(b.state, State::Failed(_))).count();
        let (ended, all) = (ended.count(), self.books.len());
        ui.horizontal(|ui| {
            if let Some((_, cancel)) = &self.work {
                let stopping = cancel.load(Ordering::Relaxed);
                if ui.add_enabled(!stopping, egui::Button::new("Abbrechen")).clicked() {
                    cancel.store(true, Ordering::Relaxed);
                }
                let part = self.books.iter().find_map(|b| match b.state {
                    State::Running(done, all) if all > 0 => Some(done as f32 / all as f32),
                    _ => None,
                });
                let share = (ended as f32 + part.unwrap_or(0.0)) / all.max(1) as f32;
                ui.add(egui::ProgressBar::new(share).text(format!("{ended} von {all}")));
            } else {
                let ready = all > 0 && !self.finished;
                let button = egui::Button::new(RichText::new("Starten").strong())
                    .min_size(egui::vec2(110.0, 30.0));
                if ui.add_enabled(ready, button).clicked() {
                    self.start(ui.ctx().clone());
                }
                if self.finished {
                    let mut text = match self.total {
                        (0, _) => "Nichts geändert".into(),
                        (before, after) => job::comparison(before, after),
                    };
                    if failed > 0 {
                        text = format!("{text}, {failed} mit Fehler");
                    }
                    ui.label(text);
                } else if all > 0 {
                    ui.label(if all == 1 { "1 Buch".into() } else { format!("{all} Bücher") });
                }
            }
        });
        ui.add_space(8.0);
    }
}

/// Grün und Rot, auf hellem wie auf dunklem Grund lesbar
fn colors(ui: &egui::Ui) -> (Color32, Color32) {
    if ui.visuals().dark_mode {
        (Color32::from_rgb(110, 200, 130), Color32::from_rgb(240, 120, 110))
    } else {
        (Color32::from_rgb(30, 120, 60), Color32::from_rgb(180, 40, 30))
    }
}

fn state_text(state: &State, ui: &egui::Ui) -> RichText {
    let (green, red) = colors(ui);
    match state {
        State::Waiting => RichText::new("wartet").weak(),
        State::Running(_, 0) => RichText::new("wird gelesen …"),
        State::Running(done, all) => RichText::new(format!("Datei {done} von {all}")),
        State::Done(text) => RichText::new(format!("Fertig: {text}")).color(green),
        State::Note(text) => RichText::new(text.as_str()).weak(),
        State::Failed(text) => RichText::new(text.as_str()).color(red),
    }
}

/// Titel und Jahr eines Buchs in der Liste
fn row_fields(
    ui: &mut egui::Ui,
    details: &Title,
    title: &mut Option<String>,
    year: &mut Option<String>,
    common_year: &str,
) {
    ui.horizontal(|ui| {
        let label = ui.weak("Titel");
        let mut text = details.title.clone();
        let wide = (ui.available_width() - 130.0).max(120.0);
        let edit = egui::TextEdit::singleline(&mut text).desired_width(wide);
        if ui.add(edit).labelled_by(label.id).changed() {
            *title = Some(text);
        }
        let label = ui.weak("Jahr");
        let mut text = year.clone().unwrap_or_default();
        let edit = egui::TextEdit::singleline(&mut text).hint_text(common_year).desired_width(56.0);
        if ui.add(edit).labelled_by(label.id).changed() {
            only_year(&mut text);
            *year = Some(text);
        }
    });
}

fn only_year(text: &mut String) {
    text.retain(|c| c.is_ascii_digit());
    text.truncate(4);
}

impl eframe::App for App {
    fn ui(&mut self, ui: &mut egui::Ui, _: &mut eframe::Frame) {
        self.receive();
        let idle = self.work.is_none();
        let dropped: Vec<PathBuf> =
            ui.input(|i| i.raw.dropped_files.iter().map(|f| f.path().to_path_buf()).collect());
        if idle && !dropped.is_empty() {
            self.add(dropped);
        }
        egui::Panel::bottom("footer").show(ui, |ui| self.footer(ui));
        egui::CentralPanel::default().show(ui, |ui| {
            ui.add_enabled_ui(idle, |ui| {
                ui.horizontal(|ui| {
                    let before = self.renaming;
                    ui.selectable_value(&mut self.renaming, false, "Umwandeln");
                    ui.selectable_value(&mut self.renaming, true, "Erweitert umbenennen");
                    if self.renaming != before {
                        self.refresh(); // CBZ kommen dazu oder fallen weg
                    }
                });
                ui.separator();
                ui.horizontal(|ui| {
                    if ui.button("Dateien hinzufügen…").clicked() {
                        let types = ["cbr", "cb7", "cbz", "rar", "7z", "zip"];
                        let dialog = rfd::FileDialog::new().add_filter("Comics und Mangas", &types);
                        self.add(dialog.pick_files().unwrap_or_default());
                    }
                    if ui.button("Ordner hinzufügen…").clicked() {
                        self.add(rfd::FileDialog::new().pick_folders().unwrap_or_default());
                    }
                    if !self.books.is_empty() && ui.button("Liste leeren").clicked() {
                        self.inputs.clear();
                        self.refresh();
                    }
                });
                ui.add_space(8.0);
                if self.renaming {
                    self.advanced_choices(ui);
                } else {
                    self.choices(ui);
                }
                self.places(ui);
            });
            ui.separator();
            if self.books.is_empty() {
                ui.centered_and_justified(|ui| {
                    ui.weak(if self.inputs.is_empty() {
                        "CBR, CB7, CBZ oder ganze Ordner hierher ziehen"
                    } else {
                        "Hier gibt es nichts zu tun."
                    });
                });
            } else if self.renaming {
                self.advanced_list(ui);
            } else {
                self.list(ui);
            }
        });
    }
}
