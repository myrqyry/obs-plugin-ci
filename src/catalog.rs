//! Versioned build contract inventory, not a hosted qualification claim.
use serde::{Deserialize, Serialize};

const CATALOG: &str = include_str!("../scripts/obs-catalog.json");

#[derive(Deserialize, Serialize)]
pub struct Catalog<'a> {
    pub schema: u32,
    #[serde(borrow)]
    pub versions: Vec<Version<'a>>,
    #[serde(borrow)]
    pub matrix: Vec<Row<'a>>,
}

#[derive(Deserialize, Serialize)]
pub struct Version<'a> {
    pub version: &'a str,
    pub source_sha256: &'a str,
    pub dependencies: Option<&'a str>,
    pub layout: Option<&'a str>,
    pub linux_recipes: Vec<&'a str>,
    pub caller_recipe: Option<&'a str>,
}

#[derive(Deserialize, Serialize)]
pub struct Row<'a> {
    pub target: &'a str,
    pub label: &'a str,
    pub runner: &'a str,
    pub obs: &'a str,
    pub extension: &'a str,
}

pub fn load() -> Result<Catalog<'static>, serde_json::Error> {
    serde_json::from_str(CATALOG)
}

const CAPABILITIES: &[&str] = &[
    "archive-audit-v1",
    "catalog-v1",
    "check-elf-versions-v1",
    "compare-elf-providers-v1",
    "inspect-elf-abi-v1",
    "inspect-macho-abi-v1",
    "inspect-module-v1",
    "inspect-pe-abi-v1",
    "matrix-plan-v1",
    "sdk-fingerprint-diff-v1",
    "sdk-fingerprint-v1",
    "sdk-plan-v1",
    "sdk-verify-installed-v1",
    "source-payload-audit-v1",
];

#[derive(Serialize)]
pub struct Capabilities {
    schema: u32,
    engine_version: &'static str,
    capabilities: &'static [&'static str],
}

pub fn capabilities(required: &[String]) -> Result<Capabilities, String> {
    let mut seen = std::collections::BTreeSet::new();
    for name in required {
        if !seen.insert(name) {
            return Err(format!("Duplicate required engine capability: {name}"));
        }
        if !CAPABILITIES.contains(&name.as_str()) {
            return Err(format!("Unsupported required engine capability: {name}"));
        }
    }
    Ok(Capabilities {
        schema: 1,
        engine_version: env!("CARGO_PKG_VERSION"),
        capabilities: CAPABILITIES,
    })
}
