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
            format!("{module}/{middle}{module}.{ext}")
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

pub fn inspect_module(path: &Path, module: &str, target: &str, obs: &str) -> Result<ModuleReceipt> {
    let (archive, module_path, bytes) = capture_module(path, module, target, obs)?;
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
