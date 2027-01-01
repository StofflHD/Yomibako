//! Das Fenster: Dateien oder Ordner hineinziehen, Haken setzen, starten.
#![windows_subsystem = "windows"]

use std::path::PathBuf;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{Receiver, channel};

use eframe::egui::{self, Color32, RichText};
use konverter::job::{self, Item, Options, Outcome};

fn main() -> eframe::Result {
    let icon =
        eframe::icon_data::from_png_bytes(include_bytes!("../../frontend/public/icon-192.png"));
    let mut viewport = egui::ViewportBuilder::default()
        .with_title("Yomibako Konverter")
        .with_inner_size([760.0, 620.0])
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

struct App {
    inputs: Vec<PathBuf>,
    items: Vec<(Item, State)>,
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
            inputs,
            items: Vec::new(),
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
        self.items = found.into_iter().map(|item| (item, State::Waiting)).collect();
    }

    /// Die Optionen, wie sie nach den sichtbaren Haken gelten.
    fn chosen(&self) -> Options {
        let mut options = self.options.clone();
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
        let items: Vec<Item> = self.items.iter().map(|(item, _)| item.clone()).collect();
        for (_, state) in &mut self.items {
            *state = State::Waiting;
        }
        self.total = (0, 0);
        self.work = Some((receiver, cancel.clone()));
        std::thread::spawn(move || {
            for (number, item) in items.iter().enumerate() {
                if cancel.load(Ordering::Relaxed) {
                    break;
                }
                let report = |done, all| {
                    let _ = sender.send(Message::Progress(number, done, all));
                    context.request_repaint();
                };
                report(0, 0);
                let result = job::process(item, &options, &cancel, &report);
                let _ = sender.send(Message::Result(number, result));
            }
            let _ = sender.send(Message::Finished);
            context.request_repaint();
        });
    }

    fn receive(&mut self) {
        let Some((receiver, _)) = &self.work else { return };
        let mut finished = false;
        for message in receiver.try_iter() {
            match message {
                Message::Progress(item, done, all) => {
                    self.items[item].1 = State::Running(done, all)
                }
                Message::Result(item, result) => {
                    self.items[item].1 = match result {
                        Ok(Outcome::Done { before, after, note, .. }) => {
                            self.total = (self.total.0 + before, self.total.1 + after);
                            let text = job::comparison(before, after);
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
        let before = (self.options.compress, self.options.rename);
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
        if before != (self.options.compress, self.options.rename) {
            self.refresh(); // CBZ kommen dazu oder fallen weg
        }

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
                ui.weak(if self.options.delete {
                    "Gelöscht wird endgültig, nicht in den Papierkorb."
                } else {
                    "Originale heißen danach zum Beispiel „Band 1.cbr.original“, Yomibako übersieht sie dann."
                });
            }
        }
    }

    fn list(&self, ui: &mut egui::Ui) {
        let (green, red) = if ui.visuals().dark_mode {
            (Color32::from_rgb(110, 200, 130), Color32::from_rgb(240, 120, 110))
        } else {
            (Color32::from_rgb(30, 120, 60), Color32::from_rgb(180, 40, 30))
        };
        let height = ui.text_style_height(&egui::TextStyle::Body) * 2.0 + 8.0;
        egui::ScrollArea::vertical().auto_shrink(false).show_rows(
            ui,
            height,
            self.items.len(),
            |ui, rows| {
                for (item, state) in &self.items[rows] {
                    ui.allocate_ui(egui::vec2(ui.available_width(), height), |ui| {
                        ui.vertical(|ui| {
                            ui.spacing_mut().item_spacing.y = 1.0;
                            let name = item.path.file_name().unwrap_or_default().to_string_lossy();
                            ui.add(egui::Label::new(RichText::new(name).strong()).truncate())
                                .on_hover_text(item.path.display().to_string());
                            let text = match state {
                                State::Waiting => RichText::new("wartet").weak(),
                                State::Running(_, 0) => RichText::new("wird gelesen …"),
                                State::Running(done, all) => {
                                    RichText::new(format!("Datei {done} von {all}"))
                                }
                                State::Done(text) => {
                                    RichText::new(format!("Fertig: {text}")).color(green)
                                }
                                State::Note(text) => RichText::new(text).weak(),
                                State::Failed(text) => RichText::new(text).color(red),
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
            self.items.iter().filter(|(_, s)| !matches!(s, State::Waiting | State::Running(..)));
        let failed = self.items.iter().filter(|(_, s)| matches!(s, State::Failed(_))).count();
        let (ended, all) = (ended.count(), self.items.len());
        ui.horizontal(|ui| {
            if let Some((_, cancel)) = &self.work {
                let stopping = cancel.load(Ordering::Relaxed);
                if ui.add_enabled(!stopping, egui::Button::new("Abbrechen")).clicked() {
                    cancel.store(true, Ordering::Relaxed);
                }
                let part = self.items.iter().find_map(|(_, s)| match s {
                    State::Running(done, all) if *all > 0 => Some(*done as f32 / *all as f32),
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
                    let mut text = job::comparison(self.total.0, self.total.1);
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
                    if ui.button("Dateien hinzufügen…").clicked() {
                        let types = ["cbr", "cb7", "cbz", "rar", "7z", "zip"];
                        let dialog = rfd::FileDialog::new().add_filter("Comics und Mangas", &types);
                        self.add(dialog.pick_files().unwrap_or_default());
                    }
                    if ui.button("Ordner hinzufügen…").clicked() {
                        self.add(rfd::FileDialog::new().pick_folders().unwrap_or_default());
                    }
                    if !self.items.is_empty() && ui.button("Liste leeren").clicked() {
                        self.inputs.clear();
                        self.refresh();
                    }
                });
                ui.add_space(8.0);
                self.choices(ui);
            });
            ui.separator();
            if self.items.is_empty() {
                ui.centered_and_justified(|ui| {
                    ui.weak(if self.inputs.is_empty() {
                        "CBR, CB7, CBZ oder ganze Ordner hierher ziehen"
                    } else {
                        "Hier gibt es nichts zu tun."
                    });
                });
            } else {
                self.list(ui);
            }
        });
    }
}
