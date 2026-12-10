use crate::audit::{Receipt, module_bytes};
use goblin::{Object, elf, mach, pe};
use serde::Serialize;
use std::{collections::BTreeSet, error::Error, path::Path};

type Result<T> = std::result::Result<T, Box<dyn Error>>;

const REQUIRED: [&str; 3] = [
    "obs_module_load",
    "obs_module_set_pointer",
    "obs_module_ver",
];

#[derive(Serialize)]
pub struct ModuleReceipt {
    #[serde(flatten)]
    archive: Receipt,
    module_path: String,
    format: &'static str,
    architecture: &'static str,
    required_exports: Vec<&'static str>,
    linked_libraries: BTreeSet<String>,
}

fn capture_module(
    path: &Path,
    module: &str,
    target: &str,
    obs: &str,
) -> Result<(Receipt, String, Vec<u8>)> {
    capture_module_with_layout(path, module, target, obs, false)
}

fn capture_module_with_layout(
    path: &Path,
    module: &str,
    target: &str,
    obs: &str,
    flat_linux_legacy: bool,
) -> Result<(Receipt, String, Vec<u8>)> {
    if flat_linux_legacy && (target != "linux-x86_64" || obs != "32.2.0") {
        return Err("Flat layout is only valid for Linux OBS 32.2.0".into());
    }
    if !module
        .as_bytes()
        .first()
        .is_some_and(u8::is_ascii_alphanumeric)
        || !module
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_'))
    {
        return Err("Invalid module identifier".into());
    }
    let catalog = crate::catalog::load()?;
    let layout = catalog
        .versions
        .iter()
        .find(|v| v.version == obs)
        .and_then(|v| v.layout)
        .ok_or("Unsupported OBS version")?;
    let row = catalog
        .matrix
        .iter()
        .find(|r| r.target == target && r.obs == obs)
        .ok_or("Unsupported native target")?;
    let module_path = match target {
        "linux-x86_64" | "windows-x64" => {
            let ext = if target == "linux-x86_64" {
                "so"
            } else {
                "dll"
            };
            let middle = if layout == "legacy" { "bin/64bit/" } else { "" };
            if flat_linux_legacy {
                format!("{middle}{module}.{ext}")
            } else {
                format!("{module}/{middle}{module}.{ext}")
            }
        }
        "macos-arm64" | "macos-x86_64" => format!("{module}.plugin/Contents/MacOS/{module}"),
        _ => return Err("Unsupported native target".into()),
    };
    let archive_ext = format!(".{}", row.extension);
    if !path
        .file_name()
        .and_then(|s| s.to_str())
        .is_some_and(|name| name.ends_with(&archive_ext))
    {
        return Err("Archive extension does not match target".into());
    }
    let (archive, bytes) = module_bytes(path, &module_path)?;
    Ok((archive, module_path, bytes))
}

pub fn inspect_module(
    path: &Path,
    module: &str,
    target: &str,
    obs: &str,
    flat_linux_legacy: bool,
) -> Result<ModuleReceipt> {
    let (archive, module_path, bytes) =
        capture_module_with_layout(path, module, target, obs, flat_linux_legacy)?;
    inspect_bytes(archive, module_path, &bytes, target)
}

fn inspect_bytes(
    archive: Receipt,
    module_path: String,
    bytes: &[u8],
    target: &str,
) -> Result<ModuleReceipt> {
    let (format, architecture, exports, libraries): (_, _, BTreeSet<String>, BTreeSet<String>) =
        match Object::parse(bytes)? {
            Object::Elf(binary) if target == "linux-x86_64"
                && binary.is_64 && binary.little_endian
                && binary.header.e_machine == elf::header::EM_X86_64
                && binary.header.e_type == elf::header::ET_DYN
                && binary.interpreter.is_none() => {
                let exports = binary.dynsyms.iter().filter(|s| s.st_shndx != 0
                    && s.is_function() && matches!(s.st_bind(), elf::sym::STB_GLOBAL | elf::sym::STB_WEAK)
                    && matches!(s.st_visibility(), elf::sym::STV_DEFAULT | elf::sym::STV_PROTECTED))
                    .filter_map(|s| binary.dynstrtab.get_at(s.st_name)).map(str::to_owned).collect();
                ("ELF", "x86_64", exports, binary.libraries.iter().map(|s| (*s).to_owned()).collect())
            }
            Object::PE(binary) if target == "windows-x64" && binary.is_lib && binary.is_64
                && binary.header.coff_header.machine == pe::header::COFF_MACHINE_X86_64 => {
                let exports = binary.exports.iter().filter(|e| e.reexport.is_none() && e.rva != 0)
                    .filter_map(|e| e.name).map(str::to_owned).collect();
                ("PE", "x86_64", exports, binary.libraries.iter().map(|s| (*s).to_owned()).collect())
            }
            Object::Mach(mach::Mach::Binary(binary)) if target.starts_with("macos-")
                && binary.is_64 && matches!(binary.header.filetype, mach::header::MH_BUNDLE | mach::header::MH_DYLIB) => {
                let arch = match binary.header.cputype {
                    mach::constants::cputype::CPU_TYPE_ARM64 if target == "macos-arm64" => "arm64",
                    mach::constants::cputype::CPU_TYPE_X86_64 if target == "macos-x86_64" => "x86_64",
                    _ => return Err("Mach-O architecture does not match target".into()),
                };
                let exports = binary.exports()?.into_iter().filter(|e| !matches!(e.info, mach::exports::ExportInfo::Reexport { .. }))
                    .filter_map(|e| e.name.strip_prefix('_').map(str::to_owned)).collect();
                ("Mach-O", arch, exports, binary.libs.iter().filter(|s| **s != "self").map(|s| (*s).to_owned()).collect())
            }
            _ => return Err("Binary format, architecture or library type does not match target (universal Mach-O not supported)".into()),
        };
    let missing: Vec<_> = REQUIRED
        .into_iter()
        .filter(|name| !exports.contains(*name))
        .collect();
    if !missing.is_empty() {
        return Err(format!("Missing OBS entry-point exports: {missing:?}").into());
    }
    Ok(ModuleReceipt {
        archive,
        module_path,
        format,
        architecture,
        required_exports: REQUIRED.to_vec(),
        linked_libraries: libraries,
    })
}

/// Separate, opt-in static report; preserve the original module receipt.
#[derive(Serialize)]
pub struct ElfAbiReport {
    schema: u32,
    runtime_qualified: bool,
    module: ModuleReceipt,
    soname: Option<String>,
    rpaths: Vec<String>,
    runpaths: Vec<String>,
    version_requirements: std::collections::BTreeMap<String, BTreeSet<String>>,
    imports: Vec<ElfImport>,
}

#[derive(Serialize, PartialEq, Eq, PartialOrd, Ord)]
struct ElfImport {
    name: String,
    weak: bool,
    version: Option<String>,
    version_library: Option<String>,
}

pub fn inspect_elf_abi(path: &Path, module: &str, obs: &str) -> Result<ElfAbiReport> {
    use std::collections::BTreeMap;
    const MAX_SYMBOLS: usize = 250_000;
    const MAX_STRING_BYTES: usize = 32 * 1024 * 1024;
    let (archive, module_path, bytes) = capture_module(path, module, "linux-x86_64", obs)?;
    let receipt = inspect_bytes(archive, module_path, &bytes, "linux-x86_64")?;
    let binary = elf::Elf::parse(&bytes)?;
    if binary.dynsyms.len() > MAX_SYMBOLS {
        return Err("ELF dynamic symbol count limit exceeded".into());
    }
    let dynamic = binary.dynamic.as_ref().ok_or("Missing ELF dynamic table")?;
    // The parser reads GNU version sections, so do not silently claim that
    // version requirements are absent if dynamic tags advertise missing sections.
    let has_need = dynamic
        .dyns
        .iter()
        .any(|d| d.d_tag == elf::dynamic::DT_VERNEED);
    let has_versym = dynamic
        .dyns
        .iter()
        .any(|d| d.d_tag == elf::dynamic::DT_VERSYM);
    if has_need != binary.verneed.is_some()
        || has_versym != binary.versym.is_some()
        || (has_need && !has_versym)
        || (!has_need && dynamic.info.verneednum != 0)
    {
        return Err("Incomplete ELF version metadata".into());
    }
    if binary
        .versym
        .as_ref()
        .is_some_and(|versions| versions.len() != binary.dynsyms.len())
    {
        return Err("ELF symbol/version table length mismatch".into());
    }
    let remaining = std::cell::Cell::new(MAX_STRING_BYTES);
    let string = |offset| -> Result<String> {
        let value = binary
            .dynstrtab
            .get_at(offset)
            .ok_or("Invalid ELF dynamic string")?;
        if value.is_empty() {
            return Err("Empty ELF dynamic string".into());
        }
        remaining.set(
            remaining
                .get()
                .checked_sub(value.len())
                .ok_or("ELF ABI string budget exceeded")?,
        );
        Ok(value.to_owned())
    };
    let mut indices = BTreeMap::new();
    let mut requirements: BTreeMap<String, BTreeSet<String>> = BTreeMap::new();
    if let Some(needs) = &binary.verneed {
        let mut count = 0;
        for need in needs.iter() {
            count += 1;
            if count > MAX_SYMBOLS || need.vn_version != 1 || need.vn_cnt == 0 {
                return Err("Invalid ELF version requirement record".into());
            }
            let library = string(need.vn_file)?;
            if !receipt.linked_libraries.contains(&library) {
                return Err("ELF version requirement library is not DT_NEEDED".into());
            }
            let mut aux_count = 0;
            for aux in need.iter() {
                aux_count += 1;
                let index = aux.vna_other & 0x7fff;
                let version = string(aux.vna_name)?;
                remaining.set(
                    remaining
                        .get()
                        .checked_sub(library.len())
                        .ok_or("ELF ABI string budget exceeded")?,
                );
                if index <= 1
                    || indices
                        .insert(index, (library.clone(), version.clone()))
                        .is_some()
                {
                    return Err("Invalid or duplicate ELF version index".into());
                }
                requirements
                    .entry(library.clone())
                    .or_default()
                    .insert(version);
            }
            if aux_count != usize::from(need.vn_cnt) {
                return Err("Truncated ELF version auxiliary records".into());
            }
        }
        if count as u64 != dynamic.info.verneednum {
            return Err("ELF version requirement count mismatch".into());
        }
    }
    let mut imports = BTreeSet::new();
    for (index, symbol) in binary.dynsyms.iter().enumerate() {
        if symbol.st_shndx != 0
            || symbol.st_name == 0
            || !matches!(symbol.st_bind(), elf::sym::STB_GLOBAL | elf::sym::STB_WEAK)
        {
            continue;
        }
        let name = string(symbol.st_name)?;
        let version_index = binary
            .versym
            .as_ref()
            .and_then(|v| v.get_at(index))
            .map_or(1, |v| v.version());
        let (version_library, version) = if version_index > 1 {
            let (library, version) = indices
                .get(&version_index)
                .ok_or("Unresolved ELF import version index")?;
            // Include repeated per-symbol version strings in the output budget.
            remaining.set(
                remaining
                    .get()
                    .checked_sub(library.len() + version.len())
                    .ok_or("ELF ABI string budget exceeded")?,
            );
            (Some(library.clone()), Some(version.clone()))
        } else {
            (None, None)
        };
        imports.insert(ElfImport {
            name,
            weak: symbol.st_bind() == elf::sym::STB_WEAK,
            version,
            version_library,
        });
    }
    Ok(ElfAbiReport {
        schema: 1,
        runtime_qualified: false,
        module: receipt,
        soname: binary.soname.map(str::to_owned),
        rpaths: binary.rpaths.iter().map(|s| (*s).to_owned()).collect(),
        runpaths: binary.runpaths.iter().map(|s| (*s).to_owned()).collect(),
        version_requirements: requirements,
        imports: imports.into_iter().collect(),
    })
}

#[derive(Serialize)]
struct ProviderIdentity {
    soname: String,
    path: std::path::PathBuf,
    bytes: usize,
    sha256: String,
}

struct Provider {
    identity: ProviderIdentity,
    versions: BTreeSet<String>,
    // An unversioned lookup may use an unversioned or default-version export.
    defaults: BTreeSet<String>,
    exports: BTreeSet<(String, String)>,
}

fn read_provider(path: &Path) -> Result<Provider> {
    use sha2::{Digest, Sha256};
    use std::{collections::BTreeMap, fs, io::Read};
    const MAX_BYTES: u64 = 128 * 1024 * 1024;
    let path = fs::canonicalize(path)?;
    if !fs::symlink_metadata(&path)?.is_file() {
        return Err("Provider must be a regular file".into());
    }
    let file = fs::File::open(&path)?;
    let metadata = file.metadata()?;
    if !metadata.is_file() || metadata.len() > MAX_BYTES {
        return Err("Provider must be a regular ELF file of at most 128 MiB".into());
    }
    let mut bytes = Vec::new();
    file.take(MAX_BYTES + 1).read_to_end(&mut bytes)?;
    if bytes.len() as u64 != metadata.len() {
        return Err("Provider size changed during read".into());
    }
    let binary = elf::Elf::parse(&bytes)?;
    if !binary.is_64
        || !binary.little_endian
        || binary.header.e_machine != elf::header::EM_X86_64
        || binary.header.e_type != elf::header::ET_DYN
        || binary.dynsyms.len() > 250_000
    {
        return Err("Invalid x86-64 ELF provider or excessive dynamic symbols".into());
    }
    let soname = binary
        .soname
        .filter(|s| !s.is_empty())
        .ok_or("Provider requires DT_SONAME")?;
    let dynamic = binary
        .dynamic
        .as_ref()
        .ok_or("Missing provider dynamic table")?;
    let tag = |kind| {
        dynamic
            .dyns
            .iter()
            .find(|d| d.d_tag == kind)
            .map(|d| d.d_val)
    };
    let count = tag(elf::dynamic::DT_VERDEFNUM).unwrap_or(0);
    if tag(elf::dynamic::DT_VERDEF).is_some() != binary.verdef.is_some()
        || tag(elf::dynamic::DT_VERSYM).is_some() != binary.versym.is_some()
        || (binary.verdef.is_some() && (count == 0 || binary.versym.is_none()))
        || (binary.verdef.is_none() && count != 0)
        || binary
            .versym
            .as_ref()
            .is_some_and(|v| v.len() != binary.dynsyms.len())
    {
        return Err("Incomplete provider version metadata".into());
    }
    let mut budget = 32 * 1024 * 1024usize;
    let mut take_string = |s: &str| -> Result<String> {
        if s.is_empty() {
            return Err("Empty provider string".into());
        }
        budget = budget
            .checked_sub(s.len())
            .ok_or("Provider string budget exceeded")?;
        Ok(s.to_owned())
    };
    let mut indices = BTreeMap::new();
    if let Some(definitions) = &binary.verdef {
        let mut seen = 0;
        for definition in definitions.iter() {
            seen += 1;
            if seen > 32767
                || definition.vd_version != 1
                || definition.vd_cnt == 0
                || definition.vd_ndx == 0
            {
                return Err("Invalid provider version definition".into());
            }
            let mut names = definition.iter();
            let first = names.next().ok_or("Missing provider version name")?;
            if names.count() + 1 != usize::from(definition.vd_cnt) {
                return Err("Truncated provider version definitions".into());
            }
            let name = take_string(
                binary
                    .dynstrtab
                    .get_at(first.vda_name)
                    .ok_or("Invalid provider version name")?,
            )?;
            if indices.insert(definition.vd_ndx, name).is_some() {
                return Err("Duplicate provider version definition".into());
            }
        }
        if seen != count {
            return Err("Provider version definition count mismatch".into());
        }
    }
    let mut exports = BTreeSet::new();
    let mut defaults = BTreeSet::new();
    for (i, symbol) in binary.dynsyms.iter().enumerate() {
        if symbol.st_shndx == 0
            || symbol.st_name == 0
            || !matches!(
                symbol.st_bind(),
                elf::sym::STB_GLOBAL | elf::sym::STB_WEAK | 10
            )
            || !matches!(
                symbol.st_visibility(),
                elf::sym::STV_DEFAULT | elf::sym::STV_PROTECTED
            )
        {
            continue;
        }
        let name = binary
            .dynstrtab
            .get_at(symbol.st_name)
            .ok_or("Invalid provider symbol name")?;
        let version = binary.versym.as_ref().and_then(|v| v.get_at(i));
        let index = version.as_ref().map_or(1, |v| v.version());
        if index == 0 {
            continue;
        }
        if index > 1 {
            let defined = indices
                .get(&index)
                .ok_or("Unknown provider export version index")?;
            exports.insert((take_string(name)?, take_string(defined)?));
        }
        if !version.is_some_and(|v| v.is_hidden()) {
            defaults.insert(take_string(name)?);
        }
    }
    Ok(Provider {
        identity: ProviderIdentity {
            soname: soname.to_owned(),
            path,
            bytes: bytes.len(),
            sha256: format!("{:x}", Sha256::digest(&bytes)),
        },
        versions: indices
            .into_iter()
            .filter_map(|(i, name)| (i > 1).then_some(name))
            .collect(),
        defaults,
        exports,
    })
}

#[derive(Serialize)]
struct ProviderCheck {
    #[serde(flatten)]
    import: ElfImport,
    status: &'static str,
    candidates: Vec<String>,
}

#[derive(Serialize)]
pub struct ProviderReport {
    schema: u32,
    runtime_qualified: bool,
    module: ModuleReceipt,
    providers: Vec<ProviderIdentity>,
    missing_version_requirements: std::collections::BTreeMap<String, BTreeSet<String>>,
    imports: Vec<ProviderCheck>,
}

pub fn compare_elf_providers(
    path: &Path,
    module: &str,
    obs: &str,
    paths: &[std::path::PathBuf],
) -> Result<ProviderReport> {
    use std::collections::BTreeMap;
    if paths.is_empty() || paths.len() > 16 {
        return Err("Supply between 1 and 16 explicit ELF providers".into());
    }
    let abi = inspect_elf_abi(path, module, obs)?;
    let mut providers = BTreeMap::new();
    for path in paths {
        let p = read_provider(path)?;
        let soname = p.identity.soname.clone();
        if !abi.module.linked_libraries.contains(&soname) {
            return Err(format!("Provider {soname} is not a direct DT_NEEDED library").into());
        }
        if providers.insert(soname, p).is_some() {
            return Err("Duplicate provider SONAME".into());
        }
    }
    let missing_version_requirements = abi
        .version_requirements
        .iter()
        .filter_map(|(name, required)| {
            let provider = providers.get(name)?;
            let missing: BTreeSet<_> = required.difference(&provider.versions).cloned().collect();
            (!missing.is_empty()).then(|| (name.clone(), missing))
        })
        .collect();
    let imports = abi
        .imports
        .into_iter()
        .map(|import| {
            let (status, candidates) =
                if let (Some(name), Some(version)) = (&import.version_library, &import.version) {
                    match providers.get(name) {
                        None => ("provider-not-supplied", vec![]),
                        Some(provider)
                            if provider
                                .exports
                                .contains(&(import.name.clone(), version.clone())) =>
                        {
                            ("versioned-match", vec![name.clone()])
                        }
                        Some(_) => ("versioned-missing", vec![]),
                    }
                } else {
                    let candidates: Vec<_> = providers
                        .iter()
                        .filter(|(_, p)| p.defaults.contains(&import.name))
                        .map(|(name, _)| name.clone())
                        .collect();
                    (
                        if candidates.is_empty() {
                            "unversioned-unresolved"
                        } else {
                            "unversioned-candidate"
                        },
                        candidates,
                    )
                };
            ProviderCheck {
                import,
                status,
                candidates,
            }
        })
        .collect();
    Ok(ProviderReport {
        schema: 1,
        runtime_qualified: false,
        module: abi.module,
        providers: providers.into_values().map(|p| p.identity).collect(),
        missing_version_requirements,
        imports,
    })
}

// Version components are compared numerically, with insignificant trailing
// zeroes removed. Never order version names lexicographically.
fn numeric_version(value: &str) -> Result<Vec<u32>> {
    if value.len() > 128 {
        return Err("Excessive numeric version length".into());
    }
    let mut parts = Vec::new();
    for part in value.split('.') {
        if parts.len() == 16 || part.is_empty() || !part.bytes().all(|b| b.is_ascii_digit()) {
            return Err(format!("Invalid numeric version: {value}").into());
        }
        parts.push(part.parse::<u32>()?);
    }
    while parts.len() > 1 && parts.last() == Some(&0) {
        parts.pop();
    }
    Ok(parts)
}

#[derive(Serialize)]
pub struct ElfVersionPolicyReport {
    schema: u32,
    runtime_qualified: bool,
    module: ModuleReceipt,
    ceilings: std::collections::BTreeMap<String, String>,
    observed_maxima: std::collections::BTreeMap<String, String>,
}

pub fn check_elf_versions(
    path: &Path,
    module: &str,
    obs: &str,
    limits: &[String],
) -> Result<ElfVersionPolicyReport> {
    use std::collections::BTreeMap;
    if limits.is_empty() || limits.len() > 32 {
        return Err("Supply 1 to 32 explicit version ceilings".into());
    }
    let mut ceilings = BTreeMap::new();
    for limit in limits {
        let (family, version) = limit.split_once('=').ok_or("Expected FAMILY=VERSION")?;
        if family.len() > 64
            || !family
                .as_bytes()
                .first()
                .is_some_and(u8::is_ascii_alphabetic)
            || !family.bytes().all(|b| b.is_ascii_alphanumeric())
        {
            return Err(format!("Invalid version family: {family}").into());
        }
        if ceilings
            .insert(
                family.to_owned(),
                (version.to_owned(), numeric_version(version)?),
            )
            .is_some()
        {
            return Err(format!("Duplicate version ceiling: {family}").into());
        }
    }
    let abi = inspect_elf_abi(path, module, obs)?;
    let mut maxima = BTreeMap::new();
    let mut failures = BTreeSet::new();
    for (family, (limit, maximum)) in &ceilings {
        let prefix = format!("{family}_");
        let mut observed: Option<(Vec<u32>, String)> = None;
        for (library, versions) in &abi.version_requirements {
            for version in versions {
                let Some(suffix) = version.strip_prefix(&prefix) else {
                    continue;
                };
                let numeric = match numeric_version(suffix) {
                    Ok(numeric) => numeric,
                    Err(_) => {
                        failures.insert(format!("{library}: nonnumeric requirement {version} cannot be checked against {family}={limit}"));
                        continue;
                    }
                };
                if &numeric > maximum {
                    failures.insert(format!("{library}: {version} exceeds {family}={limit}"));
                }
                if observed.as_ref().is_none_or(|(n, _)| &numeric > n) {
                    observed = Some((numeric, suffix.to_owned()));
                }
            }
        }
        if let Some((_, value)) = observed {
            maxima.insert(family.clone(), value);
        } else {
            failures.insert(format!(
                "No numeric requirements observed for {family}; cannot verify requested ceiling"
            ));
        }
    }
    if !failures.is_empty() {
        return Err(format!(
            "ELF version policy failed: {}",
            failures.into_iter().collect::<Vec<_>>().join("; ")
        )
        .into());
    }
    Ok(ElfVersionPolicyReport {
        schema: 1,
        runtime_qualified: false,
        module: abi.module,
        ceilings: ceilings
            .into_iter()
            .map(|(name, (limit, _))| (name, limit))
            .collect(),
        observed_maxima: maxima,
    })
}

#[derive(Serialize, PartialEq, Eq, PartialOrd, Ord)]
struct PeImport {
    dll: String,
    name: Option<String>,
    hint: Option<u16>,
    ordinal: Option<u16>,
}

#[derive(Serialize)]
pub struct PeAbiReport {
    schema: u32,
    runtime_qualified: bool,
    module: ModuleReceipt,
    imports: Vec<PeImport>,
    debug_crt_libraries: BTreeSet<String>,
    runtime_libraries: BTreeSet<String>,
    delay_imports_present: bool,
    debug_crt_policy_enforced: bool,
    subsystem_version: [u16; 2],
}

fn crt_library(name: &str) -> (bool, bool) {
    let Some(stem) = name.strip_suffix(".dll") else {
        return (false, false);
    };
    if stem == "ucrtbased" {
        return (true, true);
    }
    if matches!(stem, "ucrtbase" | "msvcrt") || stem.starts_with("api-ms-win-crt-") {
        return (true, false);
    }
    for prefix in ["msvcr", "msvcp", "vcruntime", "concrt", "vcomp"] {
        if let Some(suffix) = stem
            .strip_prefix(prefix)
            .filter(|suffix| suffix.as_bytes().first().is_some_and(u8::is_ascii_digit))
        {
            let numeric = suffix.trim_start_matches(|c: char| c.is_ascii_digit() || c == '_');
            return (true, numeric == "d" || numeric.starts_with("d_"));
        }
    }
    (false, false)
}

// Return only file-backed section bytes, refusing overlapping RVA mappings.
fn pe_rva<'a>(bytes: &'a [u8], binary: &pe::PE<'_>, rva: u32) -> Result<&'a [u8]> {
    let mut result = None;
    for section in &binary.sections {
        let Some(delta) = rva.checked_sub(section.virtual_address) else {
            continue;
        };
        if delta >= section.size_of_raw_data {
            continue;
        }
        let start = u64::from(section.pointer_to_raw_data) + u64::from(delta);
        let end = u64::from(section.pointer_to_raw_data) + u64::from(section.size_of_raw_data);
        let data = bytes
            .get(usize::try_from(start)?..usize::try_from(end)?)
            .ok_or("PE RVA outside file")?;
        if result.replace(data).is_some() {
            return Err("Ambiguous PE RVA mapping".into());
        }
    }
    result.ok_or_else(|| "PE RVA is not file-backed".into())
}

fn pe_string(bytes: &[u8]) -> Result<&str> {
    let end = bytes
        .iter()
        .take(4097)
        .position(|b| *b == 0)
        .ok_or("Unterminated or excessive PE import string")?;
    let text = std::str::from_utf8(&bytes[..end])?;
    if text.is_empty() || !text.bytes().all(|b| b.is_ascii_graphic()) {
        return Err("Invalid PE import string".into());
    }
    Ok(text)
}

pub fn inspect_pe_abi(
    path: &Path,
    module: &str,
    obs: &str,
    deny_debug_crt: bool,
) -> Result<PeAbiReport> {
    let (archive, module_path, bytes) = capture_module(path, module, "windows-x64", obs)?;
    let receipt = inspect_bytes(archive, module_path, &bytes, "windows-x64")?;
    let binary = pe::PE::parse(&bytes)?;
    let optional = binary
        .header
        .optional_header
        .as_ref()
        .ok_or("Missing PE optional header")?;
    let directories = &optional.data_directories;
    let delay_imports_present = directories.get_delay_import_descriptor().is_some();
    if deny_debug_crt && delay_imports_present {
        return Err("Cannot enforce debug CRT policy: delay imports are not inspected".into());
    }
    let mut imports = BTreeSet::new();
    let mut libraries = BTreeSet::new();
    let mut string_budget = 32 * 1024 * 1024usize;
    let mut count = 0usize;
    if let Some(directory) = directories.get_import_table() {
        let table = pe_rva(&bytes, &binary, directory.virtual_address)?;
        let table = table
            .get(..directory.size as usize)
            .ok_or("Truncated PE import directory")?;
        let mut terminated = false;
        for descriptor in table.chunks_exact(20).take(4097) {
            if descriptor.iter().all(|b| *b == 0) {
                terminated = true;
                break;
            }
            let word = |i: usize| u32::from_le_bytes(descriptor[i..i + 4].try_into().unwrap());
            let lookup = word(0);
            let name = word(12);
            let iat = word(16);
            if name == 0 || iat == 0 {
                return Err("Invalid PE import descriptor".into());
            }
            let dll = pe_string(pe_rva(&bytes, &binary, name)?)?.to_ascii_lowercase();
            if dll.contains(['/', '\\', ':']) {
                return Err("Invalid PE import DLL name".into());
            }
            libraries.insert(dll.clone());
            let thunks = pe_rva(&bytes, &binary, if lookup == 0 { iat } else { lookup })?;
            let mut end = false;
            for thunk in thunks.chunks_exact(8) {
                let value = u64::from_le_bytes(thunk.try_into().unwrap());
                if value == 0 {
                    end = true;
                    break;
                }
                count += 1;
                if count > 250_000 {
                    return Err("PE import count limit exceeded".into());
                }
                let (name, hint, ordinal) = if value & (1 << 63) != 0 {
                    if value & !(1u64 << 63 | 0xffff) != 0 {
                        return Err("Invalid PE ordinal thunk".into());
                    }
                    (None, None, Some(value as u16))
                } else {
                    let entry = pe_rva(&bytes, &binary, u32::try_from(value)?)?;
                    let hint = u16::from_le_bytes(
                        entry
                            .get(..2)
                            .ok_or("Truncated PE import hint")?
                            .try_into()
                            .unwrap(),
                    );
                    let name = pe_string(&entry[2..])?;
                    (Some(name.to_owned()), Some(hint), None)
                };
                string_budget = string_budget
                    .checked_sub(dll.len() + name.as_ref().map_or(0, String::len))
                    .ok_or("PE import string budget exceeded")?;
                imports.insert(PeImport {
                    dll: dll.clone(),
                    name,
                    hint,
                    ordinal,
                });
            }
            if !end {
                return Err("Unterminated PE import lookup table".into());
            }
        }
        if !terminated {
            return Err("Unterminated or excessive PE import directory".into());
        }
    }
    let parsed_libraries: BTreeSet<_> = receipt
        .linked_libraries
        .iter()
        .map(|s| s.to_ascii_lowercase())
        .collect();
    if libraries != parsed_libraries || count != binary.imports.len() {
        return Err("PE import table disagrees with module inspection".into());
    }
    let runtime_libraries = libraries
        .iter()
        .filter(|n| crt_library(n).0)
        .cloned()
        .collect();
    let debug_crt_libraries: BTreeSet<_> = libraries
        .iter()
        .filter(|n| crt_library(n).1)
        .cloned()
        .collect();
    if deny_debug_crt && !debug_crt_libraries.is_empty() {
        return Err(format!("PE debug CRT policy failed: {:?}", debug_crt_libraries).into());
    }
    Ok(PeAbiReport {
        schema: 1,
        runtime_qualified: false,
        module: receipt,
        imports: imports.into_iter().collect(),
        debug_crt_libraries,
        runtime_libraries,
        delay_imports_present,
        debug_crt_policy_enforced: deny_debug_crt,
        subsystem_version: [
            optional.windows_fields.major_subsystem_version,
            optional.windows_fields.minor_subsystem_version,
        ],
    })
}

#[cfg(test)]
mod pe_runtime_tests {
    use super::crt_library;
    #[test]
    fn recognized_crt_names() {
        for name in [
            "ucrtbased.dll",
            "msvcr120d.dll",
            "msvcp140d.dll",
            "vcruntime140_1d.dll",
            "msvcp140d_atomic_wait.dll",
            "concrt140d.dll",
            "vcomp140d.dll",
        ] {
            assert_eq!(crt_library(name), (true, true), "{name}");
        }
        for name in [
            "ucrtbase.dll",
            "msvcrt.dll",
            "msvcp140.dll",
            "vcruntime140_1.dll",
            "api-ms-win-crt-runtime-l1-1-0.dll",
        ] {
            assert_eq!(crt_library(name), (true, false), "{name}");
        }
        assert_eq!(crt_library("kernel32.dll"), (false, false));
    }
}

#[derive(Serialize)]
struct MachDylib {
    path: String,
    kind: &'static str,
    current_version: String,
    compatibility_version: String,
}

#[derive(Serialize)]
struct MachSlice {
    architecture: &'static str,
    sha256: String,
    bytes: usize,
    minimum_os: Option<String>,
    sdk_version: Option<String>,
    rpaths: Vec<String>,
    dependencies: Vec<MachDylib>,
    install_name: Option<String>,
    code_signature_present: bool,
    chained_fixups_present: bool,
    classic_bind_info_present: bool,
    required_exports: Vec<&'static str>,
}

#[derive(Serialize)]
pub struct MachAbiReport {
    schema: u32,
    runtime_qualified: bool,
    archive: Receipt,
    module_path: String,
    universal: bool,
    slices: Vec<MachSlice>,
}

fn mach_version(value: u32) -> String {
    format!("{}.{}.{}", value >> 16, (value >> 8) & 255, value & 255)
}

fn mach_word(bytes: &[u8], offset: usize, big: bool) -> Result<u32> {
    let word: [u8; 4] = bytes
        .get(offset..offset.checked_add(4).ok_or("Mach-O offset overflow")?)
        .ok_or("Truncated Mach-O word")?
        .try_into()?;
    Ok(if big {
        u32::from_be_bytes(word)
    } else {
        u32::from_le_bytes(word)
    })
}

fn mach_slice(bytes: &[u8]) -> Result<MachSlice> {
    use mach::load_command::CommandVariant as C;
    use sha2::{Digest, Sha256};
    if mach_word(bytes, 0, false)? != 0xfeedfacf || bytes.len() < 32 {
        return Err("Expected little-endian 64-bit Mach-O slice".into());
    }
    let ncmds = mach_word(bytes, 16, false)? as usize;
    let end = 32usize
        .checked_add(mach_word(bytes, 20, false)? as usize)
        .ok_or("Mach-O command overflow")?;
    if ncmds > 4096 || end > bytes.len() {
        return Err("Invalid Mach-O command bounds".into());
    }
    let mut offset = 32;
    for _ in 0..ncmds {
        if offset + 8 > end {
            return Err("Truncated Mach-O load command".into());
        }
        let size = mach_word(bytes, offset + 4, false)? as usize;
        if size < 8 || !size.is_multiple_of(8) {
            return Err("Invalid Mach-O command size".into());
        }
        offset = offset.checked_add(size).ok_or("Mach-O command overflow")?;
        if offset > end {
            return Err("Mach-O load command exceeds declared region".into());
        }
    }
    if offset != end {
        return Err("Mach-O command region length mismatch".into());
    }
    let binary = mach::MachO::parse(bytes, 0)?;
    if !matches!(
        binary.header.filetype,
        mach::header::MH_BUNDLE | mach::header::MH_DYLIB
    ) {
        return Err("Expected Mach-O bundle or dylib".into());
    }
    let architecture = match binary.header.cputype {
        mach::constants::cputype::CPU_TYPE_ARM64 => "arm64",
        mach::constants::cputype::CPU_TYPE_X86_64 => "x86_64",
        _ => return Err("Unsupported Mach-O CPU".into()),
    };
    let exports: BTreeSet<_> = binary
        .exports()?
        .into_iter()
        .filter(|e| !matches!(e.info, mach::exports::ExportInfo::Reexport { .. }))
        .filter_map(|e| e.name.strip_prefix('_').map(str::to_owned))
        .collect();
    if REQUIRED.iter().any(|e| !exports.contains(*e)) {
        return Err(format!("Missing OBS entry-point exports in {architecture} slice").into());
    }
    let mut minimum = None;
    let mut sdk = None;
    let mut rpaths = Vec::new();
    let mut dependencies = Vec::new();
    let mut install_name = None;
    let mut code_signature = false;
    let mut chained = false;
    let mut classic = false;
    for lc in &binary.load_commands {
        let command = &lc.command;
        let raw = bytes
            .get(
                lc.offset
                    ..lc.offset
                        .checked_add(command.cmdsize())
                        .ok_or("Mach-O command overflow")?,
            )
            .ok_or("Truncated Mach-O command")?;
        let string = |offset: u32, minimum: usize| -> Result<String> {
            let offset = offset as usize;
            if offset < minimum {
                return Err("Invalid Mach-O command string offset".into());
            }
            let value = raw
                .get(offset..)
                .ok_or("Invalid Mach-O command string offset")?;
            let end = value
                .iter()
                .take(4097)
                .position(|b| *b == 0)
                .ok_or("Unterminated or excessive Mach-O command string")?;
            if end == 0 {
                return Err("Empty Mach-O command string".into());
            }
            Ok(std::str::from_utf8(&value[..end])?.to_owned())
        };
        let version = match command {
            C::BuildVersion(c) => {
                if c.platform != 1 || 24u64 + u64::from(c.ntools) * 8 > raw.len() as u64 {
                    return Err("Invalid or non-macOS build version".into());
                }
                Some((c.minos, c.sdk))
            }
            C::VersionMinMacosx(c) => Some((c.version, c.sdk)),
            C::VersionMinIphoneos(_) | C::VersionMinTvos(_) | C::VersionMinWatchos(_) => {
                return Err("Non-macOS deployment target".into());
            }
            _ => None,
        };
        if let Some((min, build)) = version {
            if minimum.is_some() {
                return Err("Duplicate Mach-O deployment commands".into());
            }
            minimum = Some(mach_version(min));
            sdk = Some(mach_version(build));
        }
        let dependency = match command {
            C::LoadDylib(c) => Some((c, "load")),
            C::LoadWeakDylib(c) => Some((c, "weak")),
            C::ReexportDylib(c) => Some((c, "reexport")),
            C::LoadUpwardDylib(c) => Some((c, "upward")),
            C::LazyLoadDylib(c) => Some((c, "lazy")),
            _ => None,
        };
        if let Some((c, kind)) = dependency {
            dependencies.push(MachDylib {
                path: string(c.dylib.name, 24)?,
                kind,
                current_version: mach_version(c.dylib.current_version),
                compatibility_version: mach_version(c.dylib.compatibility_version),
            });
        }
        match command {
            C::Rpath(c) => rpaths.push(string(c.path, 12)?),
            C::IdDylib(c) => {
                if install_name.replace(string(c.dylib.name, 24)?).is_some() {
                    return Err("Duplicate Mach-O install name".into());
                }
            }
            C::CodeSignature(c) | C::DyldChainedFixups(c) => {
                if c.datasize == 0
                    || u64::from(c.dataoff) + u64::from(c.datasize) > bytes.len() as u64
                {
                    return Err("Invalid Mach-O linkedit data bounds".into());
                }
                let flag = if matches!(command, C::CodeSignature(_)) {
                    &mut code_signature
                } else {
                    &mut chained
                };
                if *flag {
                    return Err("Duplicate Mach-O linkedit command".into());
                }
                *flag = true;
            }
            C::DyldInfo(c) | C::DyldInfoOnly(c) => {
                classic |= c.bind_size != 0 || c.weak_bind_size != 0 || c.lazy_bind_size != 0;
            }
            _ => {}
        }
    }
    Ok(MachSlice {
        architecture,
        sha256: format!("{:x}", Sha256::digest(bytes)),
        bytes: bytes.len(),
        minimum_os: minimum,
        sdk_version: sdk,
        rpaths,
        dependencies,
        install_name,
        code_signature_present: code_signature,
        chained_fixups_present: chained,
        classic_bind_info_present: classic,
        required_exports: REQUIRED.to_vec(),
    })
}

pub fn inspect_macho_abi(
    path: &Path,
    module: &str,
    obs: &str,
    target: &str,
) -> Result<MachAbiReport> {
    let capture_target = match target {
        "macos-arm64" | "macos-x86_64" => target,
        "macos-universal" => "macos-arm64",
        _ => return Err("Expected macos-arm64, macos-x86_64 or macos-universal".into()),
    };
    let (archive, module_path, bytes) = capture_module(path, module, capture_target, obs)?;
    let universal = mach_word(&bytes, 0, true)? == 0xcafebabe;
    if universal != (target == "macos-universal") {
        return Err("Mach-O container does not match requested thin/universal target".into());
    }
    let mut slices = Vec::new();
    if universal {
        let count = mach_word(&bytes, 4, true)? as usize;
        if count != 2 || bytes.len() < 48 {
            return Err("Expected exactly two universal slices".into());
        }
        let mut ranges = Vec::new();
        for i in 0..count {
            let header = 8 + i * 20;
            let cpu = mach_word(&bytes, header, true)?;
            let subtype = mach_word(&bytes, header + 4, true)?;
            let offset = mach_word(&bytes, header + 8, true)? as usize;
            let size = mach_word(&bytes, header + 12, true)? as usize;
            let align = mach_word(&bytes, header + 16, true)?;
            let end = offset.checked_add(size).ok_or("Mach-O slice overflow")?;
            if offset < 48
                || size < 32
                || align > 30
                || !offset.is_multiple_of(1usize << align)
                || end > bytes.len()
                || ranges.iter().any(|&(a, b)| offset < b && a < end)
            {
                return Err("Invalid or overlapping Mach-O slice bounds".into());
            }
            ranges.push((offset, end));
            let data = &bytes[offset..end];
            if mach_word(data, 4, false)? != cpu || mach_word(data, 8, false)? != subtype {
                return Err("Mach-O fat header/slice CPU mismatch".into());
            }
            slices.push(mach_slice(data)?);
        }
        slices.sort_by_key(|s| s.architecture);
        if slices[0].architecture != "arm64" || slices[1].architecture != "x86_64" {
            return Err("Universal Mach-O requires arm64 and x86_64 slices".into());
        }
    } else {
        let slice = mach_slice(&bytes)?;
        if capture_target.strip_prefix("macos-") != Some(slice.architecture) {
            return Err("Mach-O architecture does not match target".into());
        }
        slices.push(slice);
    }
    Ok(MachAbiReport {
        schema: 1,
        runtime_qualified: false,
        archive,
        module_path,
        universal,
        slices,
    })
}
