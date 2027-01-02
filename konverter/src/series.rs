//! Erweitertes Umbenennen: erkennt Serie, Folgennummer und Titel in Dateinamen und setzt sie
//! neu zusammen: „Asterix Band 3 Die Goten“ → „Asterix - Band 03 - Die Goten“

use crate::title::{Title, is_year};

/// Diese Wörter vor einer Zahl kennzeichnen sicher die Folge, „v“ und „c“ nur direkt davor.
const STRONG: [&str; 16] = [
    "band", "bd", "volume", "vol", "tome", "heft", "ausgabe", "nr", "issue", "kapitel", "kap",
    "chapter", "chap", "ch", "v", "c",
];
/// Diese kommen auch in Titeln vor, etwa „Serie 05 - Teil 2“.
const WEAK: [&str; 5] = ["folge", "teil", "episode", "ep", "no"];
const SEPARATORS: [char; 8] = [' ', '-', '–', '_', ':', ',', '.', '#'];

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Episode {
    pub series: String,
    /// Samt Wort davor: „3“, „Band 3“, „v03“, „12.5“, „1-3“
    pub number: String,
    pub title: String,
    pub publisher: String,
    pub year: String,
}

impl Episode {
    /// `folder` springt ein, wenn im Dateinamen keine Serie steht („03 - Die Goten.cbz“).
    pub fn parse(stem: &str, folder: &str) -> Self {
        let name = stem.replace('_', " ").split_whitespace().collect::<Vec<_>>().join(" ");
        let mut found = Self::default();
        let (head, extras) = found.take_brackets(&name);
        let Some(number) = find_number(head) else {
            let (series, title) = head.split_once(" - ").unwrap_or((head, ""));
            (found.series, found.title) = (series.trim().into(), title.trim().into());
            // Ohne Nummer könnten die Klammern das Einzige sein, was zwei Bücher unterscheidet.
            for extra in extras {
                let end = if title.is_empty() { &mut found.series } else { &mut found.title };
                *end = format!("{end} {extra}");
            }
            return found;
        };
        found.number = head[number.clone()].trim_start_matches('#').into();
        found.series = head[..number.start].trim_end_matches(SEPARATORS).into();
        if found.series.is_empty() {
            found.series = folder.trim().into();
        }
        found.title = without_total(head[number.end..].trim_start_matches(SEPARATORS)).into();
        found
    }

    /// Nimmt Klammern am Ende und „[Gruppe]“ am Anfang weg, merkt sich Verlag und Jahr daraus.
    fn take_brackets<'a>(&mut self, name: &'a str) -> (&'a str, Vec<&'a str>) {
        let (mut head, mut extras) = (name, Vec::new());
        while let Some(open) = match head.chars().last() {
            Some(')') => head.rfind('('),
            Some(']') => head.rfind('['),
            _ => None,
        } {
            if head[..open].trim().is_empty() {
                break;
            }
            let inside = &head[open + 1..head.len() - 1];
            let (publisher, year) = inside.rsplit_once(',').unwrap_or(("", inside));
            if self.year.is_empty() && is_year(year.trim()) {
                (self.publisher, self.year) = (publisher.trim().into(), year.trim().into());
            } else {
                extras.insert(0, &head[open..]);
            }
            head = head[..open].trim_end();
        }
        if head.starts_with('[')
            && let Some((group, rest)) = head.split_once(']')
            && !rest.trim().is_empty()
        {
            extras.push(&head[..group.len() + 1]);
            head = rest.trim_start();
        }
        (head, extras)
    }

    /// Dateiname ohne Endung, die Nummer auf `width` Stellen aufgefüllt
    pub fn file_name(&self, width: usize) -> Option<String> {
        let parts = [pad(self.number.trim(), width), self.title.trim().to_string()];
        let filled: Vec<&str> =
            parts.iter().map(String::as_str).filter(|p| !p.is_empty()).collect();
        let title = Title {
            series: self.series.clone(),
            title: filled.join(" - "),
            publisher: self.publisher.clone(),
            year: self.year.clone(),
        };
        title.file_name()
    }
}

/// So viele Stellen, dass jede Nummer der Serie mit einer Null beginnt: 1 bis 9 → „01“,
/// bis 99 → „001“. Was schon weiter aufgefüllt ist, wird nicht gekürzt.
pub fn width<'a>(numbers: impl IntoIterator<Item = &'a str>) -> usize {
    let mut width = 2;
    for number in numbers {
        for run in whole_numbers(number) {
            let digits = &number[run];
            width = width.max(digits.trim_start_matches('0').len() + 1);
            if digits.starts_with('0') {
                width = width.max(digits.len());
            }
        }
    }
    width
}

/// Zum Sortieren: der Wert der Nummer und was dahinter steht; ohne Nummer zuletzt
pub fn order(number: &str) -> (usize, String) {
    let run = whole_numbers(number).into_iter().next();
    run.map_or((usize::MAX, String::new()), |run| {
        (number[run.clone()].parse().unwrap_or(usize::MAX), number[run.end..].into())
    })
}

/// „Band 3“ → „Band 003“, „12.5“ → „012.5“, „1-3“ → „001-003“
pub fn pad(number: &str, width: usize) -> String {
    let (mut padded, mut last) = (String::new(), 0);
    for run in whole_numbers(number) {
        padded += &number[last..run.start];
        padded += &format!("{:0>width$}", number[run.clone()].trim_start_matches('0'));
        last = run.end;
    }
    padded + &number[last..]
}

/// Die Ziffernfolgen ohne Nachkommastellen
fn whole_numbers(text: &str) -> Vec<std::ops::Range<usize>> {
    let bytes = text.as_bytes();
    let mut runs = Vec::new();
    let mut at = 0;
    while at < bytes.len() {
        if !bytes[at].is_ascii_digit() {
            at += 1;
            continue;
        }
        let end = digits_end(bytes, at);
        let fraction = at >= 2 && bytes[at - 1] == b'.' && bytes[at - 2].is_ascii_digit();
        if !fraction {
            runs.push(at..end);
        }
        at = end;
    }
    runs
}

fn digits_end(bytes: &[u8], from: usize) -> usize {
    bytes[from..].iter().position(|b| !b.is_ascii_digit()).map_or(bytes.len(), |n| from + n)
}

/// „von 6“ und „of 6“ hinter der Nummer gehören nicht zum Titel.
fn without_total(title: &str) -> &str {
    let mut words = title.splitn(3, ' ');
    match (words.next(), words.next()) {
        (Some("von" | "of"), Some(all)) if all.bytes().all(|b| b.is_ascii_digit()) => {
            words.next().unwrap_or("").trim_start_matches(SEPARATORS)
        }
        _ => title,
    }
}

/// Wo in `name` die Folgennummer steht, samt Wort davor
fn find_number(name: &str) -> Option<std::ops::Range<usize>> {
    let bytes = name.as_bytes();
    let (mut first, mut leading, mut attached) = (None, None, None);
    let mut at = 0;
    while let Some(next) = bytes[at..].iter().position(u8::is_ascii_digit) {
        let start = at + next;
        let whole = digits_end(bytes, start);
        let mut end = whole;
        if bytes.get(end) == Some(&b'.') && bytes.get(end + 1).is_some_and(u8::is_ascii_digit) {
            end = digits_end(bytes, end + 1);
        }
        for dash in ["-", "–"] {
            let from = end + dash.len();
            if name[end..].starts_with(dash) && bytes.get(from).is_some_and(u8::is_ascii_digit) {
                let to = digits_end(bytes, from);
                let value = |text: &str| text.parse::<u32>().unwrap_or(0);
                if value(&name[from..to]) > value(&name[start..whole]) {
                    end = to;
                }
            }
        }
        at = end;
        let after = name[end..].chars().next();
        let volume = after.filter(|c| ['巻', '話', '集'].contains(c));
        if volume.is_none() && after.is_some_and(char::is_alphanumeric) {
            continue; // „20th“
        }
        let end = end + volume.map_or(0, char::len_utf8);
        let before = &name[..start];
        if before.ends_with('#') {
            return Some(start - 1..end);
        }
        if before.ends_with('第') {
            return Some(start - '第'.len_utf8()..end);
        }
        let plain = before.trim_end_matches(' ');
        let plain = plain.strip_suffix('.').unwrap_or(plain);
        let word_start = plain
            .char_indices()
            .rev()
            .take_while(|(_, c)| c.is_alphabetic())
            .last()
            .map_or(plain.len(), |(index, _)| index);
        let word = plain[word_start..].to_lowercase();
        let separate = !plain[..word_start].ends_with(char::is_alphanumeric);
        let direct = word.len() > 1 || plain.len() == before.len();
        if separate && direct && STRONG.contains(&word.as_str()) {
            return Some(word_start..end);
        }
        if separate && WEAK.contains(&word.as_str()) {
            first = first.or(Some(word_start..end));
        } else if before.ends_with(|c: char| c.is_alphanumeric() || c == '.') {
            // „Asterix01“, aber nicht „R2D2“
            if end == name.len() && whole - start >= 2 {
                attached = Some(start..end);
            }
        } else if matches!(name[start..end].parse(), Ok(1900..=2099)) {
            continue; // eher ein Jahr
        } else if start > 0 {
            first = first.or(Some(start..end));
        } else if end == name.len()
            || bytes[0] == b'0'
            || name[end..].trim_start().starts_with(['-', '–', '.', ':', ','])
        {
            leading = Some(start..end); // „03 - Die Goten“, aber nicht „100 Bullets“
        }
    }
    leading.or(first).or(attached)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn episodes_are_found() {
        for (name, series, number, title) in [
            ("Asterix 03 - Die Goten", "Asterix", "03", "Die Goten"),
            ("Asterix - 3 - Die Goten", "Asterix", "3", "Die Goten"),
            ("Asterix_Band_3_Die_Goten", "Asterix", "Band 3", "Die Goten"),
            ("Blume v01", "Blume", "v01", ""),
            ("Blume Bd. 12", "Blume", "Bd. 12", ""),
            ("Blume Kapitel 12.5", "Blume", "Kapitel 12.5", ""),
            ("Blume 1-3", "Blume", "1-3", ""),
            ("Batman #7 Year One", "Batman", "7", "Year One"),
            ("Saga 07 of 12", "Saga", "07", ""),
            ("100 Bullets 05", "100 Bullets", "05", ""),
            ("100 Bullets", "100 Bullets", "", ""),
            ("20th Century Boys 4", "20th Century Boys", "4", ""),
            ("Spider-Man 2099 012", "Spider-Man 2099", "012", ""),
            ("Lustiges Taschenbuch 500 - 50 Jahre", "Lustiges Taschenbuch", "500", "50 Jahre"),
            ("Serie 05 - Teil 2", "Serie", "05", "Teil 2"),
            ("Serie Folge 5", "Serie", "Folge 5", ""),
            ("03 - Die Goten", "Ordner", "03", "Die Goten"),
            ("7", "Ordner", "7", ""),
            ("Asterix01", "Asterix", "01", ""),
            ("R2D2", "R2D2", "", ""),
            ("漫画 第3巻", "漫画", "第3巻", ""),
            ("Solo - Sonderband", "Solo", "", "Sonderband"),
            ("Blume (Farbe)", "Blume (Farbe)", "", ""),
            ("", "", "", ""),
        ] {
            let found = Episode::parse(name, "Ordner");
            let parts = (found.series.as_str(), found.number.as_str(), found.title.as_str());
            assert_eq!(parts, (series, number, title), "{name}");
        }
    }

    #[test]
    fn brackets_hold_publisher_and_year() {
        let found = Episode::parse("[Gruppe] Blume v01 (Carlsen, 2016) (Digital) [x]", "");
        assert_eq!(found.file_name(2).unwrap(), "Blume - v01 (Carlsen, 2016)");
        let found = Episode::parse("Saga 3 (2012)", "");
        assert_eq!((found.publisher.as_str(), found.year.as_str()), ("", "2012"));
    }

    #[test]
    fn numbers_start_with_zero() {
        assert_eq!(width(["1", "9"]), 2);
        assert_eq!(width(["1", "Band 12"]), 3);
        assert_eq!(width(["7", "120"]), 4);
        assert_eq!(width(["005"]), 3);
        assert_eq!(width(["", "x"]), 2);
        for (number, expected) in [
            ("1", "001"),
            ("012", "012"),
            ("Band 3", "Band 003"),
            ("Bd.3", "Bd.003"),
            ("12.5", "012.5"),
            ("1-3", "001-003"),
            ("0", "000"),
            ("第3巻", "第003巻"),
            ("", ""),
        ] {
            assert_eq!(pad(number, 3), expected);
        }
    }

    #[test]
    fn episodes_are_sorted() {
        let mut numbers = ["12", "", "Band 2", "1.5", "1"];
        numbers.sort_by_key(|number| order(number));
        assert_eq!(numbers, ["1", "1.5", "Band 2", "12", ""]);
    }

    #[test]
    fn names_stay_the_same_the_second_time() {
        for name in ["Asterix Band 3 Die Goten (Ehapa, 1970)", "03", "Saga #7", "Solo", "X 1.5"] {
            let once = Episode::parse(name, "Ordner");
            let first = once.file_name(width([once.number.as_str()])).unwrap();
            let again = Episode::parse(&first, "Ordner");
            assert_eq!(again.file_name(width([again.number.as_str()])).unwrap(), first);
        }
    }
}
