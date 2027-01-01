//! Schmale Anbindung an die offizielle UnRAR-Bibliothek von RARLAB.
//!
//! Das fertige Paket `unrar` taugt hier nicht: Bei mehrteiligen Archiven ruft die Bibliothek
//! beim Wechsel zum nächsten Teil in Speicher zurück, den das Paket schon freigegeben hat.

use std::ffi::{c_int, c_uint};
use std::path::Path;
use std::ptr;

use unrar_sys::*;

// UnRAR fragt unter Windows nach Benutzerrechten, bindet die Bibliothek dafür aber nicht ein.
#[cfg(windows)]
#[link(name = "advapi32")]
unsafe extern "C" {}

/// Fehlernummer der Bibliothek (`ERAR_…`) und ob sie schon beim Öffnen auftrat
#[derive(Debug)]
pub struct Error {
    pub code: c_int,
    pub opening: bool,
}

pub struct Header {
    pub name: String,
    pub size: u64,
    /// Datum (obere 16 Bit) und Uhrzeit wie in MS-DOS
    pub time: u32,
    pub directory: bool,
    pub encrypted: bool,
}

pub struct Archive {
    handle: *const Handle,
    /// Hier hinein schreibt `callback`, solange das Archiv offen ist. Deshalb ein Zeiger aus
    /// `Box::into_raw` mit fester Adresse, freigegeben erst nach dem Schließen.
    data: *mut Vec<u8>,
    pub multipart: bool,
}

extern "C" fn callback(message: UINT, data: LPARAM, p1: LPARAM, p2: LPARAM) -> c_int {
    match message {
        UCM_PROCESSDATA => {
            // Zwischen den Aufrufen der Bibliothek greift niemand sonst auf den Puffer zu.
            let data = unsafe { &mut *(data as *mut Vec<u8>) };
            if p2 > 0 {
                let new = unsafe { std::slice::from_raw_parts(p1 as *const u8, p2 as usize) };
                data.extend_from_slice(new);
            }
            1
        }
        // −1 bricht ab: Der nächste Teil fehlt, oder es wird nach einem Passwort gefragt.
        UCM_CHANGEVOLUME | UCM_CHANGEVOLUMEW if p2 == RAR_VOL_ASK => -1,
        UCM_CHANGEVOLUME | UCM_CHANGEVOLUMEW => 1,
        UCM_NEEDPASSWORD | UCM_NEEDPASSWORDW => -1,
        _ => 0,
    }
}

impl Archive {
    /// `list` liest nur die Namen, dann lassen sich die Dateien nur überspringen.
    pub fn open(path: &Path, list: bool) -> Result<Self, Error> {
        let data = Box::into_raw(Box::new(Vec::new()));
        let mode = if list { RAR_OM_LIST } else { RAR_OM_EXTRACT };
        let name = native_path(path);
        #[cfg(windows)]
        let mut request = OpenArchiveDataEx::new(ptr::null(), mode);
        #[cfg(windows)]
        {
            request.archive_name_w = name.as_ptr();
        }
        #[cfg(not(windows))]
        let mut request = OpenArchiveDataEx::new(name.as_ptr().cast(), mode);
        request.callback = Some(callback);
        request.user_data = data as LPARAM;
        let handle = unsafe { RAROpenArchiveEx(&raw mut request) };
        if handle.is_null() || request.open_result != ERAR_SUCCESS as c_uint {
            unsafe {
                if !handle.is_null() {
                    RARCloseArchive(handle);
                }
                drop(Box::from_raw(data));
            }
            return Err(Error { code: request.open_result as c_int, opening: true });
        }
        Ok(Self { handle, data, multipart: request.flags & ROADF_VOLUME != 0 })
    }

    /// Der nächste Eintrag. Danach muss `skip` oder `read` folgen.
    pub fn next(&mut self) -> Result<Option<Header>, Error> {
        let mut header = Box::new(HeaderDataEx::default());
        match unsafe { RARReadHeaderEx(self.handle, &raw mut *header) } {
            ERAR_SUCCESS => {}
            ERAR_END_ARCHIVE => return Ok(None),
            code => return Err(Error { code, opening: false }),
        }
        let end = header.filename_w.iter().position(|&c| c == 0).unwrap_or(1024);
        Ok(Some(Header {
            name: native_name(&header.filename_w[..end]),
            size: u64::from(header.unp_size_high) << 32 | u64::from(header.unp_size),
            time: header.file_time,
            directory: header.flags & RHDF_DIRECTORY != 0,
            encrypted: header.flags & RHDF_ENCRYPTED != 0,
        }))
    }

    pub fn skip(&mut self) -> Result<(), Error> {
        self.process(RAR_SKIP)
    }

    /// Entpackt den Eintrag in den Speicher; die Bibliothek prüft dabei die Prüfsumme.
    pub fn read(&mut self) -> Result<Vec<u8>, Error> {
        unsafe { (*self.data).clear() };
        self.process(RAR_TEST)?;
        Ok(unsafe { std::mem::take(&mut *self.data) })
    }

    fn process(&mut self, operation: c_int) -> Result<(), Error> {
        match unsafe { RARProcessFileW(self.handle, operation, ptr::null(), ptr::null()) } {
            ERAR_SUCCESS => Ok(()),
            code => Err(Error { code, opening: false }),
        }
    }
}

impl Drop for Archive {
    fn drop(&mut self) {
        unsafe {
            RARCloseArchive(self.handle);
            drop(Box::from_raw(self.data));
        }
    }
}

#[cfg(windows)]
fn native_path(path: &Path) -> Vec<u16> {
    std::os::windows::ffi::OsStrExt::encode_wide(path.as_os_str()).chain([0]).collect()
}

#[cfg(windows)]
fn native_name(name: &[u16]) -> String {
    String::from_utf16_lossy(name)
}

#[cfg(not(windows))]
fn native_path(path: &Path) -> Vec<u8> {
    path.as_os_str().as_encoded_bytes().iter().copied().chain([0]).collect()
}

#[cfg(not(windows))]
fn native_name(name: &[WCHAR]) -> String {
    name.iter().map(|&c| char::from_u32(c as u32).unwrap_or('\u{FFFD}')).collect()
}
