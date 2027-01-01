//! Benennt Seiten nach dem Archiv: „Band 1 - 001.jpg“, „Band 1 - 002.jpg“ …

use std::collections::HashMap;

/// Neue Namen für die Bilder unter `names`, in der Reihenfolge, in der Yomibako sie zeigt.
/// Sie liegen danach ohne Unterordner im Archiv: Nur so bleibt die Reihenfolge sicher gleich.
pub fn plan<'a>(
    names: &'a [String],
    title: &str,
    is_image: impl Fn(&str) -> bool,
) -> HashMap<&'a str, String> {
    let mut pages: Vec<&str> = names.iter().map(String::as_str).filter(|n| is_image(n)).collect();
    pages.sort_by_cached_key(|name| page_key(name));
    let width = pages.len().to_string().len().max(3);
    // Dateien mit einem Punkt am Anfang gelten als versteckt und wären keine Seiten mehr.
    let title = match title.trim_start_matches(['.', ' ']) {
        "" => "Seite",
        title => title,
    };
    let renamed = pages.into_iter().enumerate().map(|(index, name)| {
        let extension = name.rsplit_once('.').map_or("", |n| n.1);
        (name, format!("{title} - {:0width$}.{extension}", index + 1))
    });
    renamed.collect()
}

/// Zahlen stehen vor Text und zählen nach ihrem Wert.
#[derive(Debug, PartialEq, Eq, PartialOrd, Ord)]
enum Piece {
    Number(usize, String),
    Text(String),
}

/// Dieselbe Sortierung wie im Reader (yomibako/archive.py, page_key)
fn page_key(name: &str) -> Vec<Vec<Piece>> {
    name.split('/').map(natural_key).collect()
}

fn natural_key(text: &str) -> Vec<Piece> {
    let text = text.to_lowercase().replace('ß', "ss");
    let mut pieces = Vec::new();
    let mut rest = text.as_str();
    while let Some(first) = rest.chars().next() {
        let number = digit(first).is_some();
        let end = rest.find(|c| digit(c).is_some() != number).unwrap_or(rest.len());
        let (piece, after) = rest.split_at(end);
        rest = after;
        pieces.push(if number {
            let digits: String = piece.chars().filter_map(digit).collect();
            let digits = digits.trim_start_matches('0');
            Piece::Number(digits.len(), digits.into())
        } else {
            Piece::Text(piece.into())
        });
    }
    pieces
}

/// Auch die breiten Ziffern aus japanischen Dateinamen
fn digit(c: char) -> Option<char> {
    match c {
        '0'..='9' => Some(c),
        '０'..='９' => char::from_digit(c as u32 - '０' as u32, 10),
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn order(names: &[&str], title: &str) -> Vec<(String, String)> {
        let names: Vec<String> = names.iter().map(|n| n.to_string()).collect();
        let plan = plan(&names, title, |n| !n.ends_with(".xml"));
        let mut pairs: Vec<_> = plan.into_iter().map(|(a, b)| (b, a.to_string())).collect();
        pairs.sort();
        pairs
    }

    #[test]
    fn pages_keep_their_order() {
        let old =
            ["k10/1.jpg", "k2/10.PNG", "k2/9.jpg", "K1/a.jpg", "ComicInfo.xml", "k2/０08.jpg"];
        let new = order(&old, "Band 1");
        let sources: Vec<_> = new.iter().map(|n| n.1.as_str()).collect();
        assert_eq!(sources, ["K1/a.jpg", "k2/０08.jpg", "k2/9.jpg", "k2/10.PNG", "k10/1.jpg"]);
        assert_eq!(new[0].0, "Band 1 - 001.jpg");
        assert_eq!(new[3].0, "Band 1 - 004.PNG");
    }

    #[test]
    fn many_pages_and_hidden_titles() {
        let names: Vec<String> = (1..=1200).map(|n| format!("{n}.jpg")).collect();
        let plan = plan(&names, "..x", |_| true);
        assert_eq!(
            (plan["7.jpg"].as_str(), plan["1200.jpg"].as_str()),
            ("x - 0007.jpg", "x - 1200.jpg")
        );
        assert_eq!(order(&["a.jpg"], ".")[0].0, "Seite - 001.jpg");
    }
}
