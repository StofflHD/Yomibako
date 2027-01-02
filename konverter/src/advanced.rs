//! Die Ansicht „Erweitert umbenennen“: Bücher nach Serien, mit Vorschau der neuen Namen.

use std::collections::{HashMap, HashSet};
use std::path::PathBuf;
use std::sync::mpsc::{Receiver, channel};

use konverter::series;

use super::*;

/// Alle Bücher einer Serie in einem Ordner
pub struct Group {
    /// Ordner und bisheriger Name; daran wird die Gruppe nach dem Neuladen wiedererkannt.
    key: (PathBuf, String),
    series: String,
    publisher: String,
    year: String,
    on: bool,
    books: Vec<usize>,
}

enum Line {
    Group(usize),
    Book(usize, usize),
}

type Pages = Result<Vec<(String, String)>, String>;

pub struct Preview {
    name: String,
    receiver: Receiver<Pages>,
    pages: Option<Pages>,
}

#[derive(Default)]
pub struct Advanced {
    groups: Vec<Group>,
    lines: Vec<Line>,
    /// Stellen der Folgennummer, 0 heißt automatisch
    digits: usize,
    preview: Option<Preview>,
    /// Was schon in den Ordnern liegt, klein geschrieben
    present: HashSet<String>,
}

fn lower(path: &std::path::Path) -> String {
    path.to_string_lossy().to_lowercase()
}

/// Was in allen Büchern gleich ist, sonst leer
fn common<'a>(mut values: impl Iterator<Item = &'a String>) -> String {
    let first = values.next().cloned().unwrap_or_default();
    if values.all(|v| *v == first) { first } else { String::new() }
}

impl App {
    /// Ordnet die Bücher neu in Serien; schon Eingetragenes bleibt.
    pub fn group(&mut self) {
        let mut old = std::mem::take(&mut self.advanced.groups);
        let mut places: HashMap<(PathBuf, String), usize> = HashMap::new();
        let mut groups: Vec<Group> = Vec::new();
        for (index, book) in self.books.iter().enumerate() {
            let folder = book.item.path.parent().unwrap_or(std::path::Path::new("")).to_path_buf();
            let key = (folder, book.episode.series.to_lowercase());
            let place = *places.entry(key.clone()).or_insert_with(|| {
                let known = old.iter().position(|group| group.key == key);
                groups.push(match known {
                    Some(known) => Group { books: Vec::new(), ..old.swap_remove(known) },
                    None => Group {
                        key,
                        series: book.episode.series.clone(),
                        publisher: String::new(),
                        year: String::new(),
                        on: true,
                        books: Vec::new(),
                    },
                });
                groups.len() - 1
            });
            groups[place].books.push(index);
        }
        let mut folders = HashSet::new();
        self.advanced.present.clear();
        for group in &mut groups {
            // Folge 2 vor Folge 12; ohne Nummer bleibt die Reihenfolge der Dateien.
            group.books.sort_by_key(|b| series::order(&self.books[*b].episode.number));
            group.publisher = common(group.books.iter().map(|b| &self.books[*b].episode.publisher));
            group.year = common(group.books.iter().map(|b| &self.books[*b].episode.year));
            if folders.insert(group.key.0.clone()) {
                let files = std::fs::read_dir(&group.key.0).into_iter().flatten().flatten();
                self.advanced.present.extend(files.map(|file| lower(&file.path())));
            }
        }
        self.advanced.lines.clear();
        for (number, group) in groups.iter().enumerate() {
            self.advanced.lines.push(Line::Group(number));
            self.advanced.lines.extend(group.books.iter().map(|book| Line::Book(number, *book)));
        }
        self.advanced.groups = groups;
        self.rename();
    }

    /// Berechnet alle neuen Namen und merkt sich, wo es Probleme gibt.
    fn rename(&mut self) {
        let options = self.chosen();
        let mut count: HashMap<String, usize> = HashMap::new();
        let mut targets = vec![String::new(); self.books.len()];
        for group in &self.advanced.groups {
            let numbers = group.books.iter().map(|b| self.books[*b].episode.number.as_str());
            let width = match self.advanced.digits {
                0 => series::width(numbers),
                digits => digits,
            };
            for index in &group.books {
                let book = &mut self.books[*index];
                let episode =
                    series::Episode { series: group.series.clone(), ..book.episode.clone() };
                book.item.name = episode.file_name(width).filter(|_| group.on);
                book.problem = None;
                let name = book.item.name.as_ref().unwrap_or(&book.stem);
                let target = job::directory(&book.item, &options).join(format!("{name}.cbz"));
                targets[*index] = lower(&target);
                if group.on {
                    *count.entry(targets[*index].clone()).or_default() += 1;
                }
            }
        }
        let sources: HashSet<String> = self.books.iter().map(|b| lower(&b.item.path)).collect();
        for group in self.advanced.groups.iter().filter(|group| group.on) {
            for index in &group.books {
                let (book, target) = (&mut self.books[*index], &targets[*index]);
                let taken = self.advanced.present.contains(target) && !sources.contains(target);
                book.problem = if book.item.name.is_none() {
                    Some("Serie, Nummer und Titel sind leer.")
                } else if count[target] > 1 {
                    Some("Diesen Namen bekäme mehr als ein Buch.")
                } else if taken {
                    Some("Diesen Namen gibt es im Ordner schon.")
                } else {
                    None
                };
            }
        }
    }

    /// Ausgelassene Serien und Bücher mit Problemen werden nicht angefasst.
    pub fn left_out(&self) -> HashMap<usize, &'static str> {
        let groups = &self.advanced.groups;
        let off = groups.iter().filter(|g| !g.on).flat_map(|g| &g.books);
        let problems = self.books.iter().enumerate();
        off.map(|index| (*index, "Nicht ausgewählt"))
            .chain(problems.filter_map(|(index, book)| Some((index, book.problem?))))
            .collect()
    }

    pub fn advanced_choices(&mut self, ui: &mut egui::Ui) {
        let mut changed = false;
        ui.horizontal(|ui| {
            ui.label("Folgennummern:");
            let text = |digits: usize| match digits {
                0 => "mit führender Null".to_string(),
                digits => format!("{digits} Stellen"),
            };
            egui::ComboBox::from_id_salt("stellen")
                .selected_text(text(self.advanced.digits))
                .show_ui(ui, |ui| {
                    for digits in [0, 2, 3, 4] {
                        changed |= ui
                            .selectable_value(&mut self.advanced.digits, digits, text(digits))
                            .changed();
                    }
                })
                .response
                .on_hover_text(
                    "Mit führender Null: bis Folge 9 „01“, bis Folge 99 „001“, darüber „0001“.",
                );
        });
        ui.checkbox(&mut self.advanced_pages, "Auch die Seiten in den Archiven umbenennen")
            .on_hover_text("Sie heißen danach wie das Archiv: „Asterix - 01 - 001.jpg“.");
        ui.weak("CBR und CB7 werden beim Umbenennen zu CBZ. Bilder bleiben unverändert.");
        if changed {
            self.rename();
        }
    }

    pub fn advanced_list(&mut self, ui: &mut egui::Ui) {
        let idle = self.work.is_none() && !self.finished;
        let line = ui.text_style_height(&egui::TextStyle::Body);
        let height = line * 3.0 + 22.0;
        let count = self.advanced.lines.len();
        let mut changed = false;
        egui::ScrollArea::vertical().auto_shrink(false).show_rows(ui, height, count, |ui, rows| {
            for row in rows {
                ui.allocate_ui(egui::vec2(ui.available_width(), height), |ui| {
                    ui.set_min_height(height);
                    ui.vertical(|ui| {
                        ui.spacing_mut().item_spacing.y = 2.0;
                        changed |= match self.advanced.lines[row] {
                            Line::Group(group) => self.group_line(ui, group, idle),
                            Line::Book(group, book) => self.book_line(ui, group, book, idle),
                        };
                    });
                });
            }
        });
        if changed {
            self.rename();
        }
        self.pages_window(ui.ctx());
    }

    fn group_line(&mut self, ui: &mut egui::Ui, index: usize, idle: bool) -> bool {
        let group = &mut self.advanced.groups[index];
        let mut changed = false;
        if index > 0 {
            ui.separator();
        }
        ui.add_enabled_ui(idle, |ui| {
            ui.push_id(("serie", index), |ui| {
                ui.horizontal(|ui| {
                    changed |= ui
                        .checkbox(&mut group.on, "")
                        .on_hover_text("Diese Serie umbenennen")
                        .changed();
                    let wide = visible_width(ui);
                    changed |= field(ui, "Serie", &mut group.series, (wide - 310.0).max(120.0));
                    // Beides gilt für alle Bücher der Serie.
                    let books = || group.books.iter();
                    if field(ui, "Verlag", &mut group.publisher, 110.0) {
                        books().for_each(|b| {
                            self.books[*b].episode.publisher.clone_from(&group.publisher)
                        });
                        changed = true;
                    }
                    if field(ui, "Jahr", &mut group.year, 48.0) {
                        only_year(&mut group.year);
                        books().for_each(|b| self.books[*b].episode.year.clone_from(&group.year));
                        changed = true;
                    }
                });
            });
        });
        let books = match group.books.len() {
            1 => "1 Buch".to_string(),
            count => format!("{count} Bücher"),
        };
        let text = format!("{books} in {}", group.key.0.display());
        ui.add(egui::Label::new(RichText::new(text).weak()).truncate());
        changed
    }

    fn book_line(&mut self, ui: &mut egui::Ui, group: usize, index: usize, idle: bool) -> bool {
        let on = self.advanced.groups[group].on;
        let mut changed = false;
        let mut open = false;
        ui.indent(("buch", index), |ui| {
            let book = &mut self.books[index];
            let name = book.item.path.file_name().unwrap_or_default().to_string_lossy();
            ui.add(egui::Label::new(RichText::new(name).weak()).truncate())
                .on_hover_text(book.item.path.display().to_string());
            ui.add_enabled_ui(idle && on, |ui| {
                ui.horizontal(|ui| {
                    let number = &mut book.episode.number;
                    changed |= field(ui, "Nummer", number, 70.0);
                    let wide = (visible_width(ui) - 222.0).max(100.0);
                    changed |= field(ui, "Titel", &mut book.episode.title, wide);
                    if field(ui, "Jahr", &mut book.episode.year, 48.0) {
                        only_year(&mut book.episode.year);
                        changed = true;
                    }
                    let button = egui::Button::new("Seiten…");
                    open = ui
                        .add_enabled(self.advanced_pages, button)
                        .on_hover_text("Zeigt, wie die Seiten in diesem Archiv heißen würden")
                        .clicked();
                });
            });
            let text = match (&book.state, &book.item.name, book.problem) {
                (State::Waiting, _, _) if !on => RichText::new("wird ausgelassen").weak(),
                (State::Waiting, _, Some(problem)) => {
                    let name = book.item.name.as_deref().unwrap_or_default();
                    RichText::new(format!("{problem} {name}")).color(colors(ui).1)
                }
                (State::Waiting, Some(name), _) if *name == book.stem => {
                    RichText::new("Name bleibt gleich").weak()
                }
                (State::Waiting, Some(name), _) => {
                    RichText::new(format!("wird zu {name}.cbz")).strong()
                }
                (state, _, _) => state_text(state, ui),
            };
            let full = text.text().to_owned();
            ui.add(egui::Label::new(text).truncate()).on_hover_text(full);
        });
        if open {
            self.open_pages(index, ui.ctx().clone());
        }
        changed
    }

    /// Ein Archiv auf dem NAS zu öffnen kann dauern, das Fenster soll dabei nicht hängen.
    fn open_pages(&mut self, index: usize, context: egui::Context) {
        let (sender, receiver) = channel();
        let (item, options) = (self.books[index].item.clone(), self.chosen());
        let name = item.name.clone().unwrap_or_else(|| self.books[index].stem.clone());
        self.advanced.preview = Some(Preview { name, receiver, pages: None });
        std::thread::spawn(move || {
            let pages = std::panic::catch_unwind(|| job::page_names(&item, &options))
                .unwrap_or_else(|_| Err("Das Archiv ist beschädigt.".into()));
            let _ = sender.send(pages);
            context.request_repaint();
        });
    }

    fn pages_window(&mut self, context: &egui::Context) {
        let Some(preview) = &mut self.advanced.preview else { return };
        if preview.pages.is_none() {
            preview.pages = preview.receiver.try_recv().ok();
        }
        let mut open = true;
        egui::Window::new("Seiten: so würden sie heißen")
            .open(&mut open)
            .collapsible(false)
            .default_size([560.0, 360.0])
            .show(context, |ui| {
                ui.add(egui::Label::new(format!("{}.cbz", preview.name)).truncate());
                ui.separator();
                match &preview.pages {
                    None => {
                        ui.weak("wird gelesen …");
                    }
                    Some(Err(error)) => {
                        ui.colored_label(colors(ui).1, error);
                    }
                    Some(Ok(pages)) if pages.is_empty() => {
                        ui.label("Keine Bilder darin.");
                    }
                    Some(Ok(pages)) => {
                        let height = ui.text_style_height(&egui::TextStyle::Body) * 2.0 + 8.0;
                        egui::ScrollArea::vertical().auto_shrink(false).show_rows(
                            ui,
                            height,
                            pages.len(),
                            |ui, rows| {
                                for (old, new) in &pages[rows] {
                                    ui.vertical(|ui| {
                                        ui.spacing_mut().item_spacing.y = 1.0;
                                        ui.add(
                                            egui::Label::new(RichText::new(old).weak()).truncate(),
                                        );
                                        ui.add(
                                            egui::Label::new(format!("wird zu {new}")).truncate(),
                                        );
                                    });
                                }
                            },
                        );
                    }
                }
            });
        if !open {
            self.advanced.preview = None;
        }
    }
}

/// Platz bis zum rechten Rand. `available_width` wächst mit, sobald eine Zeile zu breit war.
fn visible_width(ui: &egui::Ui) -> f32 {
    ui.clip_rect().right() - ui.cursor().left()
}

fn field(ui: &mut egui::Ui, label: &str, value: &mut String, width: f32) -> bool {
    let label = ui.weak(label);
    let edit = egui::TextEdit::singleline(value).desired_width(width);
    ui.add(edit).labelled_by(label.id).changed()
}
