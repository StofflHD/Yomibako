//! Verkleinert einzelne Seiten. Was hier herauskommt, ergibt nachweislich dieselben Pixel.

use std::ffi::{c_int, c_long, c_uint, c_ulong, c_void};
use std::panic::{AssertUnwindSafe, catch_unwind, resume_unwind};
use std::ptr;

use mozjpeg_sys::*;

const WEBP_LEVEL: c_int = 7; // 0 bis 9, darüber wird es sehr langsam
const MAX_WEBP: u32 = 16_383;
const OXIPNG_LEVEL: u8 = 4;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Format {
    Same,
    WebP,
}

/// Die kleinere Fassung der Seite, oder None, wenn das Original bleiben soll.
pub fn optimize(data: &[u8], webp: bool) -> Option<(Vec<u8>, Format)> {
    // Kaputte Bilder dürfen nie ein ganzes Buch verhindern: Sie bleiben, wie sie sind.
    catch_unwind(|| {
        if data.starts_with(b"\xff\xd8\xff") {
            let smaller = jpeg(data).filter(|new| new.len() < data.len())?;
            return same_jpeg(data, &smaller).then_some((smaller, Format::Same));
        }
        if data.starts_with(b"\x89PNG\r\n\x1a\n") {
            return png(data, webp);
        }
        None
    })
    .ok()
    .flatten()
}

// --- JPEG: nur die Huffman-Kodierung wird neu gerechnet, die Bilddaten bleiben gleich ---

struct Failed;

unsafe extern "C-unwind" fn on_error(_: &mut jpeg_common_struct) {
    resume_unwind(Box::new(Failed));
}

unsafe extern "C-unwind" fn on_message(info: &mut jpeg_common_struct, level: c_int) {
    if level < 0 {
        unsafe { (*info.err).num_warnings += 1 };
    }
}

fn error_handler() -> Box<jpeg_error_mgr> {
    unsafe {
        let mut handler: Box<jpeg_error_mgr> = Box::new(std::mem::zeroed());
        jpeg_std_error(&mut handler);
        handler.error_exit = Some(on_error);
        handler.emit_message = Some(on_message);
        handler
    }
}

struct Decoder<'a> {
    info: Box<jpeg_decompress_struct>,
    errors: Box<jpeg_error_mgr>,
    _data: &'a [u8],
}

impl<'a> Decoder<'a> {
    fn new(data: &'a [u8]) -> Option<Self> {
        let size = c_ulong::try_from(data.len()).ok()?;
        unsafe {
            let mut decoder =
                Self { info: Box::new(std::mem::zeroed()), errors: error_handler(), _data: data };
            decoder.info.common.err = &mut *decoder.errors;
            jpeg_create_decompress(&mut *decoder.info);
            jpeg_mem_src(&mut decoder.info, data.as_ptr(), size);
            Some(decoder)
        }
    }

    fn warnings(&self) -> c_long {
        self.errors.num_warnings
    }
}

impl Drop for Decoder<'_> {
    fn drop(&mut self) {
        unsafe { jpeg_destroy_decompress(&mut self.info) };
    }
}

struct Encoder {
    info: Box<jpeg_compress_struct>,
    _errors: Box<jpeg_error_mgr>,
    // Die Bibliothek schreibt noch beim Aufräumen in diese Felder.
    out: Box<(*mut u8, c_ulong)>,
}

impl Encoder {
    fn new() -> Self {
        unsafe {
            let mut encoder = Self {
                info: Box::new(std::mem::zeroed()),
                _errors: error_handler(),
                out: Box::new((ptr::null_mut(), 0)),
            };
            encoder.info.common.err = &mut *encoder._errors;
            jpeg_create_compress(&mut *encoder.info);
            jpeg_mem_dest(&mut encoder.info, &mut encoder.out.0, &mut encoder.out.1);
            encoder
        }
    }
}

impl Drop for Encoder {
    fn drop(&mut self) {
        unsafe extern "C" {
            fn free(pointer: *mut c_void);
        }
        unsafe {
            jpeg_destroy_compress(&mut self.info);
            free(self.out.0.cast());
        }
    }
}

fn jpeg(data: &[u8]) -> Option<Vec<u8>> {
    const COM: c_int = 0xFE;
    const APP0: c_int = 0xE0;
    unsafe {
        let mut source = Decoder::new(data)?;
        for marker in (APP0..APP0 + 16).chain([COM]) {
            jpeg_save_markers(&mut source.info, marker, 0xFFFF);
        }
        jpeg_read_header(&mut source.info, 1);
        let coefficients = jpeg_read_coefficients(&mut source.info);
        if coefficients.is_null() {
            return None;
        }

        let mut target = Encoder::new();
        jpeg_copy_critical_parameters(&source.info, &mut target.info);
        target.info.optimize_coding = 1;
        jpeg_simple_progression(&mut target.info);
        jpeg_write_coefficients(&mut target.info, coefficients);
        // Farbprofil, EXIF und Kommentare mitnehmen. JFIF und Adobe schreibt die Bibliothek selbst.
        let mut marker = source.info.marker_list;
        while let Some(m) = marker.as_ref() {
            marker = m.next;
            let content = if m.data_length == 0 {
                &[][..]
            } else {
                std::slice::from_raw_parts(m.data, m.data_length as usize)
            };
            let code = c_int::from(m.marker);
            let jfif = code == APP0 && content.starts_with(b"JFIF\0");
            let adobe = code == APP0 + 14 && content.starts_with(b"Adobe");
            if (jfif && target.info.write_JFIF_header != 0)
                || (adobe && target.info.write_Adobe_marker != 0)
            {
                continue;
            }
            jpeg_write_marker(&mut target.info, code, content.as_ptr(), content.len() as c_uint);
        }
        jpeg_finish_compress(&mut target.info);
        jpeg_finish_decompress(&mut source.info);

        // Beschädigte Bilder nicht anfassen, ebenso Dateien mit Anhang hinter dem Bild.
        let rest = &*source.info.src;
        let rest = &data[data.len() - rest.bytes_in_buffer.min(data.len())..];
        if source.warnings() != 0 || rest.iter().any(|&b| b != 0) {
            return None;
        }
        Some(std::slice::from_raw_parts(target.out.0, target.out.1 as usize).to_vec())
    }
}

/// Dekodiert beide Bilder Zeile für Zeile und vergleicht sie.
fn same_jpeg(a: &[u8], b: &[u8]) -> bool {
    let compare = || unsafe {
        let (mut a, mut b) = (Decoder::new(a)?, Decoder::new(b)?);
        for decoder in [&mut a, &mut b] {
            jpeg_read_header(&mut decoder.info, 1);
            decoder.info.out_color_space = decoder.info.jpeg_color_space;
            jpeg_start_decompress(&mut decoder.info);
        }
        let shape = |d: &Decoder| {
            let i = &d.info;
            (i.output_width, i.output_height, i.output_components, i.jpeg_color_space as u32)
        };
        if shape(&a) != shape(&b) {
            return None;
        }
        let width = a.info.output_width as usize * a.info.output_components as usize;
        let (mut row_a, mut row_b) = (vec![0u8; width], vec![1u8; width]);
        while a.info.output_scanline < a.info.output_height {
            let read_a = jpeg_read_scanlines(&mut a.info, &mut row_a.as_mut_ptr(), 1);
            let read_b = jpeg_read_scanlines(&mut b.info, &mut row_b.as_mut_ptr(), 1);
            if read_a != 1 || read_b != 1 || row_a != row_b {
                return None;
            }
        }
        (a.warnings() == 0 && b.warnings() == 0).then_some(())
    };
    catch_unwind(AssertUnwindSafe(compare)).ok().flatten().is_some()
}

// --- PNG ---

/// Die Abschnitte eines PNG, oder None, wenn die Datei nicht sauber mit IEND endet.
fn chunks(data: &[u8]) -> Option<Vec<(&[u8], &[u8])>> {
    let (mut rest, mut found) = (&data[8..], Vec::new());
    while !rest.is_empty() {
        let length = u32::from_be_bytes(rest.get(..4)?.try_into().ok()?) as usize;
        found.push((rest.get(4..8)?, rest.get(8..8 + length)?));
        rest = rest.get(12 + length..)?;
    }
    (found.last()?.0 == b"IEND").then_some(found)
}

fn png(data: &[u8], webp: bool) -> Option<(Vec<u8>, Format)> {
    let chunks = chunks(data)?;
    let has = |name: &[u8]| chunks.iter().any(|c| c.0 == name);
    if has(b"acTL") {
        return None; // animiert
    }
    let before = pixels(data)?;

    if webp && before.width <= MAX_WEBP && before.height <= MAX_WEBP {
        // WebP kann nur 8 Bit, und eigene Farbangaben sollen nicht verloren gehen.
        let gamma = chunks.iter().find(|c| c.0 == b"gAMA").map(|c| c.1);
        let colors = has(b"iCCP")
            || has(b"cICP")
            || has(b"eXIf")
            || (!has(b"sRGB") && gamma.is_some_and(|g| g != 45_455u32.to_be_bytes()));
        if !colors
            && let Some(rgba) = before.rgba8()
            && let Some(new) = to_webp(&rgba, before.width, before.height)
            && new.len() < data.len()
            && from_webp(&new, before.width, before.height).is_some_and(|back| back == rgba)
        {
            return Some((new, Format::WebP));
        }
    }

    let new =
        oxipng::optimize_from_memory(data, &oxipng::Options::from_preset(OXIPNG_LEVEL)).ok()?;
    (new.len() < data.len() && pixels(&new)? == before).then_some((new, Format::Same))
}

/// Ein Bild als RGBA mit 16 Bit je Kanal: So sind alle Arten von PNG vergleichbar.
#[derive(PartialEq)]
struct Pixels {
    width: u32,
    height: u32,
    deep: bool,
    values: Vec<u16>,
}

impl Pixels {
    fn rgba8(&self) -> Option<Vec<u8>> {
        (!self.deep).then(|| self.values.iter().map(|v| (v >> 8) as u8).collect())
    }
}

fn pixels(data: &[u8]) -> Option<Pixels> {
    let mut decoder = png::Decoder::new(std::io::Cursor::new(data));
    decoder.set_transformations(png::Transformations::EXPAND);
    let mut reader = decoder.read_info().ok()?;
    let mut raw = vec![0; reader.output_buffer_size()?];
    let info = reader.next_frame(&mut raw).ok()?;
    raw.truncate(info.buffer_size());
    reader.finish().ok()?;
    let wide: Vec<u16> = if info.bit_depth == png::BitDepth::Sixteen {
        raw.as_chunks::<2>().0.iter().map(|b| u16::from_be_bytes([b[0], b[1]])).collect()
    } else {
        raw.iter().map(|&b| u16::from(b) * 257).collect()
    };
    let max = u16::MAX;
    let values: Vec<u16> = match info.color_type {
        png::ColorType::Grayscale => wide.iter().flat_map(|&g| [g, g, g, max]).collect(),
        png::ColorType::GrayscaleAlpha => {
            wide.as_chunks::<2>().0.iter().flat_map(|p| [p[0], p[0], p[0], p[1]]).collect()
        }
        png::ColorType::Rgb => {
            wide.as_chunks::<3>().0.iter().flat_map(|p| [p[0], p[1], p[2], max]).collect()
        }
        png::ColorType::Rgba => wide,
        png::ColorType::Indexed => return None,
    };
    // 16 Bit, die sich verlustfrei als 8 Bit schreiben lassen, zählen als 8 Bit.
    let deep = values.iter().any(|v| v % 257 != 0);
    Some(Pixels { width: info.width, height: info.height, deep, values })
}

fn to_webp(rgba: &[u8], width: u32, height: u32) -> Option<Vec<u8>> {
    use libwebp_sys::*;
    unsafe {
        let mut config = WebPConfig::new().ok()?;
        if WebPConfigLosslessPreset(&mut config, WEBP_LEVEL) == 0 {
            return None;
        }
        config.exact = 1; // auch die Farbe unsichtbarer Pixel behalten
        let mut picture = WebPPicture::new().ok()?;
        picture.use_argb = 1;
        picture.width = width as c_int;
        picture.height = height as c_int;
        let mut writer: WebPMemoryWriter = std::mem::zeroed();
        WebPMemoryWriterInit(&mut writer);
        picture.writer = Some(WebPMemoryWrite);
        picture.custom_ptr = (&raw mut writer).cast();
        let done = WebPPictureImportRGBA(&mut picture, rgba.as_ptr(), width as c_int * 4) != 0
            && WebPEncode(&config, &mut picture) != 0;
        let result = done.then(|| std::slice::from_raw_parts(writer.mem, writer.size).to_vec());
        WebPPictureFree(&mut picture);
        WebPMemoryWriterClear(&mut writer);
        result
    }
}

fn from_webp(data: &[u8], width: u32, height: u32) -> Option<Vec<u8>> {
    let (mut w, mut h) = (0, 0);
    unsafe {
        let raw = libwebp_sys::WebPDecodeRGBA(data.as_ptr(), data.len(), &mut w, &mut h);
        if raw.is_null() {
            return None;
        }
        let same = (w as u32, h as u32) == (width, height);
        let result =
            same.then(|| std::slice::from_raw_parts(raw, w as usize * h as usize * 4).to_vec());
        libwebp_sys::WebPFree(raw.cast());
        result
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Ein Farbverlauf mit etwas Unruhe, damit es etwas zu sparen gibt.
    fn png_image(color: png::ColorType, depth: png::BitDepth, text: bool) -> Vec<u8> {
        let (width, height) = (120u32, 80u32);
        let channels = color.samples() as u32 * if depth == png::BitDepth::Sixteen { 2 } else { 1 };
        let data: Vec<u8> =
            (0..width * height * channels).map(|i| ((i * 7 / 50) ^ (i / 99)) as u8).collect();
        let mut out = Vec::new();
        let mut encoder = png::Encoder::new(&mut out, width, height);
        encoder.set_color(color);
        encoder.set_depth(depth);
        encoder.set_compression(png::Compression::Fastest);
        if text {
            encoder.set_source_gamma(png::ScaledFloat::new(1.0));
        }
        let mut writer = encoder.write_header().unwrap();
        writer.write_image_data(&data).unwrap();
        writer.finish().unwrap();
        out
    }

    fn jpeg_image() -> Vec<u8> {
        unsafe {
            let mut encoder = Encoder::new();
            let info = &mut encoder.info;
            (info.image_width, info.image_height, info.input_components) = (200, 160, 3);
            info.in_color_space = J_COLOR_SPACE::JCS_RGB;
            jpeg_set_defaults(info);
            (info.optimize_coding, info.num_scans, info.scan_info) = (0, 0, ptr::null());
            jpeg_start_compress(info, 1);
            jpeg_write_marker(info, 0xFE, b"Notiz".as_ptr(), 5);
            for y in 0..160u32 {
                let row: Vec<u8> = (0..600u32).map(|x| (((x * y) / 40) ^ x) as u8).collect();
                jpeg_write_scanlines(info, &row.as_ptr(), 1);
            }
            jpeg_finish_compress(info);
            std::slice::from_raw_parts(encoder.out.0, encoder.out.1 as usize).to_vec()
        }
    }

    #[test]
    fn jpeg_gets_smaller_and_keeps_comment() {
        let old = jpeg_image();
        let (new, format) = optimize(&old, true).unwrap();
        assert!(new.len() < old.len() && format == Format::Same);
        assert!(same_jpeg(&old, &new));
        assert!(new.windows(5).any(|w| w == b"Notiz"));
    }

    #[test]
    fn broken_images_stay() {
        let jpeg = jpeg_image();
        for length in [3, 30, 700, jpeg.len() / 2, jpeg.len() - 10] {
            assert!(optimize(&jpeg[..length], true).is_none(), "{length}");
        }
        assert!(optimize(&[&jpeg[..], b"Anhang"].concat(), true).is_none());
        let png = png_image(png::ColorType::Rgb, png::BitDepth::Eight, false);
        for length in [8, 20, png.len() / 2, png.len() - 4] {
            assert!(optimize(&png[..length], true).is_none(), "{length}");
        }
        assert!(optimize(&[&png[..], b"Anhang"].concat(), true).is_none());
        assert!(optimize(b"kein Bild", true).is_none());
    }

    #[test]
    fn different_jpegs_are_noticed() {
        let old = jpeg_image();
        // Ein Byte in der Quantisierungstabelle: gleicher Aufbau, andere Pixel
        let table = old.windows(2).position(|w| w == b"\xff\xdb").unwrap() + 5;
        let mut other = old.clone();
        other[table] += 1;
        assert!(!same_jpeg(&old, &other));
    }

    #[test]
    fn png_keeps_pixels() {
        use png::{BitDepth::*, ColorType::*};
        for (color, depth) in [(Grayscale, Eight), (Rgb, Eight), (Rgba, Eight), (Rgb, Sixteen)] {
            let old = png_image(color, depth, false);
            let (new, format) = optimize(&old, false).unwrap();
            assert!(new.len() < old.len() && format == Format::Same);
            assert!(pixels(&old) == pixels(&new));
        }
    }

    #[test]
    fn webp_only_where_nothing_is_lost() {
        use png::{BitDepth::*, ColorType::*};
        let format =
            |color, depth, gamma| optimize(&png_image(color, depth, gamma), true).unwrap().1;
        assert_eq!(format(Rgb, Eight, false), Format::WebP);
        assert_eq!(format(Rgba, Eight, false), Format::WebP);
        assert_eq!(format(Rgb, Sixteen, false), Format::Same);
        assert_eq!(format(Rgb, Eight, true), Format::Same);
    }
}
