use sha2::{Digest, Sha256};
use std::{fs, io::Write, path::Path, process::Command};
use tempfile::tempdir;

fn cli() -> Command {
    Command::new(env!("CARGO_BIN_EXE_obs-ci"))
}

#[test]
fn full_matrix_and_linux_subset() {
    for (profile, count) in [("full", 8), ("linux-obs32", 1), ("linux", 2)] {
        let result = cli()
            .args([
                "plan",
                "--module",
                "example",
                "--minimum-tests",
                "9",
                "--profile",
                profile,
            ])
            .output()
            .unwrap();
        assert!(result.status.success(), "{:?}", result);
        let json: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
        assert_eq!(json["include"].as_array().unwrap().len(), count);
        assert_eq!(json["include"][0]["target"], "linux-x86_64");
        assert_eq!(json["include"][0]["obs"], "32.2.0");
    }
}

#[test]
fn plan_rejects_invalid_inputs() {
    for args in [
        vec!["--module", "../bad", "--minimum-tests", "1"],
        vec!["--module", "ok", "--minimum-tests", "0"],
        vec![
            "--module",
            "ok",
            "--minimum-tests",
            "1",
            "--profile",
            "unknown",
        ],
        vec!["--module", "ok", "--minimum-tests", "1", "--source-package"],
        vec![
            "--module",
            "ok",
            "--minimum-tests",
            "1",
            "--package-name",
            "bad/name",
        ],
    ] {
        assert!(
            !cli()
                .arg("plan")
                .args(args)
                .output()
                .unwrap()
                .status
                .success()
        );
    }
}

fn write_manifest(path: &Path) {
    let digest = Sha256::digest(fs::read(path).unwrap());
    fs::write(
        path.with_file_name("SHA256SUMS"),
        format!(
            "{digest:x}  {}\n",
            path.file_name().unwrap().to_str().unwrap()
        ),
    )
    .unwrap();
}

fn zip_package(path: &Path, names: &[&str]) {
    let mut z = zip::ZipWriter::new(fs::File::create(path).unwrap());
    for name in names {
        z.start_file(*name, zip::write::SimpleFileOptions::default())
            .unwrap();
        z.write_all(b"module").unwrap();
    }
    z.finish().unwrap();
    write_manifest(path);
}

#[test]
fn audit_is_read_only_and_rejects_invalid_archives() {
    let dir = tempdir().unwrap();
    let archive = dir.path().join("example-test.zip");
    zip_package(&archive, &["example/bin/plugin.dll"]);
    let original = fs::read(&archive).unwrap();
    let manifest = fs::read(archive.with_file_name("SHA256SUMS")).unwrap();
    let result = cli().arg("audit").arg(&archive).output().unwrap();
    assert!(result.status.success(), "{:?}", result);
    let json: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
    assert_eq!(json["regular_files"], 1);
    assert_eq!(fs::read(&archive).unwrap(), original);
    assert_eq!(
        fs::read(archive.with_file_name("SHA256SUMS")).unwrap(),
        manifest
    );
    fs::write(&archive, b"not an archive").unwrap();
    assert!(
        !cli()
            .arg("audit")
            .arg(&archive)
            .output()
            .unwrap()
            .status
            .success()
    );
    write_manifest(&archive);
    assert!(
        !cli()
            .arg("audit")
            .arg(&archive)
            .output()
            .unwrap()
            .status
            .success()
    );
    for names in [
        vec![],
        vec!["../outside"],
        vec!["example/.git/config"],
        vec!["example/File", "example/file"],
        vec!["example", "example/file"],
    ] {
        zip_package(&archive, &names);
        assert!(
            !cli()
                .arg("audit")
                .arg(&archive)
                .output()
                .unwrap()
                .status
                .success(),
            "{names:?}"
        );
    }
}

#[test]
fn matrix_filters_and_source_host_are_deterministic() {
    let result = cli()
        .args([
            "plan",
            "--module",
            "example",
            "--minimum-tests",
            "1",
            "--driver",
            "caller",
            "--source-package",
            "--targets",
            "windows-x64,linux-x86_64",
            "--obs-versions",
            "33.0.3",
        ])
        .output()
        .unwrap();
    assert!(result.status.success(), "{:?}", result);
    let json: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
    let rows = json["include"].as_array().unwrap();
    assert_eq!(rows.len(), 2);
    assert_eq!(rows[0]["target"], "linux-x86_64");
    assert_eq!(rows[0]["obs"], "33.0.3");
    assert_eq!(rows[0]["emit_source"], true);
    assert_eq!(rows[1]["emit_source"], false);
    for args in [
        vec![
            "--targets",
            "windows-x64",
            "--source-package",
            "--driver",
            "caller",
        ],
        vec!["--targets", "bogus"],
        vec!["--targets", "linux-x86_64,linux-x86_64"],
        vec!["--obs-versions", "33.0.3", "--profile", "linux-obs32"],
    ] {
        assert!(
            !cli()
                .args(["plan", "--module", "example", "--minimum-tests", "1"])
                .args(args)
                .output()
                .unwrap()
                .status
                .success()
        );
    }
}

fn tar_package(path: &Path, entries: &[(&str, &[u8])]) {
    let file = fs::File::create(path).unwrap();
    let encoder = flate2::write::GzEncoder::new(file, flate2::Compression::default());
    let mut archive = tar::Builder::new(encoder);
    for (name, data) in entries {
        let mut header = tar::Header::new_gnu();
        header.set_size(data.len() as u64);
        header.set_mode(0o644);
        archive.append_data(&mut header, name, *data).unwrap();
    }
    archive.into_inner().unwrap().finish().unwrap();
    write_manifest(path);
}

#[test]
fn source_audit_checks_manifest_and_binary_payload() {
    let dir = tempdir().unwrap();
    let source_dir = dir.path().join("source");
    let binary_dir = dir.path().join("binary");
    fs::create_dir_all(&source_dir).unwrap();
    fs::create_dir_all(&binary_dir).unwrap();
    let source = source_dir.join("example-source.tar.gz");
    let binary = binary_dir.join("example-test.tar.gz");
    tar_package(
        &source,
        &[("example/COPYING", b"license"), ("example/main.c", b"code")],
    );
    tar_package(&binary, &[("example/bin/plugin.so", b"module")]);
    let digest = Sha256::digest(b"module");
    let payload = source_dir.join("PAYLOAD-SHA256SUMS");
    let valid = format!("{digest:x}  example/bin/plugin.so\n");
    fs::write(&payload, &valid).unwrap();
    let run = || {
        cli()
            .arg("audit-source")
            .arg(&source)
            .arg("--binary")
            .arg(&binary)
            .output()
            .unwrap()
    };
    let result = run();
    assert!(result.status.success(), "{:?}", result);
    let receipt: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
    assert_eq!(receipt["payload_entries"], 1);
    assert_eq!(receipt["payload_verified"], true);
    for bad in [
        String::new(),
        format!("{digest:x}  ../escape\n"),
        format!("{valid}{valid}"),
        format!("{:064}  example/bin/plugin.so\n", 0),
        format!("{digest:x}  example/other.so\n"),
        format!("{valid}{digest:x}  example/extra.so\n"),
    ] {
        fs::write(&payload, bad).unwrap();
        assert!(!run().status.success());
    }
    fs::write(&payload, &valid).unwrap();
    tar_package(
        &source,
        &[
            ("example/COPYING", b"license"),
            ("example/module.so.1", b"binary"),
        ],
    );
    assert!(!run().status.success());
    tar_package(&source, &[("example/main.c", b"code")]);
    assert!(!run().status.success());
    tar_package(
        &source,
        &[("example/COPYING", b"license"), ("other/main.c", b"code")],
    );
    assert!(!run().status.success());
}

#[test]
fn handoff_preserves_bytes_and_exact_filename() {
    let dir = tempdir().unwrap();
    let old = dir.path().join("Example-test.zip");
    zip_package(&old, &["example/module.dll"]);
    let original = fs::read(&old).unwrap();
    let manifest = old.with_file_name("SHA256SUMS");
    let run = |name: &str| {
        cli()
            .arg("handoff")
            .arg(&old)
            .arg("--public-name")
            .arg(name)
            .output()
            .unwrap()
    };
    let before = fs::read(&manifest).unwrap();
    let collision = dir.path().join("other-test.zip");
    fs::write(&collision, b"do not overwrite").unwrap();
    for invalid in [
        "../escape.zip",
        "other-test.zip",
        "example-test.tar.gz",
        "CON.zip",
    ] {
        assert!(!run(invalid).status.success(), "{invalid}");
        assert_eq!(fs::read(&old).unwrap(), original);
        assert_eq!(fs::read(&manifest).unwrap(), before);
        assert_eq!(fs::read(&collision).unwrap(), b"do not overwrite");
    }
    let result = run("example-test.zip");
    assert!(result.status.success(), "{result:?}");
    let new = dir.path().join("example-test.zip");
    assert_eq!(fs::read(&new).unwrap(), original);
    assert!(
        !fs::read_dir(dir.path())
            .unwrap()
            .any(|entry| entry.unwrap().file_name() == "Example-test.zip")
    );
    assert_eq!(
        fs::read_to_string(&manifest).unwrap(),
        format!("{:x}  example-test.zip\n", Sha256::digest(&original))
    );
    assert!(
        cli()
            .arg("audit")
            .arg(&new)
            .output()
            .unwrap()
            .status
            .success()
    );
    assert!(
        cli()
            .arg("handoff")
            .arg(&new)
            .args(["--public-name", "example-test.zip"])
            .output()
            .unwrap()
            .status
            .success()
    );
}

#[test]
fn handoff_does_not_modify_unverified_package() {
    let dir = tempdir().unwrap();
    let old = dir.path().join("example-test.zip");
    zip_package(&old, &["example/module.dll"]);
    let manifest = old.with_file_name("SHA256SUMS");
    let before = fs::read(&manifest).unwrap();
    fs::write(&old, b"tampered").unwrap();
    let result = cli()
        .arg("handoff")
        .arg(&old)
        .args(["--public-name", "public-test.zip"])
        .output()
        .unwrap();
    assert!(!result.status.success());
    assert_eq!(fs::read(&old).unwrap(), b"tampered");
    assert_eq!(fs::read(&manifest).unwrap(), before);
    assert!(!dir.path().join("public-test.zip").exists());
}

#[test]
fn inspect_module_rejects_fake_or_missing_binary() {
    let dir = tempdir().unwrap();
    let archive = dir.path().join("example-test.zip");
    for names in [
        &["example/bin/64bit/example.dll"][..],
        &["example/readme.txt"][..],
    ] {
        zip_package(&archive, names);
        let result = cli()
            .arg("inspect-module")
            .arg(&archive)
            .args([
                "--module",
                "example",
                "--target",
                "windows-x64",
                "--obs-version",
                "32.2.0",
            ])
            .output()
            .unwrap();
        assert!(!result.status.success());
    }
    // A valid invocation must not fail at CLI parsing, even if binary verification fails.
    let help = cli().args(["inspect-module", "--help"]).output().unwrap();
    assert!(help.status.success());
}

#[test]
fn inspect_real_compiled_module_and_reject_missing_export() {
    let dir = tempdir().unwrap();
    let (target, member, extension, expected_format) =
        match (std::env::consts::OS, std::env::consts::ARCH) {
            ("linux", "x86_64") => (
                "linux-x86_64",
                "example/bin/64bit/example.so",
                "tar.gz",
                "ELF",
            ),
            ("windows", "x86_64") => ("windows-x64", "example/bin/64bit/example.dll", "zip", "PE"),
            ("macos", "aarch64") => (
                "macos-arm64",
                "example.plugin/Contents/MacOS/example",
                "zip",
                "Mach-O",
            ),
            ("macos", "x86_64") => (
                "macos-x86_64",
                "example.plugin/Contents/MacOS/example",
                "zip",
                "Mach-O",
            ),
            _ => return,
        };
    let source = dir.path().join("module.rs");
    let binary = dir
        .path()
        .join(format!("fixture{}", std::env::consts::DLL_SUFFIX));
    let archive = dir.path().join(format!("example-test.{extension}"));
    for complete in [true, false] {
        let mut code = String::from(
            "#[unsafe(no_mangle)] pub extern \"C\" fn obs_module_load() -> bool { true }\n\
             #[unsafe(no_mangle)] pub extern \"C\" fn obs_module_set_pointer(_: *mut u8) {}\n",
        );
        if complete {
            code.push_str(
                "#[unsafe(no_mangle)] pub extern \"C\" fn obs_module_ver() -> u32 { 1 }\n",
            );
        }
        fs::write(&source, code).unwrap();
        let rustc = std::env::var_os("RUSTC").unwrap_or_else(|| "rustc".into());
        let result = Command::new(rustc)
            .args([
                "--crate-type",
                "cdylib",
                "--edition",
                "2024",
                "--crate-name",
                "fixture",
            ])
            .arg(&source)
            .arg("-o")
            .arg(&binary)
            .output()
            .unwrap();
        assert!(result.status.success(), "{result:?}");
        let bytes = fs::read(&binary).unwrap();
        if extension == "zip" {
            let mut z = zip::ZipWriter::new(fs::File::create(&archive).unwrap());
            z.start_file(member, zip::write::SimpleFileOptions::default())
                .unwrap();
            z.write_all(&bytes).unwrap();
            z.finish().unwrap();
            write_manifest(&archive);
        } else {
            tar_package(&archive, &[(member, &bytes)]);
        }
        let result = cli()
            .arg("inspect-module")
            .arg(&archive)
            .args([
                "--module",
                "example",
                "--target",
                target,
                "--obs-version",
                "32.2.0",
            ])
            .output()
            .unwrap();
        assert_eq!(result.status.success(), complete, "{result:?}");
        if complete {
            let receipt: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
            assert_eq!(receipt["format"], expected_format);
            assert_eq!(receipt["required_exports"].as_array().unwrap().len(), 3);
            if target == "linux-x86_64" {
                let flat = dir.path().join("flat-test.tar.gz");
                tar_package(&flat, &[("bin/64bit/example.so", &bytes)]);
                let inspect = |archive: &Path, version: &str, flat: bool| {
                    let mut cmd = cli();
                    cmd.arg("inspect-module").arg(archive).args([
                        "--module",
                        "example",
                        "--target",
                        target,
                        "--obs-version",
                        version,
                    ]);
                    if flat {
                        cmd.arg("--flat-linux-legacy");
                    }
                    cmd.output().unwrap()
                };
                assert!(!inspect(&flat, "32.2.0", false).status.success());
                let result = inspect(&flat, "32.2.0", true);
                assert!(result.status.success(), "{result:?}");
                let flat_receipt: serde_json::Value =
                    serde_json::from_slice(&result.stdout).unwrap();
                assert_eq!(flat_receipt["module_path"], "bin/64bit/example.so");
                assert!(!inspect(&archive, "32.2.0", true).status.success());
                assert!(!inspect(&flat, "33.0.3", true).status.success());
            }

            if target == "windows-x64" {
                let extended = cli()
                    .arg("inspect-pe-abi")
                    .arg(&archive)
                    .args(["--module", "example", "--obs-version", "32.2.0"])
                    .output()
                    .unwrap();
                assert!(extended.status.success(), "{extended:?}");
                let report: serde_json::Value = serde_json::from_slice(&extended.stdout).unwrap();
                assert_eq!(report["module"], receipt);
                assert_eq!(report["runtime_qualified"], false);
            }
            if target.starts_with("macos-") {
                let wrong = if target == "macos-arm64" {
                    "macos-x86_64"
                } else {
                    "macos-arm64"
                };
                assert!(
                    !cli()
                        .arg("inspect-module")
                        .arg(&archive)
                        .args([
                            "--module",
                            "example",
                            "--target",
                            wrong,
                            "--obs-version",
                            "32.2.0"
                        ])
                        .output()
                        .unwrap()
                        .status
                        .success()
                );
            }
        } else {
            assert!(String::from_utf8_lossy(&result.stderr).contains("obs_module_ver"));
        }
    }
}

#[test]
fn handoff_rejects_distinct_case_only_hardlink_and_renames_normally() {
    let dir = tempdir().unwrap();
    let old = dir.path().join("Example-test.zip");
    zip_package(&old, &["example/module.dll"]);
    let original = fs::read(&old).unwrap();
    let alias = dir.path().join("example-test.zip");
    // On a case-sensitive filesystem, this is a separate destination
    // directory entry even though its inode is the same.
    if !alias.exists() {
        fs::hard_link(&old, &alias).unwrap();
        let result = cli()
            .arg("handoff")
            .arg(&old)
            .args(["--public-name", "example-test.zip"])
            .output()
            .unwrap();
        assert!(!result.status.success());
        assert_eq!(fs::read(&alias).unwrap(), original);
        fs::remove_file(&alias).unwrap();
    }
    let result = cli()
        .arg("handoff")
        .arg(&old)
        .args(["--public-name", "public-test.zip"])
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    assert_eq!(
        fs::read(dir.path().join("public-test.zip")).unwrap(),
        original
    );
    assert!(!old.exists());
}

#[test]
fn sdk_plans_preserve_distinct_qualified_recipes() {
    let run = |version: &str, recipe: &str| {
        cli()
            .args(["sdk-plan", "--obs-version", version, "--recipe", recipe])
            .output()
            .unwrap()
    };
    let streaming = run("32.2.0", "streaming-minimal");
    assert!(streaming.status.success(), "{streaming:?}");
    let a: serde_json::Value = serde_json::from_slice(&streaming.stdout).unwrap();
    assert_eq!(
        a["source_sha256"],
        "c333e4a7d5c4a94c7bb4833f046368e0ac5e981fb3964ca4981b23be1dfbda4a"
    );
    assert!(
        a["cmake_options"]
            .as_array()
            .unwrap()
            .iter()
            .any(|x| x == "-DENABLE_SCRIPTING=OFF")
    );
    let standard = run("32.2.0", "legacy-core");
    assert!(standard.status.success());
    let b: serde_json::Value = serde_json::from_slice(&standard.stdout).unwrap();
    assert!(
        !b["cmake_options"]
            .as_array()
            .unwrap()
            .iter()
            .any(|x| x == "-DENABLE_SCRIPTING=OFF")
    );
    assert_ne!(a["recipe_sha256"], b["recipe_sha256"]);
    assert!(run("33.0.3", "streaming-minimal").status.success());
    assert!(run("33.0.1", "legacy-core").status.success());
    for (version, recipe) in [
        ("33.0.3", "legacy-core"),
        ("33.0.1", "streaming-minimal"),
        ("latest", "legacy-core"),
        ("32.2.0", "unknown"),
    ] {
        assert!(!run(version, recipe).status.success());
    }
}

#[test]
fn sdk_source_rejects_mismatched_bytes() {
    let dir = tempdir().unwrap();
    let archive = dir.path().join("obs-studio-32.2.0.tar.gz");
    fs::write(&archive, b"not pinned OBS source").unwrap();
    let result = cli()
        .args([
            "sdk-verify-source",
            "--obs-version",
            "32.2.0",
            "--recipe",
            "legacy-core",
        ])
        .arg(&archive)
        .output()
        .unwrap();
    assert!(!result.status.success());
    assert!(String::from_utf8_lossy(&result.stderr).contains("SHA-256"));
}

#[test]
fn sdk_fetch_rejects_corrupt_existing_cache_without_replacing_it() {
    let dir = tempdir().unwrap();
    let folder = dir
        .path()
        .join("c333e4a7d5c4a94c7bb4833f046368e0ac5e981fb3964ca4981b23be1dfbda4a");
    fs::create_dir(&folder).unwrap();
    let archive = folder.join("obs-studio-32.2.0.tar.gz");
    fs::write(&archive, b"corrupt existing source").unwrap();
    let result = cli()
        .args([
            "sdk-fetch",
            "--obs-version",
            "32.2.0",
            "--recipe",
            "legacy-core",
            "--cache",
        ])
        .arg(dir.path())
        .output()
        .unwrap();
    assert!(!result.status.success());
    assert!(String::from_utf8_lossy(&result.stderr).contains("SHA-256"));
    assert_eq!(fs::read(&archive).unwrap(), b"corrupt existing source");
}

#[test]
fn sdk_quarantine_preserves_rejected_bytes_and_frees_cache_slot() {
    let dir = tempdir().unwrap();
    let folder = dir
        .path()
        .join("c333e4a7d5c4a94c7bb4833f046368e0ac5e981fb3964ca4981b23be1dfbda4a");
    fs::create_dir(&folder).unwrap();
    let archive = folder.join("obs-studio-32.2.0.tar.gz");
    fs::write(&archive, b"corrupt existing source").unwrap();
    let run = || {
        cli()
            .args([
                "sdk-quarantine-source",
                "--obs-version",
                "32.2.0",
                "--recipe",
                "legacy-core",
                "--cache",
            ])
            .arg(dir.path())
            .output()
            .unwrap()
    };
    let result = run();
    assert!(
        result.status.success(),
        "{}",
        String::from_utf8_lossy(&result.stderr)
    );
    let receipt: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
    let retained = std::path::PathBuf::from(receipt["quarantined"].as_str().unwrap());
    assert_eq!(fs::read(&retained).unwrap(), b"corrupt existing source");
    assert!(!archive.exists());
    assert!(!run().status.success());
    assert_eq!(fs::read(&retained).unwrap(), b"corrupt existing source");
}

#[cfg(unix)]
#[test]
fn sdk_fetch_refuses_symlinked_content_address_directory() {
    let dir = tempdir().unwrap();
    let outside = tempdir().unwrap();
    let folder = dir
        .path()
        .join("c333e4a7d5c4a94c7bb4833f046368e0ac5e981fb3964ca4981b23be1dfbda4a");
    std::os::unix::fs::symlink(outside.path(), &folder).unwrap();
    let archive = outside.path().join("obs-studio-32.2.0.tar.gz");
    fs::write(&archive, b"external file").unwrap();
    let result = cli()
        .args([
            "sdk-fetch",
            "--obs-version",
            "32.2.0",
            "--recipe",
            "legacy-core",
            "--cache",
        ])
        .arg(dir.path())
        .output()
        .unwrap();
    assert!(!result.status.success());
    assert!(String::from_utf8_lossy(&result.stderr).contains("cache directory"));
    assert_eq!(fs::read(&archive).unwrap(), b"external file");
}

#[cfg(target_os = "linux")]
#[test]
fn sdk_fingerprint_tracks_recipe_and_install_prefix() {
    let dir = tempdir().unwrap();
    let run = |recipe: &str, prefix: &Path| {
        let result = cli()
            .args([
                "sdk-fingerprint",
                "--obs-version",
                "32.2.0",
                "--recipe",
                recipe,
                "--work",
            ])
            .arg(prefix)
            .output()
            .unwrap();
        assert!(result.status.success(), "{result:?}");
        serde_json::from_slice::<serde_json::Value>(&result.stdout).unwrap()
    };
    let a = run("legacy-core", &dir.path().join("a"));
    assert_eq!(a, run("legacy-core", &dir.path().join("a")));
    assert_ne!(
        a["cache_key"],
        run("streaming-minimal", &dir.path().join("a"))["cache_key"]
    );
    assert_ne!(
        a["cache_key"],
        run("legacy-core", &dir.path().join("b"))["cache_key"]
    );
    assert_eq!(a["cache_key"].as_str().unwrap().len(), 64);
    let before = dir.path().join("before.json");
    let after = dir.path().join("after.json");
    fs::write(&before, serde_json::to_vec(&a).unwrap()).unwrap();
    let compare = |candidate: &serde_json::Value| {
        fs::write(&after, serde_json::to_vec(candidate).unwrap()).unwrap();
        cli()
            .arg("sdk-fingerprint-diff")
            .arg(&before)
            .arg(&after)
            .output()
            .unwrap()
    };
    let same = compare(&a);
    assert!(same.status.success(), "{same:?}");
    let report: serde_json::Value = serde_json::from_slice(&same.stdout).unwrap();
    assert_eq!(report["same_fingerprint"], true);
    assert_eq!(report["changed"], serde_json::json!([]));
    let b = run("streaming-minimal", &dir.path().join("b"));
    let different = compare(&b);
    assert!(different.status.success(), "{different:?}");
    let report: serde_json::Value = serde_json::from_slice(&different.stdout).unwrap();
    assert_eq!(report["same_fingerprint"], false);
    assert_eq!(
        report["changed"],
        serde_json::json!(["recipe_sha256", "work"])
    );
    assert_eq!(report["before_cache_key"], a["cache_key"]);
    assert_eq!(report["after_cache_key"], b["cache_key"]);
    let mut tampered = b;
    tampered["work"] = serde_json::json!("/different");
    let invalid = compare(&tampered);
    assert!(!invalid.status.success());
    assert!(invalid.stdout.is_empty());
    assert!(String::from_utf8_lossy(&invalid.stderr).contains("fingerprint digest mismatch"));
}

#[test]
fn pack_stage_and_emit_verified_payload_manifest() {
    for ext in ["tar.gz", "zip"] {
        let temp = tempdir().unwrap();
        let stage = temp.path().join("stage");
        fs::create_dir_all(stage.join("example/data")).unwrap();
        fs::write(stage.join("example/module"), b"native").unwrap();
        fs::write(stage.join("example/data/empty"), b"").unwrap();
        fs::write(stage.join("example/LICENSE"), b"license").unwrap();
        let output = temp.path().join("output");
        let name = format!("example-test.{ext}");
        let run = || {
            cli()
                .arg("pack")
                .arg("--stage")
                .arg(&stage)
                .arg("--output")
                .arg(&output)
                .args(["--archive-name", &name])
                .output()
                .unwrap()
        };
        let result = run();
        assert!(result.status.success(), "{:?}", result);
        let archive = output.join(&name);
        let original = fs::read(&archive).unwrap();
        let receipt: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
        assert_eq!(receipt["regular_files"], 3);
        let result = cli()
            .arg("payload-manifest")
            .arg(&archive)
            .output()
            .unwrap();
        assert!(result.status.success(), "{:?}", result);
        let expected = [
            ("example/LICENSE", b"license".as_slice()),
            ("example/data/empty", b"".as_slice()),
            ("example/module", b"native".as_slice()),
        ]
        .iter()
        .map(|(name, content)| format!("{:x}  {name}\n", Sha256::digest(content)))
        .collect::<String>();
        assert_eq!(String::from_utf8(result.stdout).unwrap(), expected);
        assert!(!run().status.success());
        assert_eq!(fs::read(&archive).unwrap(), original);
        fs::write(stage.join("example/data/secret.pdb"), b"debug").unwrap();
        let bad = temp.path().join("bad");
        assert!(
            !cli()
                .arg("pack")
                .arg("--stage")
                .arg(&stage)
                .arg("--output")
                .arg(&bad)
                .args(["--archive-name", &name])
                .output()
                .unwrap()
                .status
                .success()
        );
        assert!(!bad.exists());
    }
}

#[cfg(unix)]
#[test]
fn pack_refuses_links_and_case_collisions_without_output() {
    let temp = tempdir().unwrap();
    let stage = temp.path().join("stage");
    fs::create_dir(&stage).unwrap();
    fs::write(stage.join("File"), b"data").unwrap();
    let output = temp.path().join("out");
    let rejected = || {
        let result = cli()
            .arg("pack")
            .arg("--stage")
            .arg(&stage)
            .arg("--output")
            .arg(&output)
            .args(["--archive-name", "example-test.zip"])
            .output()
            .unwrap();
        assert!(!result.status.success());
        assert!(!output.exists());
    };
    std::os::unix::fs::symlink(stage.join("File"), stage.join("linked")).unwrap();
    rejected();
    fs::remove_file(stage.join("linked")).unwrap();
    // Case-sensitive Linux supports both names; insensitive macOS may not.
    if !stage.join("file").exists() {
        fs::write(stage.join("file"), b"other").unwrap();
        rejected();
    }
}

#[test]
fn audit_rejects_excessive_depth_in_both_formats() {
    let dir = tempdir().unwrap();
    let deep = format!("{}/payload", "nested/".repeat(65).trim_end_matches('/'));
    for extension in ["zip", "tar.gz"] {
        let path = dir.path().join(format!("depth.{extension}"));
        if extension == "zip" {
            zip_package(&path, &[&deep]);
        } else {
            tar_package(&path, &[(&deep, b"payload")]);
        }
        let result = cli().arg("audit").arg(&path).output().unwrap();
        assert!(
            !result.status.success(),
            "{extension} accepted excessive depth"
        );
        assert!(
            String::from_utf8_lossy(&result.stderr).contains("depth"),
            "{result:?}"
        );
    }
}

#[test]
fn streaming_tar_requires_matching_manifest_before_any_receipt() {
    let dir = tempdir().unwrap();
    let archive = dir.path().join("example-test.tar.gz");
    tar_package(&archive, &[("example/module", b"payload")]);
    let valid = fs::read(archive.with_file_name("SHA256SUMS")).unwrap();
    let mut wrong = valid.clone();
    wrong[0] = if wrong[0] == b'a' { b'b' } else { b'a' };
    fs::write(archive.with_file_name("SHA256SUMS"), wrong).unwrap();
    for command in ["audit", "payload-manifest"] {
        let result = cli().arg(command).arg(&archive).output().unwrap();
        assert!(!result.status.success(), "{result:?}");
        assert!(result.stdout.is_empty(), "{result:?}");
        assert!(
            String::from_utf8_lossy(&result.stderr).contains("SHA-256 mismatch"),
            "{result:?}"
        );
    }
    fs::write(archive.with_file_name("SHA256SUMS"), valid).unwrap();
    let result = cli().arg("audit").arg(&archive).output().unwrap();
    assert!(result.status.success(), "{result:?}");
    let receipt: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
    assert_eq!(
        receipt["sha256"],
        format!("{:x}", Sha256::digest(fs::read(&archive).unwrap()))
    );
}

#[test]
fn catalog_and_capabilities_preserve_sdk_contracts() {
    let catalog = cli().arg("catalog").output().unwrap();
    assert!(catalog.status.success(), "{catalog:?}");
    let value: serde_json::Value = serde_json::from_slice(&catalog.stdout).unwrap();
    assert_eq!(value["schema"], 1);
    let versions = value["versions"].as_array().unwrap();
    let historical = versions.iter().find(|v| v["version"] == "33.0.1").unwrap();
    assert!(historical["layout"].is_null());
    assert_eq!(
        historical["linux_recipes"],
        serde_json::json!(["legacy-core"])
    );
    assert_eq!(value["matrix"].as_array().unwrap().len(), 8);
    for (version, recipe, hash) in [
        (
            "32.2.0",
            "legacy-core",
            "d7f55c28b23ecb664077404df0d287398b8a990e9137165c2f67b094934209db",
        ),
        (
            "32.2.0",
            "streaming-minimal",
            "aa4b1a9a8c49091fb6318673bf5b29a9178fa078160ba0c6433facba9793a04e",
        ),
        (
            "33.0.1",
            "legacy-core",
            "d84802120d2ca9332e2337916d3407485fa4de4f2f2b9150bd7f9a47990e67de",
        ),
        (
            "33.0.3",
            "streaming-minimal",
            "16e9ae3b85ff323b7439931ea0ce7f7b4e2adc657b5c8a2b966595f4e6a9865c",
        ),
    ] {
        let result = cli()
            .args(["sdk-plan", "--obs-version", version, "--recipe", recipe])
            .output()
            .unwrap();
        assert!(result.status.success());
        let plan: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
        assert_eq!(plan["recipe_sha256"], hash);
    }
    let caps = cli()
        .args([
            "capabilities",
            "--require",
            "catalog-v1,sdk-fingerprint-diff-v1",
        ])
        .output()
        .unwrap();
    assert!(caps.status.success(), "{caps:?}");
    let report: serde_json::Value = serde_json::from_slice(&caps.stdout).unwrap();
    assert_eq!(report["schema"], 1);
    assert!(
        report["capabilities"]
            .as_array()
            .unwrap()
            .contains(&serde_json::json!("catalog-v1"))
    );
    for requirement in ["nonexistent-v1", "catalog-v1,catalog-v1"] {
        let fail = cli()
            .args(["capabilities", "--require", requirement])
            .output()
            .unwrap();
        assert!(!fail.status.success());
        assert!(fail.stdout.is_empty());
    }
}

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
#[test]
fn elf_abi_reports_real_versioned_imports_and_search_paths() {
    let dir = tempdir().unwrap();
    let provider = dir.path().join("provider.c");
    let map = dir.path().join("provider.map");
    let library = dir.path().join("libprovider.so");
    fs::write(&provider, "int example_api(void) { return 42; }").unwrap();
    fs::write(&map, "EXAMPLE_1.10 { global: example_api; local: *; };").unwrap();
    assert!(
        Command::new("cc")
            .args(["-shared", "-fPIC", "-Wl,-soname,libprovider.so"])
            .arg(format!("-Wl,--version-script={}", map.display()))
            .arg(&provider)
            .arg("-o")
            .arg(&library)
            .status()
            .unwrap()
            .success()
    );
    let source = dir.path().join("module.c");
    let binary = dir.path().join("example.so");
    fs::write(&source, r#"
extern int example_api(void);
extern void optional_api(void) __attribute__((weak));
extern int puts(const char*);
int obs_module_load(void) { if(optional_api) optional_api(); puts("fixture"); return example_api(); }
void obs_module_set_pointer(void *p) {}
unsigned obs_module_ver(void) { return 1; }
"#).unwrap();
    assert!(
        Command::new("cc")
            .args(["-shared", "-fPIC", "-Wl,-rpath,$ORIGIN/../lib"])
            .arg(&source)
            .arg("-L")
            .arg(dir.path())
            .arg("-lprovider")
            .arg("-o")
            .arg(&binary)
            .status()
            .unwrap()
            .success()
    );
    let archive = dir.path().join("example-test.tar.gz");
    tar_package(
        &archive,
        &[("example/bin/64bit/example.so", &fs::read(&binary).unwrap())],
    );
    let result = cli()
        .arg("inspect-elf-abi")
        .arg(&archive)
        .args(["--module", "example", "--obs-version", "32.2.0"])
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    let report: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
    assert_eq!(report["schema"], 1);
    assert_eq!(report["runtime_qualified"], false);
    assert_eq!(report["runpaths"], serde_json::json!(["$ORIGIN/../lib"]));
    assert_eq!(
        report["version_requirements"]["libprovider.so"],
        serde_json::json!(["EXAMPLE_1.10"])
    );
    let imports = report["imports"].as_array().unwrap();
    let api = imports.iter().find(|i| i["name"] == "example_api").unwrap();
    assert_eq!(api["version"], "EXAMPLE_1.10");
    assert_eq!(api["version_library"], "libprovider.so");
    assert_eq!(api["weak"], false);
    let weak = imports
        .iter()
        .find(|i| i["name"] == "optional_api")
        .unwrap();
    assert_eq!(weak["weak"], true);
    assert!(weak["version"].is_null());
    assert!(
        imports
            .iter()
            .any(|i| i["name"] == "puts" && i["version_library"] == "libc.so.6")
    );
    let old = cli()
        .arg("inspect-module")
        .arg(&archive)
        .args([
            "--module",
            "example",
            "--target",
            "linux-x86_64",
            "--obs-version",
            "32.2.0",
        ])
        .output()
        .unwrap();
    assert!(old.status.success());
    let receipt: serde_json::Value = serde_json::from_slice(&old.stdout).unwrap();
    assert_eq!(report["module"], receipt);
    let compare = |path: &Path| {
        cli()
            .arg("compare-elf-providers")
            .arg(&archive)
            .args([
                "--module",
                "example",
                "--obs-version",
                "32.2.0",
                "--provider",
            ])
            .arg(path)
            .output()
            .unwrap()
    };
    let libc = Command::new("cc")
        .arg("-print-file-name=libc.so.6")
        .output()
        .unwrap();
    let libc_path = std::path::PathBuf::from(String::from_utf8(libc.stdout).unwrap().trim());
    assert!(libc_path.is_file());
    let system = compare(&libc_path);
    assert!(system.status.success(), "{system:?}");
    let system_report: serde_json::Value = serde_json::from_slice(&system.stdout).unwrap();
    assert_eq!(
        system_report["imports"]
            .as_array()
            .unwrap()
            .iter()
            .find(|i| i["name"] == "puts")
            .unwrap()["status"],
        "versioned-match"
    );
    let result = compare(&library);
    assert!(result.status.success(), "{result:?}");
    let comparison: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
    assert_eq!(comparison["runtime_qualified"], false);
    let checks = comparison["imports"].as_array().unwrap();
    let api = checks.iter().find(|i| i["name"] == "example_api").unwrap();
    assert_eq!(api["status"], "versioned-match");
    assert_eq!(api["candidates"], serde_json::json!(["libprovider.so"]));
    assert_eq!(
        checks.iter().find(|i| i["name"] == "puts").unwrap()["status"],
        "provider-not-supplied"
    );
    assert_eq!(
        checks.iter().find(|i| i["name"] == "optional_api").unwrap()["status"],
        "unversioned-unresolved"
    );
    assert_eq!(
        comparison["providers"][0]["sha256"],
        format!("{:x}", Sha256::digest(fs::read(&library).unwrap()))
    );
    // Rebuild the same SONAME with a different symbol version.
    fs::write(&map, "EXAMPLE_1.9 { global: example_api; local: *; };").unwrap();
    assert!(
        Command::new("cc")
            .args(["-shared", "-fPIC", "-Wl,-soname,libprovider.so"])
            .arg(format!("-Wl,--version-script={}", map.display()))
            .arg(&provider)
            .arg("-o")
            .arg(&library)
            .status()
            .unwrap()
            .success()
    );
    let result = compare(&library);
    assert!(result.status.success(), "{result:?}");
    let comparison: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
    assert_eq!(
        comparison["imports"]
            .as_array()
            .unwrap()
            .iter()
            .find(|i| i["name"] == "example_api")
            .unwrap()["status"],
        "versioned-missing"
    );
    assert_eq!(
        comparison["missing_version_requirements"]["libprovider.so"],
        serde_json::json!(["EXAMPLE_1.10"])
    );
    let wrong = compare(&binary);
    assert!(!wrong.status.success());
    assert!(wrong.stdout.is_empty());
    let ceiling = |limits: &[&str]| {
        let mut command = cli();
        command.arg("check-elf-versions").arg(&archive).args([
            "--module",
            "example",
            "--obs-version",
            "32.2.0",
        ]);
        for limit in limits {
            command.args(["--max-version", limit]);
        }
        command.output().unwrap()
    };
    let good = ceiling(&["EXAMPLE=1.10", "GLIBC=999.0"]);
    assert!(good.status.success(), "{good:?}");
    let policy: serde_json::Value = serde_json::from_slice(&good.stdout).unwrap();
    assert_eq!(policy["runtime_qualified"], false);
    assert_eq!(policy["ceilings"]["EXAMPLE"], "1.10");
    assert_eq!(policy["observed_maxima"]["EXAMPLE"], "1.10");
    assert_eq!(policy["module"], receipt);
    for invalid in [
        vec!["EXAMPLE=1.9"],
        vec!["EXAMPLE=1.10", "EXAMPLE=2.0"],
        vec!["EXAMPLE=1..10"],
        vec!["NO_SUCH_FAMILY=1.0"],
        vec!["EXAMPLE=1.10.0", "GLIBC=0"],
    ] {
        let result = ceiling(&invalid);
        assert!(!result.status.success(), "{invalid:?}: {result:?}");
        assert!(result.stdout.is_empty());
    }
    let equal = ceiling(&["EXAMPLE=1.10.0"]);
    assert!(equal.status.success(), "{equal:?}");
    // Change the version-section type without removing the dynamic tag.
    // A missing parser section must not turn into an apparently unversioned ABI.
    let mut damaged = fs::read(&binary).unwrap();
    let parsed = goblin::elf::Elf::parse(&damaged).unwrap();
    let section = parsed
        .section_headers
        .iter()
        .position(|h| h.sh_type == goblin::elf::section_header::SHT_GNU_VERNEED)
        .unwrap();
    let offset =
        parsed.header.e_shoff as usize + section * usize::from(parsed.header.e_shentsize) + 4;
    drop(parsed);
    damaged[offset..offset + 4].copy_from_slice(&1u32.to_le_bytes());
    tar_package(&archive, &[("example/bin/64bit/example.so", &damaged)]);
    let incomplete = cli()
        .arg("inspect-elf-abi")
        .arg(&archive)
        .args(["--module", "example", "--obs-version", "32.2.0"])
        .output()
        .unwrap();
    assert!(!incomplete.status.success(), "{incomplete:?}");
    assert!(incomplete.stdout.is_empty());
    assert!(
        String::from_utf8_lossy(&incomplete.stderr).contains("Incomplete ELF version metadata")
    );

    // A nonnumeric requirement in a selected family is not a numeric pass.
    fs::write(&map, "EXAMPLE_PRIVATE { global: example_api; local: *; };").unwrap();
    assert!(
        Command::new("cc")
            .args(["-shared", "-fPIC", "-Wl,-soname,libprovider.so"])
            .arg(format!("-Wl,--version-script={}", map.display()))
            .arg(&provider)
            .arg("-o")
            .arg(&library)
            .status()
            .unwrap()
            .success()
    );
    assert!(
        Command::new("cc")
            .args(["-shared", "-fPIC"])
            .arg(&source)
            .arg("-L")
            .arg(dir.path())
            .arg("-lprovider")
            .arg("-o")
            .arg(&binary)
            .status()
            .unwrap()
            .success()
    );
    tar_package(
        &archive,
        &[("example/bin/64bit/example.so", &fs::read(&binary).unwrap())],
    );
    let nonnumeric = ceiling(&["EXAMPLE=999"]);
    assert!(!nonnumeric.status.success());
    assert!(nonnumeric.stdout.is_empty());
    assert!(
        String::from_utf8_lossy(&nonnumeric.stderr)
            .contains("nonnumeric requirement EXAMPLE_PRIVATE")
    );
    let bad = cli()
        .arg("inspect-elf-abi")
        .arg(&archive)
        .args(["--module", "example", "--obs-version", "33.0.1"])
        .output()
        .unwrap();
    assert!(!bad.status.success());
    assert!(bad.stdout.is_empty());
}

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
#[test]
fn pe_abi_named_and_ordinal_imports_debug_crt_policy() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    let clang = Command::new("clang").arg("--version").output();
    if !clang.is_ok_and(|r| r.status.success()) {
        eprintln!("PE cross-link fixture skipped: clang unavailable");
        return;
    }
    let sysroot = Command::new("rustc")
        .args(["--print", "sysroot"])
        .output()
        .unwrap();
    let lld = std::path::PathBuf::from(String::from_utf8(sysroot.stdout).unwrap().trim())
        .join("lib/rustlib/x86_64-unknown-linux-gnu/bin/rust-lld");
    if !lld.is_file() {
        eprintln!("PE cross-link fixture skipped: rust-lld unavailable");
        return;
    }
    fs::write(
        root.join("provider.c"),
        "int named(void){return 7;} int ordinal_only(void){return 8;}",
    )
    .unwrap();
    fs::write(
        root.join("provider.def"),
        "LIBRARY VCRUNTIME140D.dll\nEXPORTS\n named @1\n ordinal_only @7 NONAME\n",
    )
    .unwrap();
    fs::write(
        root.join("module.c"),
        r#"
__declspec(dllimport) int named(void);
__declspec(dllimport) int ordinal_only(void);
__declspec(dllexport) int obs_module_load(void) { return named()+ordinal_only(); }
__declspec(dllexport) void obs_module_set_pointer(void *p) {}
__declspec(dllexport) unsigned obs_module_ver(void) { return 1; }
"#,
    )
    .unwrap();
    for source in ["provider", "module"] {
        let result = Command::new("clang")
            .current_dir(root)
            .args([
                "--target=x86_64-pc-windows-msvc",
                "-c",
                &format!("{source}.c"),
                "-o",
                &format!("{source}.obj"),
            ])
            .output()
            .unwrap();
        assert!(result.status.success(), "{result:?}");
    }
    for args in [
        vec![
            "/dll",
            "/noentry",
            "/nodefaultlib",
            "/out:VCRUNTIME140D.dll",
            "/implib:provider.lib",
            "/def:provider.def",
            "provider.obj",
        ],
        vec![
            "/dll",
            "/noentry",
            "/nodefaultlib",
            "/out:example.dll",
            "module.obj",
            "provider.lib",
        ],
    ] {
        let result = Command::new(&lld)
            .current_dir(root)
            .args(["-flavor", "link"])
            .args(args)
            .output()
            .unwrap();
        assert!(result.status.success(), "{result:?}");
    }
    let archive = root.join("example-test.zip");
    let package = |bytes: &[u8]| {
        let mut z = zip::ZipWriter::new(fs::File::create(&archive).unwrap());
        z.start_file(
            "example/bin/64bit/example.dll",
            zip::write::SimpleFileOptions::default(),
        )
        .unwrap();
        z.write_all(bytes).unwrap();
        z.finish().unwrap();
        write_manifest(&archive);
    };
    let bytes = fs::read(root.join("example.dll")).unwrap();
    package(&bytes);
    let inspect = |deny: bool| {
        let mut cmd = cli();
        cmd.arg("inspect-pe-abi").arg(&archive).args([
            "--module",
            "example",
            "--obs-version",
            "32.2.0",
        ]);
        if deny {
            cmd.arg("--deny-debug-crt");
        }
        cmd.output().unwrap()
    };
    let result = inspect(false);
    assert!(result.status.success(), "{result:?}");
    let report: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
    assert_eq!(report["runtime_qualified"], false);
    assert_eq!(
        report["debug_crt_libraries"],
        serde_json::json!(["vcruntime140d.dll"])
    );
    assert_eq!(report["delay_imports_present"], false);
    let imports = report["imports"].as_array().unwrap();
    assert_eq!(imports.len(), 2);
    assert!(
        imports
            .iter()
            .any(|i| i["name"] == "named" && i["hint"] == 1 && i["ordinal"].is_null())
    );
    assert!(
        imports
            .iter()
            .any(|i| i["ordinal"] == 7 && i["name"].is_null() && i["hint"].is_null())
    );
    let denied = inspect(true);
    assert!(!denied.status.success());
    assert!(denied.stdout.is_empty());
    assert!(String::from_utf8_lossy(&denied.stderr).contains("vcruntime140d.dll"));
    // The declared directory size must include the terminating descriptor.
    let mut truncated = bytes.clone();
    let header = goblin::pe::PE::parse(&bytes).unwrap();
    let offset = header.header.dos_header.pe_pointer as usize + 24 + 112 + 8;
    truncated[offset + 4..offset + 8].copy_from_slice(&20u32.to_le_bytes());
    package(&truncated);
    let bad = inspect(false);
    assert!(!bad.status.success());
    assert!(bad.stdout.is_empty());
    assert!(String::from_utf8_lossy(&bad.stderr).contains("import directory"));
    // An advertised delay-load directory cannot pass a complete CRT policy.
    let mut delayed = bytes.clone();
    let header = goblin::pe::PE::parse(&bytes).unwrap();
    let opt = header.header.optional_header.unwrap();
    let offset = header.header.dos_header.pe_pointer as usize + 24 + 112 + 13 * 8;
    assert!(opt.data_directories.get_delay_import_descriptor().is_none());
    delayed[offset..offset + 4].copy_from_slice(&0x2000u32.to_le_bytes());
    delayed[offset + 4..offset + 8].copy_from_slice(&32u32.to_le_bytes());
    package(&delayed);
    let result = inspect(false);
    assert!(result.status.success(), "{result:?}");
    let report: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
    assert_eq!(report["delay_imports_present"], true);
    let denied = inspect(true);
    assert!(!denied.status.success());
    assert!(String::from_utf8_lossy(&denied.stderr).contains("delay"));
}

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
#[test]
fn macho_abi_thin_and_universal_real_cross_link() {
    let dir = tempdir().unwrap();
    let root = dir.path();
    if !Command::new("clang")
        .arg("--version")
        .output()
        .is_ok_and(|r| r.status.success())
    {
        eprintln!("Mach-O fixture skipped: clang unavailable");
        return;
    }
    let sysroot = Command::new("rustc")
        .args(["--print", "sysroot"])
        .output()
        .unwrap();
    let lld = std::path::PathBuf::from(String::from_utf8(sysroot.stdout).unwrap().trim())
        .join("lib/rustlib/x86_64-unknown-linux-gnu/bin/rust-lld");
    if !lld.is_file() {
        eprintln!("Mach-O fixture skipped: rust-lld unavailable");
        return;
    }
    fs::write(root.join("fixture.c"), "int obs_module_load(void){return 1;} void obs_module_set_pointer(void*p){} unsigned obs_module_ver(void){return 1;}").unwrap();
    let mut slices = Vec::new();
    for arch in ["arm64", "x86_64"] {
        let result = Command::new("clang")
            .current_dir(root)
            .args([
                &format!("--target={arch}-apple-macos13"),
                "-c",
                "fixture.c",
                "-o",
                "fixture.o",
            ])
            .output()
            .unwrap();
        assert!(result.status.success(), "{result:?}");
        let result = Command::new(&lld)
            .current_dir(root)
            .args([
                "-flavor",
                "darwin",
                "-arch",
                arch,
                "-bundle",
                "-platform_version",
                "macos",
                "13.0",
                "14.0",
                "-undefined",
                "dynamic_lookup",
                "-rpath",
                "@loader_path/../Frameworks",
                "-o",
                "fixture.bundle",
                "fixture.o",
            ])
            .output()
            .unwrap();
        assert!(result.status.success(), "{result:?}");
        slices.push(fs::read(root.join("fixture.bundle")).unwrap());
    }
    let archive = root.join("example-test.zip");
    let package = |bytes: &[u8]| {
        let mut z = zip::ZipWriter::new(fs::File::create(&archive).unwrap());
        z.start_file(
            "example.plugin/Contents/MacOS/example",
            zip::write::SimpleFileOptions::default(),
        )
        .unwrap();
        z.write_all(bytes).unwrap();
        z.finish().unwrap();
        write_manifest(&archive);
    };
    let inspect = |target: &str| {
        cli()
            .arg("inspect-macho-abi")
            .arg(&archive)
            .args([
                "--module",
                "example",
                "--obs-version",
                "32.2.0",
                "--target",
                target,
            ])
            .output()
            .unwrap()
    };
    package(&slices[0]);
    let result = inspect("macos-arm64");
    assert!(result.status.success(), "{result:?}");
    let report: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
    assert_eq!(report["runtime_qualified"], false);
    assert_eq!(report["universal"], false);
    assert_eq!(report["slices"][0]["minimum_os"], "13.0.0");
    assert_eq!(report["slices"][0]["sdk_version"], "14.0.0");
    assert_eq!(
        report["slices"][0]["rpaths"],
        serde_json::json!(["@loader_path/../Frameworks"])
    );
    assert!(!inspect("macos-universal").status.success());
    assert!(!inspect("macos-x86_64").status.success());
    // Construct a standard 32-bit-offset fat container of genuine linked slices.
    let mut fat = vec![0u8; 48];
    fat[..4].copy_from_slice(&0xcafebabeu32.to_be_bytes());
    fat[4..8].copy_from_slice(&2u32.to_be_bytes());
    for (i, bytes) in slices.iter().enumerate() {
        let offset = (fat.len() + 16383) & !16383;
        fat.resize(offset, 0);
        fat.extend(bytes);
        let header = 8 + i * 20;
        let cpu = u32::from_le_bytes(bytes[4..8].try_into().unwrap());
        let subtype = u32::from_le_bytes(bytes[8..12].try_into().unwrap());
        for (j, value) in [cpu, subtype, offset as u32, bytes.len() as u32, 14]
            .into_iter()
            .enumerate()
        {
            fat[header + j * 4..header + j * 4 + 4].copy_from_slice(&value.to_be_bytes());
        }
    }
    package(&fat);
    let result = inspect("macos-universal");
    assert!(result.status.success(), "{result:?}");
    let report: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
    assert_eq!(report["universal"], true);
    assert_eq!(report["slices"].as_array().unwrap().len(), 2);
    assert!(!inspect("macos-arm64").status.success());
    // Reject header/slice mismatch and overlapping slices.
    let mut wrong = fat.clone();
    wrong[12..16].copy_from_slice(&99u32.to_be_bytes());
    package(&wrong);
    assert!(!inspect("macos-universal").status.success());
    let offset = fat[16..20].to_vec();
    fat[36..40].copy_from_slice(&offset);
    package(&fat);
    assert!(!inspect("macos-universal").status.success());
}
