//! Benennt Archive: „SERIE - TITEL (VERLAG, ERSCHEINUNGSJAHR)“.

/// So viele Bytes darf ein Name haben. Windows und NAS erlauben 255, Endungen kommen dazu.
const LONGEST: usize = 200;

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Title {
    pub series: String,
    pub title: String,
    pub publisher: String,
    pub year: String,
}

impl Title {
    /// Der Dateiname ohne Endung. Was fehlt, fällt weg; None, wenn Serie und Titel fehlen.
    pub fn file_name(&self) -> Option<String> {
        let join = |parts: [&str; 2], between: &str| {
            let parts = parts.map(clean);
            let filled: Vec<&str> =
                parts.iter().map(String::as_str).filter(|p| !p.is_empty()).collect();
            filled.join(between)
        };
        let name = join([&self.series, &self.title], " - ");
        // Was so beginnt, gilt in Yomibako und auf dem NAS als versteckt.
        let mut name = name.trim_start_matches(['.', '@', '$', '#', ' ']).to_string();
        let mut details = join([&self.publisher, &self.year], ", ");
        if !details.is_empty() {
            shorten(&mut details, LONGEST / 2);
            details = format!(" ({details})");
        }
        shorten(&mut name, LONGEST - details.len());
        // Einen Punkt am Ende lässt Windows weg.
        let name = if details.is_empty() { name.trim_end_matches(['.', ' ']) } else { &name };
        (!name.is_empty()).then(|| format!("{name}{details}"))
    }

    /// Liest heraus, was im bisherigen Namen schon steht.
    pub fn parse(name: &str) -> Self {
        let mut found = Self::default();
        let mut name = name.trim();
        if let Some((head, details)) = name.strip_suffix(')').and_then(|n| n.rsplit_once('('))
            && !head.trim().is_empty()
        {
            let (publisher, year) = details.rsplit_once(',').unwrap_or(("", details));
            if is_year(year.trim()) {
                found.publisher = publisher.trim().into();
                found.year = year.trim().into();
                name = head.trim();
            }
        }
        match name.split_once(" - ") {
            Some((series, title)) => {
                found.series = series.trim().into();
                found.title = title.trim().into();
            }
            None => found.title = name.into(),
        }
        found
    }

    /// Vorschlag für den Titel, wenn die Serie feststeht: „Asterix 03 - Die Goten“ → „03 - Die Goten“
    pub fn guess(name: &str, series: &str) -> String {
        let found = Self::parse(name);
        let whole = match (found.series.as_str(), found.title.as_str()) {
            ("", title) => title.to_string(),
            (series, title) => format!("{series} - {title}"),
        };
        let series = series.trim();
        let mut rest = whole.chars();
        let starts = !series.is_empty()
            && series
                .chars()
                .all(|c| rest.next().is_some_and(|r| r.to_lowercase().eq(c.to_lowercase())));
        let rest = rest.as_str();
        // „Asterixchen“ gehört nicht zu „Asterix“.
        if !starts || rest.starts_with(char::is_alphanumeric) {
            return whole;
        }
        rest.trim_start_matches([' ', '-', '–', '_', ',', ':']).trim().into()
    }
}

pub fn is_year(text: &str) -> bool {
    text.len() == 4 && text.bytes().all(|b| b.is_ascii_digit())
}

/// Ohne Zeichen, die Windows in Dateinamen nicht erlaubt: „Batman: Jahr Eins“ → „Batman - Jahr Eins“
fn clean(text: &str) -> String {
    let text: String = text
        .replace(": ", " - ")
        .chars()
        .filter(|c| !c.is_control() && !matches!(c, '?' | '*' | '<' | '>'))
        .map(|c| match c {
            '"' => '\'',
            ':' | '/' | '\\' | '|' => '-',
            c => c,
        })
        .collect();
    text.split_whitespace().collect::<Vec<_>>().join(" ")
}

fn shorten(text: &mut String, most: usize) {
    if text.len() > most {
        text.truncate(text.floor_char_boundary(most));
        text.truncate(text.trim_end().len());
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn title(series: &str, title: &str, publisher: &str, year: &str) -> Title {
        let [series, title, publisher, year] = [series, title, publisher, year].map(String::from);
        Title { series, title, publisher, year }
    }

    #[test]
    fn names_follow_the_format() {
        for (parts, expected) in [
            (
                title("Asterix", "Der Gallier", "Ehapa", "1968"),
                "Asterix - Der Gallier (Ehapa, 1968)",
            ),
            (title(" Asterix ", "", "", "1968"), "Asterix (1968)"),
            (title("", "Solo", "Carlsen", ""), "Solo (Carlsen)"),
            (title("A", "B", "", ""), "A - B"),
            (
                title("Batman: Jahr Eins", "Wer/Was?", "DC | Panini", "2005"),
                "Batman - Jahr Eins - Wer-Was (DC - Panini, 2005)",
            ),
            (title("..Punkt", "Ende...", "", ""), "Punkt - Ende"),
            (title("漫画", "一", "講談社", "1999"), "漫画 - 一 (講談社, 1999)"),
        ] {
            assert_eq!(parts.file_name().as_deref(), Some(expected));
        }
        assert_eq!(title(" ", "??", "Carlsen", "1999").file_name(), None);
        let long = title(&"漫".repeat(300), "x", "Verlag", "1999").file_name().unwrap();
        assert!(long.len() <= 200 && long.ends_with("漫 (Verlag, 1999)"), "{long}");
    }

    #[test]
    fn existing_names_are_read() {
        let full = title("Asterix", "Band 1 - Der Gallier", "Ehapa", "1968");
        assert_eq!(Title::parse(&full.file_name().unwrap()), full);
        assert_eq!(Title::parse("Batman 012 (2016)"), title("", "Batman 012", "", "2016"));
        assert_eq!(Title::parse("Blume (Farbe)"), title("", "Blume (Farbe)", "", ""));
        assert_eq!(Title::parse("(1999)"), title("", "(1999)", "", ""));
    }

    #[test]
    fn titles_are_guessed_from_the_series() {
        for (name, series, expected) in [
            ("Asterix 03 - Die Goten (Ehapa, 1970)", "asterix", "03 - Die Goten"),
            ("Asterix - Die Goten", "Asterix", "Die Goten"),
            ("Asterixchen 1", "Asterix", "Asterixchen 1"),
            ("Band 1", "Asterix", "Band 1"),
            ("Asterix", "Asterix", ""),
            ("Über_1", "ÜBER", "1"),
            ("X - Y", "", "X - Y"),
        ] {
            assert_eq!(Title::guess(name, series), expected);
        }
    }
}
