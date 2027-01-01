fn main() {
    println!("cargo:rerun-if-changed=icon.ico");
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("windows") {
        let mut resource = winresource::WindowsResource::new();
        resource
            .set_icon("icon.ico")
            .set("ProductName", "Yomibako Konverter")
            .set("FileDescription", "Yomibako Konverter")
            .set_language(0x0407);
        resource.compile().expect("Symbol und Versionsangaben einbetten");
    }
}
