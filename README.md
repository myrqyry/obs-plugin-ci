# Shared OBS plugin CI

A reusable native build matrix and verified test-artifact contract. Derived
from Streaming Media's successful OBS 32.2.0/33.0.3 matrix, including
Linux x86_64, Windows x64, macOS Intel and Apple Silicon.

**Current status (December 4, 2026):** the isolated native and pinned
shared-engine Streaming Media Source Linux OBS 32.2.0 hosted pilots passed,
including independent downloaded-package verification and narrow local
runtime probes. Other platform/version combinations and newer opt-in
cache paths must be qualified separately.

- [Qualification status and evidence](docs/QUALIFICATION.md)
- [Changelog](CHANGELOG.md)
- [Development history](ACTIVE_WORK.md)

The remainder of this README is the implementation and reproduction
reference, not a blanket certification. Existing callers should retain
their verified immutable pins until their own migration is qualified.

## Shared source formatting

For callers using the OBS template's root `.clang-format` and
`.gersemirc`, opt into the reusable `format.yml` workflow at a
qualified immutable shared-CI commit. For example, in a calling job:

```yaml
  formatting:
    uses: myrqyry/obs-plugin-ci/.github/workflows/format.yml@<qualified-commit-sha>
    with:
      check-cuda: false
```

Replace the placeholder with the exact 40-character commit SHA; do
not pin to a moving branch. The workflow provisions clang-format
19.1.1 and gersemi 0.21.0 from PyPI on Ubuntu, checks every tracked
C/C++/Objective-C and CMake file against caller configuration, and
fails on formatter errors or mismatches. CUDA .cu/.cuh coverage is
explicitly opt-in. This uses NUL-delimited Git file names, including
names with spaces, rather than an event-dependent changed-file list.
Untracked build products are ignored; source symlinks and missing
root format configuration are rejected. The workflow does not edit
or commit caller source, build the plugin, or require Rust/CUDA.
It pins formatter versions and reviewed transitive wheel hashes;
see the dependency-lock contract below. Existing caller formatting workflows are not automatically
replaced. Full-tree checks may reveal formatting debt outside a PR;
qualify the caller before replacing a narrower changed-file gate.

## Build contract

The calling repository owns its source-specific verification drivers.
This first extraction standardizes runner selection, SDK versions,
read-only permissions, tests before upload, archive naming, integrity,
artifact retention and the absence of automatic releases. The default native driver preserves caller-owned SDK provisioning;
opt-in shared SDK preparation and caller adapters are described below.

Default native driver caller files:

- `.github/scripts/prepare-obs32-sdk.sh SDK_WORK OBS_VERSION`
- `.github/scripts/verify-linux.sh SDK WORK MODULE MINIMUM_TESTS`
- `.github/scripts/verify-native.py WORK --obs-version OBS_VERSION`
- Existing native-verifier and README-link tests/checker.

Each verifier must build a release-mode configuration, execute its required native regression
suite, enforce a module-specific payload allowlist, validate installation
layout and archive integrity, and produce precisely:

    WORK/MODULE-TARGET-obsVERSION-test.tar.gz  (Linux)
    WORK/MODULE-TARGET-obsVERSION-test.zip     (Windows/macOS)
    WORK/SHA256SUMS

Targets: linux-x86_64, windows-x64, macos-arm64, macos-x86_64.
The SHA-256 file contains exactly one digest plus the archive filename.
The optional `package-name` input controls public archive and artifact names
independently of the installed module identity. The verified archive is renamed
without changing its bytes, and the checksum manifest is updated to match.
Omitting the input preserves the module-based name. Case-only public renames
use a temporary intermediate path to preserve exact spelling on
case-insensitive filesystems; distinct destination entries are rejected.

The shared binary handoff independently validates ZIP member CRCs or
tar/gzip readability and gzip checksums without extracting anything.
It rejects empty payloads, unsafe paths, links, special members,
duplicate or case-colliding paths, file/directory conflicts, and .git,
.env and .pdb payloads. Exact OBS layout, module/resource allowlists and
license requirements remain caller-owned.
No logs, credentials, scenes, SDKs, bundled runtime executables or raw
build directories are uploaded. Artifact retention is 14 days, and
artifacts are explicitly test packages, not release binaries. On a public
caller repository, assume artifacts are externally downloadable.

### Optional CI hardening

These additions are opt-in; the default matrix, driver, archive bytes,
artifact names and upload contract stay unchanged:

- `retry-safe-artifacts: true`: the first attempt uses the existing names;
  rerun package/source artifact names get `-attempt-N` while archive filenames
  and SHA256SUMS remain unchanged. Existing artifacts are never overwritten.
  Consumers must explicitly select one artifact per leg; do not mix duplicates.
- `retry-safe-engine-artifacts: true` with an updated `engine-revision`:
  engine producers also use attempt-specific artifact names on reruns.
  Consumers select the newest available same-run bundle for their exact
  module/public-name/revision/target identity, including an earlier successful
  producer on partial reruns. The pinned download action flattens a singleton;
  its artifact name is unavailable locally, but its full engine receipt must
  still match. Multiple candidates are selected by numeric attempt, not
  lexicographic order; an invalid newest candidate fails without falling back.
  No artifact overwrite or additional token permission. Retry-safe engine
  bundles are retained for 14 days (subject to repository limits); use a new
  dispatch if the required bundles have expired.
- `linux-sdk-cache-recovery: true` with `linux-sdk-cache: true` and an updated
  engine pin: prefer the separately keyed repaired SDK slot. If no repair
  candidate is restored, try the primary slot. Never overlay two restores.
  If an immutable primary hit is rejected, quarantine its local bytes,
  rebuild and verify the SDK, and save to the separate repair slot.
  Both slots retain the full engine/environment/recipe/workspace identity.
- `linux-sdk-cache-generation: repair-2` (optional): choose a fresh primary
  and repair namespace without deleting either previous slot, useful if an
  immutable repair entry is also rejected. Names are 1–32 ASCII alphanumeric,
  hyphen or underscore characters, starting with an alphanumeric character.
  The default empty namespace preserves the existing primary key.
- `runtime-pins-required: true`: require the starter runtime source manifest
  at `src/runtime/origin.json` during planning. Any present manifest is checked
  even without this option. The gate validates the schema and exact local
  header SHA-256 values offline; it does not fetch or authenticate the
  canonical source commit or prove completeness of the selected inventory.
  For source-commit provenance use the starter's maintainer pinning tool.
  Existing callers without a manifest need not opt in.
- `workflow-audit: true` with a full `engine-revision` pin: audit all caller
  workflow YAML during planning, before native jobs are allocated. The pinned
  policy script checks parse coverage, duplicate keys, executable-job timeouts,
  reusable-call boundaries and immutable action/workflow references; permissions
  requiring review are reported rather than stripped. This is a narrow static
  policy, not actionlint's full schema, security certification or OpenRewrite.
  It uses hash-locked PyYAML wheels in an isolated runner environment. It never rewrites YAML.
- `verify-source-payload: true` with `source-package: true` and a full
  `engine-revision` pin: cross-check the source payload manifest against the
  verified Linux OBS 32.2.0 binary package before either upload. Caller-owned
  license and payload policy remain authoritative; no ABI or runtime claim.

- `collect-qualification: true` with `upload-artifacts: true` and an updated
  `engine-revision` adds one Ubuntu collector job after the entire selected
  matrix succeeds. It reuses the verified Linux engine, independently
  reconciles the planned matrix, and downloads only the planned package
  families. It emits a static-only `qualification.json` in a distinct
  `obs-ci-qualification-MODULE-PUBLIC-attempt-N` artifact (14-day retention).
  Prefer enabling both retry-safe options for partial reruns. The collector
  selects the latest numeric named attempt for each leg, refuses corrupt
  latest candidates rather than falling back, and requires source and
  corresponding binary attempts to match. A flattened single-binary download
  has unknown artifact name/attempt, not an invented attempt. No extra
  token permissions, caller code execution, runtime/ABI attestation or release
  publication. If the engine bundle has expired, use a fresh dispatch.

Use a shared engine pin containing these scripts. No caller must adopt an
unqualified shared revision.

## Caller-owned drivers and qualified platform subsets

The default profile is `full` (eight target/version combinations).
`profile: linux-obs32` selects only the established Ubuntu 24.04 / OBS 32.2.0
target; `profile: linux` selects both Linux SDK versions without allocating unqualified Windows/macOS runners. Unsupported profiles and invalid module/package identifiers or Linux test floors
fail at planning before native runners are allocated.
Pinned caller workflows can also set `targets` and `obs-versions` as
comma-separated subsets of the profile. Empty selectors retain the
profile defaults. For example, a qualification run excluding an
unavailable Apple Silicon runner uses:

    profile: full
    targets: linux-x86_64,windows-x64,macos-x86_64

The collector independently plans precisely this subset and records both
selectors in its receipt. It requires a Linux target to reuse its Linux
engine; source-package upload additionally requires Linux OBS 32.2.0.
Invalid/duplicate selectors and an empty intersection fail during planning.
A subset receipt is not evidence for omitted platforms or OBS versions.
Before allocating native runners, the planning job now checks the caller
checkout for the selected driver's required scripts. Set
`checkout-submodules: true` to recursively check out pinned public Git
submodules in both planning and build jobs; the default remains false
for callers with specialized/private dependencies. Additional required
files or directories can be listed under `required-paths` (one
repository-relative path per line). Missing paths, escapes, or uninitialized
submodules fail in planning before OBS SDK provisioning.

The default driver preserves the original pinned SDK verifier contract.
With `driver: caller`, the shared workflow runs the caller's
`.github/scripts/ci-verify.sh` after installing the common Linux dependencies.
It receives TARGET, MODULE, PUBLIC_NAME, OBS_VERSION, MINIMUM_TESTS, ARCHIVE and
RUNNER_TEMP. The caller owns SDK provisioning, any additional dependencies,
all regression and package-content gates, and must produce the archive and
single-entry checksum at RUNNER_TEMP/plugin-ci. A successful driver exit
does not replace the common archive checksum verification.

For caller-owned drivers that use the shared Rust executable, opt in with
`engine-revision: <full-commit-sha>` (the same shared engine revision the
caller expects). The workflow compiles one locked executable per selected
architecture, transports a one-day same-run bundle, verifies host, revision,
Cargo.lock, toolchain, size and SHA-256, and sets `OBS_CI_ENGINE_ROOT`
to the restored source checkout with `target/release/obs-ci`
(or `obs-ci.exe`). The caller must use this root instead of rebuilding
the engine. Existing callers are unchanged unless they opt in; the engine
bundle is an internal test artifact even if plugin artifact upload is disabled.
Without retry-safe engine artifacts, use a fresh dispatch for full retries of
the engine-producing jobs.

An additional opt-in, `linux-engine-cache: true`, allows the Linux engine
producer to reuse a verified compiled executable bundle across runs of the
same caller repository. It requires a full `engine-revision` and is only
eligible on GitHub-hosted Linux push or workflow_dispatch runs of the caller's
default branch. PR, tag, other branch and non-Linux runs compile normally.
The cache key includes the exact engine revision, target, Cargo.lock digest,
runner image identity, Rust and Cargo versions, compiler/linker versions,
OS release and complete dpkg status digest. Missing image identity or
detected compiler/Cargo configuration overrides disables caching. The
namespace version must change if the compilation contract changes.

Only the executable and its existing ENGINE.json receipt are cached; no
Cargo target tree, credentials or source checkout. There are no restore-key
fallbacks. Exact cache hits pass the existing host/revision/lock/toolchain/
size/SHA-256 verifier before reuse, then follow the unchanged same-run
artifact transport. Non-exact, corrupt or unexpected restored bundles fail
closed; disable the option to rebuild or remove a known bad cache entry
through normal repository cache management. A cache miss compiles locked
Rust, packs and verifies the bundle before saving. The checksum receipt is
not a signature; this optimization trusts the caller's default-branch
cache writers and the hosted runner image. It does not provide protection
against a malicious writer able to forge both executable and receipt.
No sharing across caller repositories is implied.

Local qualification replayed the actual key and compile/verify shell blocks
with a clean pinned checkout, offline Cargo, simulated cache outputs and
real executable bytes. The hosted cache restore/save integration and
Windows/macOS caching are not qualified; Windows/macOS caching is not
enabled by this option. No existing caller pins are migrated automatically.

For pinned caller engines, `required-engine-capabilities` optionally
accepts a comma-separated list of versioned CLI capability identifiers,
for example `catalog-v1,sdk-fingerprint-diff-v1`. The shared producer
verifies the exact bundled executable, then invokes its capabilities
command before cache save or artifact upload. Unknown requirements
(including engines too old to implement the command) fail closed.
No check is requested by default; older pins remain usable with the
previous workflow contracts. These identifiers describe implemented
CLI contracts, not hosted qualification, runtime ABI compatibility,
or availability of Linux-only SDK commands on non-Linux hosts.


For pinned caller adapters, `linux-first: true` additionally changes
scheduling, not coverage. All selected Linux rows (including their one
Linux engine producer) complete their original build, test, packaging and
audit steps before the remaining engine producers or native builds start.
The default is false. A selected matrix with no Linux row or no pinned
engine is rejected rather than silently adding or dropping work.
Linux-only selections run only the baseline phase. Artifact names,
source-package requirements, retry-safe options and per-leg test floors
are unchanged. The optional collector still checks the original complete
planned matrix, and refuses to run on incomplete or failed phases.
The same step and environment definitions are shared using GitHub Actions
YAML anchors and aliases, not reduced baseline scripts. Baseline job IDs
differ from the parallel path, so review required-check configuration and
external job-ID consumers before enabling the option. It trades potentially
longer successful-run wall time for fewer runner jobs on early failures;
actual hosted scheduling and cache-service behavior require a pilot.



Caller adapters invoking the shared Linux driver may also opt in with
`linux-sdk-cache: true` alongside `engine-revision`. This runs the caller's
dependency hook before computing the fingerprint and stores only the installed
SDK tree and its receipt at the original absolute prefix. The exact cache key
binds the shared engine SHA, SDK recipe, host/package database, compiler/tool
digests and workspace. No restore-key prefixes are configured; every restored
SDK is rehashed
and the receipt verified before any plugin build. In the explicit hosted
cache-preparation phase, rejected restored directories are quarantined
without trusting any bytes, then rebuilt at the original prefix from
checksum-pinned OBS source. An environment change or failed fresh build
still fails the job. Cache misses are saved immediately after SDK verification,
before caller build/tests can alter the tree. The cache is immutable: an
existing bad key cannot be overwritten. With recovery disabled, subsequent
attempts rebuild until the entry expires or is explicitly evicted. With
recovery enabled, a successful rebuild can populate a separate repair key
and later jobs prefer it. If that slot is itself corrupt, rebuilding remains
safe but cannot replace it; choose a fresh generation explicitly. The new
engine pin also creates a new cache namespace. The namespace guard rejects
older engines that ignore the requested generation or omit the repair key. Direct sdk-prepare and caller build modes still reject
modified SDKs without automatic repair.
The dependency hook must be safe to run as a separate preparation step;
build/test/stage hooks retain their original execution. This is a trusted
GitHub Actions repository-scoped cache, not a signed remote SDK attestation
or cross-repository cache. Linux only; native Windows/macOS builds retain
their existing verified SDK bootstrap.

Specialized Linux verifiers can use the same cache without replacing their
build/test/stage implementation: provide `.github/scripts/ci-project.sh`
with the normal `ci_dependencies` hook, then invoke
`run-linux-caller.sh "$GITHUB_WORKSPACE" --sdk-only` from the caller
adapter after cache-key preparation/restoration. This performs the exact
same fingerprint, pinned SDK build or receipt verification, and SDK
version/header checks, then stops before plugin compilation. The existing
verifier must use `$RUNNER_TEMP/caller-work/obs/sdk` and retain its
test and package gates. SDK-only requires the opt-in cache path.

Optional `source-package: true` is available for caller-owned drivers.
On the Linux OBS 32.2.0 job, the caller must additionally prepare
RUNNER_TEMP/plugin-ci-source with PUBLIC_NAME-source.tar.gz, its SHA256SUMS
and the verified installed-file PAYLOAD-SHA256SUMS manifest. The source
archive checksum and nonempty, unique, relative payload-manifest paths are
checked before either artifact is uploaded. Source and binary
are uploaded separately with exact paths and 14-day retention. The shared source gate additionally checks a readable single-root tar/gzip\ncontainer, safe regular-file/directory paths, a root LICENSE or COPYING,\nand excludes common compiled-binary suffixes. Full license compliance,\ntracked-file allowlists and installed-payload hash validation remain\nthe caller's responsibility. No release is created.

## Adoption

The historical production Streaming Media caller calls the workflow pinned at
`197937941f13cd2adabd302a19691b44b62b2032`. Its temporary local copy has
been removed. [Hosted pilot run](https://github.com/myrqyry/streaming-media-source/actions/runs/45566510651)
completed all eight jobs; all eight public-name packages were downloaded,
inspected and checked against their SHA-256 manifests.

Historical native caller example (requires the verifier contract above):

```yaml
jobs:
  build:
    uses: myrqyry/obs-plugin-ci/.github/workflows/build.yml@197937941f13cd2adabd302a19691b44b62b2032
    with:
      module: obs-streaming-media
      package-name: streaming-media-source
      minimum-tests: 10
```

The isolated current Linux pilots passed at shared pin
`82f5fd2fd93769d415d9450017ffea1ada2a7486`:
[native pilot](https://github.com/myrqyry/streaming-media-source/actions/runs/47264390198)
and [pinned shared-engine pilot](https://github.com/myrqyry/streaming-media-source/actions/runs/47265995172).
The latter used a narrow caller adapter, verified same-run engine bundle,
required capabilities and independent hosted collector. The production caller
pin has not been migrated. See the qualification guide for exact artifacts,
scope and outstanding native platform checks.

Do not migrate other repositories until their actual build targets,
resource files, dependency licenses, regression gates and package layouts
have been assessed. Preserve plugin-specific codec, GPU, inference and
signing qualification separately. A green build is not runtime proof.

The shared workflows install Python tools with `--require-hashes` and
`--only-binary=:all:`. The reviewed locks live in
`requirements/yaml.txt` (PyYAML 6.0.1) and `requirements/format.txt`
(clang-format 19.1.1, gersemi 0.21.0, appdirs 1.4.4, lark 1.3.1,
and PyYAML 6.0.1). The reusable workflows embed the matching lock
because they check out caller code and may use older engine pins.
Contract tests reject divergence between the inline and checked-in
locks. To update dependencies, review the exact wheel hashes from
PyPI, update both copies together, and qualify all intended runner
targets. Source distributions and unlisted wheels are deliberately
rejected. The current lock covers CPython 3.11 on Linux x86-64,
Windows x86-64, macOS Intel and Apple Silicon, plus CPython 3.12
on Linux x86-64 for formatting. It does not establish support
for every Python version or CPU architecture.

Run local contract tests with Python 3.11+, Bash and PyYAML:

    PYTHONDONTWRITEBYTECODE=1 python3 tests/test_workflow.py

The repository also runs this contract suite on Ubuntu, Windows, macOS
Apple Silicon and macOS Intel via its own ci.yml on main pushes, pull
requests and manual dispatches. This is infrastructure-only testing, not
OBS SDK build or runtime qualification.

The tests cover the eight unique target/version combinations, exact
upload paths, permission boundaries and real checksum-gate execution.
Hosted workflow-call execution and artifact upload passed for the Streaming
Media pilot. The caller-driver/subset path also passed the [Framerot Linux OBS 32 pilot](https://github.com/myrqyry/framerot/actions/runs/45577168933), including all 18 native tests and both downloaded artifact audits.

Source: myrqyry/streaming-media-source, merged baseline 2fbb807.

## Rust CLI (local tooling)

The standalone obs-ci executable is an incremental port of the shared
CI contract. Build it locally with Rust 1.93.1 (the toolchain tested here):

    cargo build --release --locked
    ./target/release/obs-ci plan --module obs-streaming-media --minimum-tests 9
    ./target/release/obs-ci audit /path/to/module-test.zip

On Windows use target/release/obs-ci.exe. The plan command accepts the
current full, linux and linux-obs32 profiles, driver and source-package options,
and optional comma-separated target and pinned OBS-version filters:

    ./target/release/obs-ci plan --module framerot --minimum-tests 18 --driver caller --source-package --targets linux-x86_64,windows-x64 --obs-versions 33.0.3

Matrix output retains the existing row fields and adds emit_source. Exactly
one selected Linux row hosts a requested source package, preferring the first
row in catalog order. Empty or unsupported selections and source requests
without Linux are rejected. Selection is a planning capability, not proof
that a particular plugin has been qualified on those targets. Audit is read-only:
it checks the adjacent SHA256SUMS, ZIP or tar/gzip integrity, safe member
paths and types, duplicate/case-colliding names, and basic payload exclusions.
It prints a JSON receipt with archive name, SHA-256, size and file counts.

The Rust auditor applies fail-closed resource limits to archive inspection,
including payload-manifest generation and native-module inspection:

- 2 GiB compressed archive and decoded data ceilings; decoded budget is
  also limited to 1,024 times the compressed size, with a 64 MiB allowance
  for small, highly compressible assets. ZIP uses both member and aggregate
  budgets; tar/gzip counts the entire decoded stream, including headers,
  padding and the drained gzip tail.
- 100,000 archive members, 64 path components, 4,096 UTF-8 path bytes,
  250,000 distinct case-folded path prefixes and 64 MiB of original/folded
  prefix strings. An entry that would exceed a limit is refused.
- Adjacent SHA256SUMS is limited to 4,224 bytes, and PAYLOAD-SHA256SUMS
  to 16 MiB and 100,000 entries with the same path length/depth ceilings.
  The existing 128 MiB captured-module inspection limit is unchanged.

Tar/gzip inspection now hashes the compressed input as it is decoded,
using one forward-only pass. The checksum manifest's exact name and
digest syntax are checked first, and the computed digest is compared
before any receipt or payload manifest is returned. Consequently, a
well-formed but incorrect checksum may incur bounded decompression
work before rejection. All gzip trailers must still validate; compressed
byte counts must match the initial file size. ZIP retains its hash-first,
seek-based inspection rather than buffering an entire archive.

Declared ZIP sizes are checked against actual bytes while draining members;
valid data-descriptor ZIPs remain supported. The budget reader distinguishes
actual EOF from a limit being reached, so integrity/footer checks cannot
silently succeed on truncated output. Receipt fields and CLI arguments
are unchanged. These limits apply to the Rust auditor, not older pinned
Python workflow implementations. They are not a complete adversarial
parser-memory guarantee: ZIP central-directory parsing and tar extension
metadata handling occur partly inside the archive libraries before
member-level checks. Do not treat this as a sandbox or proof of safety
for arbitrary malicious archives.

To write a binary archive from a caller-prepared, isolated staging tree:

    ./target/release/obs-ci pack --stage /path/to/payload --output /path/to/new-artifact-directory --archive-name example-test.tar.gz
    ./target/release/obs-ci payload-manifest /path/to/new-artifact-directory/example-test.tar.gz

The writer preserves regular-file modes (Unix), rejects links and unsafe
archive paths, verifies every file digest against the staged inventory,
and creates the archive plus SHA256SUMS in a fresh directory without
overwriting existing files. It does not select module contents, install
the plugin, or establish ABI compatibility. Use inspect-module and real
caller runtime tests for those contracts. The output is not a crash-atomic
multi-file transaction; use a private, quiescent staging/output workspace.
The manifest command audits the resulting archive and emits sorted
per-file SHA-256 entries for a source package's PAYLOAD-SHA256SUMS.

For Linux callers needing the already hosted-tested shell SDK preparation
recipe, scripts/prepare-linux-sdk.sh takes a work directory and pinned
OBS version. It is the EmuLens b72651e recipe (not the experimental Rust
SDK executor). Keep the caller's dependency/feature/test requirements
separate; the standalone reusable workflow remains backward compatible.

On an older Linux development host with a separate FFmpeg 8 shared-library
and header installation, the shell SDK recipe accepts an explicit local
prefix for OBS 33.0.3:

    OBS_CI_LOCAL_FFMPEG_PREFIX="$HOME/.local/opt/ffmpeg-8.1.3" bash scripts/prepare-linux-sdk.sh /path/to/fresh-work 33.0.3

The override is rejected for OBS32 and hosted Actions jobs. All five
FFmpeg component prefixes and ABI majors are validated before downloading
OBS, and CMake is directed to the chosen prefix. For local caller builds
and runtime checks, explicitly set PKG_CONFIG_PATH to that prefix's
lib/pkgconfig and LD_LIBRARY_PATH to its lib directory plus the chosen
SDK's lib directory as appropriate. Do not globally export these paths
or mix FFmpeg ABI generations into an existing OBS process. This is a
local SDK qualification path, not a hosted cache or a replacement of
the system OBS installation.

For source packages:

    ./target/release/obs-ci audit-source /path/to/plugin-source.tar.gz --binary /path/to/plugin-test.tar.gz

The source gate checks a single root, nonempty root license, safe member
paths/types, common compiled-file exclusions and the adjacent
PAYLOAD-SHA256SUMS. Leading comment-only Git PAX metadata is accepted;
global path/size overrides are rejected. With --binary, the auditor
independently checks the binary archive and matches every regular-file
path and SHA-256 against the payload manifest, rejecting missing, extra
or changed files. Without --binary, payload_verified is false; only the
source archive and manifest structure have been checked. This is not a
full license-compliance or tracked-source provenance audit.

Run the Rust tests and the cross-implementation parity suite:

    cargo test --locked
    cargo build --locked
    python3 tests/test_rust_parity.py
    cargo clippy --locked --all-targets -- -D warnings

The native driver retains its existing workflow contract. The Rust engine
implements SDK preparation, archive and native metadata tooling; caller
adapters still own their plugin-specific build/test/stage gates. Rust is
required only when opting into the pinned shared-engine path or local CLI.
Self-CI checks both implementations across runner families. The narrow Linux
shared-engine path has passed hosted qualification; broader coverage is
tracked in the qualification guide. The dependency lockfile is committed.

### Isolated Linux sanitizer qualification

For a caller with an existing CMake/CTest suite, run a separate instrumented
Debug build in a fresh directory outside the source checkout. For example,
from the engine checkout:

    python3 scripts/sanitized_ctest.py ../obs-plugin /tmp/obs-starter-asan \
      --sanitizer address --minimum-tests 3 --cmake-arg=-DENABLE_TESTS=ON \
      --cmake-arg=-Dlibobs_DIR=/path/to/sdk/lib/cmake/libobs

Repeat using a different unused directory and `--sanitizer thread` for TSan.
The address mode includes UBSan, with fatal reports and leak detection;
thread mode is separate. The runner defaults to Clang/Clang++, Ninja and
Xvfb, accepts explicit SDK and caller feature options, and rejects CMake
instrumentation overrides. Tests use an isolated home, emit a JUnit receipt,
and fail on missing, skipped, failed or fewer-than-required tests. It does
not install, stage, publish or produce a release archive. The caller still
owns meaningful tests, SDK choice and any non-CTest runtime qualification.
Prebuilt dependencies such as libobs and Qt are not themselves instrumented.

The Linux engine self-CI exercises real clean and faulty programs (ASan
use-after-free, UBSan signed overflow and missing/skipped test rejection).
The TSan race negative control is explicitly enabled via the manual
`qualify-tsan` input or locally:

    OBS_CI_TEST_TSAN=1 python3 tests/test_sanitized_ctest.py

A sanitizer runtime incompatibility is a failed qualification, not a clean
report. No default production caller/release path changes.

If TSan reports a Qt/GLib eventfd race or its own fork/clone assertion,
isolate dependency behavior before changing a plugin:

    python3 scripts/sanitized_ctest.py fixtures/qt-sanitizer-probe /tmp/obs-qt-tsan \
      --sanitizer thread --minimum-tests 2

Requires Qt6 Core, Widgets and DBus development packages. On the local
Clang 18.1.3 / Qt 6.4.2 Linux environment both independent programs
reproduce the Streaming Media TSan failures with no OBS code.
This does not establish that either report is benign on every version.
The probe is manual; do not use a suppression or skip to certify the
original full suite. Record exact versions and preserve failing receipts.

For an OBS/OpenGL dependency control that never loads a plugin, use the
shared standalone startup, draw/readback and video-output fixture:

    python3 scripts/sanitized_ctest.py fixtures/obs-sanitizer-probe /tmp/obs-dependency-asan \
      --sanitizer address --minimum-tests 3 --cmake-arg=-Dlibobs_DIR=/path/to/sdk/lib/cmake/libobs

Repeat with a fresh directory and thread mode. Against the local OBS
32.2.0 SDK, Clang 18.1.3 and Mesa llvmpipe 25.2.8, strict leak detection
reported 3312 bytes at startup and 3424 bytes after draw or video output.
TSan passed startup and draw but reported a Gallium mutex race during
video output. These controls reproduce the corresponding Renderloom
dependency reports without loading its binary. They are diagnostic,
not expected-green gates or a justification to suppress findings;
matching reports do not exclude plugin-specific defects.


### Verified handoff and native inspection

    ./target/release/obs-ci handoff /path/to/module-test.zip --public-name public-test.zip
    ./target/release/obs-ci inspect-module /path/to/plugin-test.tar.gz --module framerot --target linux-x86_64 --obs-version 32.2.0

Handoff requires an audited binary archive and a matching SHA256SUMS in an
isolated staging directory on a filesystem supporting hard links. It
refuses destination collisions, preserves archive bytes, uses a staged
backup and atomically replaces the checksum manifest. On manifest failure
it attempts rollback; if restoration fails the backup path is reported.
It is not a crash-atomic multi-file transaction; do not run concurrent
writers against the same staging directory.

Native inspection checks the exact qualified OBS layout for the requested
module and version, 64-bit ELF shared objects, PE DLLs or thin Mach-O
bundles/dylibs, target architecture and the three required OBS exports
(obs_module_load, obs_module_set_pointer, obs_module_ver). It reports
linked libraries without executing code. The module inspection limit is
128 MiB; universal Mach-O is not supported yet. Static inspection does not
establish runtime loadability, ABI compatibility, dependency resolution,
signature validity or the actual OBS version used to build the binary.

For deeper opt-in Linux x86-64 inspection:

    obs-ci inspect-elf-abi /path/to/plugin-test.tar.gz --module framerot --obs-version 32.2.0

The separate schema-1 report embeds the unchanged verified module
receipt, lists undefined global/weak dynamic symbols, declared GNU
symbol-version requirements by library, per-import version names and
associated version libraries, SONAME, RPATH and RUNPATH. Unversioned
imports have null version/library (not a guessed provider). Weak
imports are not necessarily required for loading. Incomplete version
metadata, inconsistent counts and unknown import version indices fail
closed. The additional report caps dynamic symbol count at 250,000 and
import/version string accounting at 32 MiB, in addition to the existing
archive limits. This is not a bound on all parser allocations.

The command advertises `inspect-elf-abi-v1` through capability
negotiation. It does not run the binary or use ldd, resolve dependencies,
verify imported symbol availability against a particular SDK, enforce
a maximum glibc/GLIBCXX version or qualify transitive dependencies.
It is not enabled as a mandatory workflow gate, and PE/Mach-O extended
ABI reporting is not implemented yet.

To compare imports against specific Linux x86-64 shared libraries:

    obs-ci compare-elf-providers /path/to/plugin-test.tar.gz --module framerot --obs-version 32.2.0 --provider /path/to/sdk/lib/libobs.so

Repeat --provider for up to 16 explicit direct DT_NEEDED libraries.
The schema-1 report binds each supplied library's canonical path,
SONAME, byte count and SHA-256 to the unchanged module receipt. Paths
may resolve symlinks; unrelated or duplicate SONAMEs and invalid
provider metadata are rejected. Verify the SDK receipt separately before
using SDK files as reference providers. The command neither locates
libraries automatically nor certifies the provider files' provenance.
It reports exact versioned export matches or missing symbols for a
supplied declared provider, absent declared providers, missing GNU
version definitions, and candidate exports for unversioned imports.
Only unversioned/default-version exports are candidates for an
unversioned import. Weak imports remain marked. Candidate matches are
not a determination of runtime symbol binding, and negative results
for unversioned imports are not proof of incompatibility. A successful
command emits evidence, not an ABI pass/fail verdict; consumers must
interpret its statuses. It does not check relocation types, type
signatures, transitive dependencies, search order or dlopen/dlsym.
Advertised capability: compare-elf-providers-v1.

Enforce explicit numeric version ceilings using the inspected GNU
version requirements (not the version of the build host):

    obs-ci check-elf-versions /path/to/plugin-test.tar.gz --module framerot --obs-version 32.2.0 --max-version GLIBC=2.38 --max-version GLIBCXX=3.4.29

Repeat --max-version for up to 32 case-sensitive FAMILY=VERSION
constraints. Families are matched by the FAMILY_ prefix of declared
version requirements; limits compare unsigned dot-separated numeric
components with trailing zeros ignored. Every requested family must
have an observed numeric requirement. Unknown/nonnumeric requirements
in selected families, duplicate constraints, invalid limits and
exceeded ceilings fail with a diagnostic and no successful JSON.
Unselected families are not checked. A successful schema-1 report
includes the unchanged module receipt, requested ceilings and observed
maxima, with runtime_qualified=false. This strict opt-in policy checks
declared direct ELF version requirements, not transitive dependencies,
library availability, actual loadability, or an OS compatibility floor.
No default ceilings are imposed. Example numbers are not recommended
deployment baselines. Advertised capability: check-elf-versions-v1.

For direct Windows x64 PE import evidence:

    obs-ci inspect-pe-abi /path/to/plugin-test.zip --module obs-streaming-media --obs-version 32.2.0 --deny-debug-crt

The separate schema-1 report embeds the unchanged module receipt and
reports ordinary imported DLLs (case-normalized), names and hints or
ordinal-only imports, recognized Microsoft runtime DLLs, recognized
debug CRT DLLs and the PE subsystem version. Ordinary import descriptors
and thunks must be file-backed, bounded and terminated; the descriptor
library set and import count must agree with existing module inspection.
The added traversal limits 4096 descriptors, 250,000 imports and 32 MiB
of accounted import strings; these are not bounds on all parser
allocations. Delay-load directory presence is explicitly reported, but
its contents are not yet parsed. Optional --deny-debug-crt fails closed
on delay-load presence or recognized debug CRT names (ucrtbased and
debug variants of numbered msvcr/msvcp/vcruntime/concrt/vcomp families).
Without this flag, the report is diagnostic only. This is not exhaustive
CRT detection, dependency resolution, OS compatibility, Authenticode
verification or a runtime load test. No default CI behavior changes.
Advertised capability: inspect-pe-abi-v1.

For macOS static load-command evidence and explicit universal validation:

    obs-ci inspect-macho-abi /path/to/plugin-test.zip --module obs-streaming-media --obs-version 32.2.0 --target macos-universal

Targets macos-arm64 and macos-x86_64 require the corresponding thin
little-endian 64-bit bundle/dylib; macos-universal requires exactly
one arm64 and one x86_64 slice in a standard big-endian FAT_MAGIC
32-bit-offset container. Checks include slice bounds, alignment,
non-overlap, matching CPU/subtype, load-command region bounds and
required OBS exports in each slice. FAT64 and other architectures
are not supported. Schema-1 output binds the archive and member path,
per-slice SHA-256 and size, deployment and SDK versions (null if
absent), ordered dylib load kinds/versions and RPATHs, install name,
signature-command presence and classic/chained binding metadata
presence. Non-macOS or duplicate deployment commands are rejected.
Signature presence is not signature verification; chained fixups and
classic binding streams are not decoded into imports. This is not
runtime dependency resolution, notarization, deployment compatibility
or a release packaging operation. The existing thin inspect-module
contract, production matrix and caller workflows are unchanged.
Advertised capability: inspect-macho-abi-v1.






### Read-only audit and recovery tools

Recover a known corrupt source archive without deleting it:

    obs-ci sdk-quarantine-source --cache /path/to/source-cache --obs-version 32.2.0 --recipe legacy-core

Stop other cache users first. The explicit command only moves an existing
regular archive with a mismatching digest to a unique retained directory,
prints its path and both hashes, and frees the original cache slot. It refuses
verified bytes or symlinked cache entries. Then use the existing sdk-fetch
or sdk-prepare path for a fresh, checksum-verified download. A fresh download
digest mismatch remains an error; no automatic repair of arbitrary paths.
This is distinct from the hosted installed-SDK cache restore/rebuild logic.

After downloading the actual production-contract artifacts into one clean
directory (one exact subdirectory per selected artifact), independently audit:

    python3 scripts/collect_caller.py --engine target/release/obs-ci --downloads /path/to/downloads --module example --minimum-tests 10 --profile linux --caller-revision FULL_CALLER_SHA --workflow-pin FULL_WORKFLOW_SHA

Add `--package-name`, `--source-package`, `--target`, `--obs-version`,
`--run-id`, `--caller-repository` or `--feature-variant` as appropriate.
Use `--engine-pin` to declare the engine revision separately from the reusable
workflow pin; the automatic collector does not assume those revisions match.
Manual selection rejects duplicate attempts by default; use `--select-latest
--run-attempt N` only for candidates from the same run. Optional
`--planned-matrix-json` cross-checks the independent matrix against the
workflow plan. The script derives expected
legs from the Rust planner, rejects missing/extra/ambiguous artifact sets,
rechecks exact file membership, checksum, native format/architecture/exports,
and cross-verifies source payloads against the actual Linux OBS32.2.0 binary.
Its JSON output labels revision, pin, feature, run ID and attempt-name
inferences as declarations, not independently authenticated provenance.
Requested minimum tests are not observed test counts. Static audit does not
prove hosted execution, ABI, runtime loading, dependency resolution or devices.
Use a caller-selected subset only for explicitly scoped static audits.

For a saved GitHub Actions run (including jobs and steps):

    gh run view RUN_ID -R OWNER/REPO --json databaseId,headSha,status,conclusion,jobs > run.json
    python3 scripts/run_report.py run.json

Optional `--annotations annotations.json` accepts an object keyed by job ID
with arrays of check-run annotation objects. Explicit budget evidence plus no
started steps identifies infrastructure blocking; otherwise unstarted failures
remain unknown. Failed-step categories identify the observed boundary, not
the root cause. No API mutation, retries or qualification claim.

### Export CI evidence into the Loam workbench

The optional read-only exporter supports the existing Loam Active Work HTML
workspace's schemaVersion 1 JSON merge. Capture the exact attempt (do not
use an older qualification report for a newer attempt):

    gh run view RUN_ID -R OWNER/REPO --attempt N --json attempt,databaseId,headSha,headBranch,status,conclusion,jobs,url,createdAt,updatedAt > run.json
    gh run download RUN_ID -R OWNER/REPO --name obs-ci-qualification-MODULE-PUBLIC-attempt-N --dir downloaded-report
    python3 scripts/dashboard_export.py run.json --qualification downloaded-report/qualification.json > loam-ci-import.json

Open the existing dashboard's Import workspace dialog and merge the JSON;
use its explicit replace option only when deliberately refreshing the same
record. Stable IDs are scoped by repository, run ID and attempt. The
default merge preserves local edits and prevents duplicate imports. If the
project directory differs from the repository basename, pass
`--project LOAM_PROJECT`. Omit `--qualification` for pending or failed
attempts, or successful runs without a collector report. The exporter
cross-checks report identity, nonempty module receipts and successful
collector/upload steps, but does not independently authenticate the source
JSON or re-audit package bytes. A Verified work record with Partial
verification means only the recorded static slice. The original JSON
evidence is retained in the source fields; no runtime, ABI or actual test
execution attestation is inferred. No network calls, live dashboard
storage mutation, automatic publication or dependency on a dashboard
server.

### Diagnose SDK cache misses and qualify recovery

The cache-key phase logs one `OBS_CI_SDK_FINGERPRINT` JSON line after
caller dependencies are installed. Compare these records between attempts
to distinguish recipe, exact install prefix, OS, package database or tool
changes. The hash and reuse policy are unchanged: different fingerprints
must not share a compiled SDK. The package database digest alone does not
identify which individual package changed.

The branch-scoped `sdk-recovery-probe.yml` workflow is for controlled
hosted qualification only. On `ci/sdk-recovery-probe`, it uses a unique
run/attempt generation, saves a tiny deliberately invalid primary fixture
in that namespace, restores it through the pinned cache action, invokes
the real shared Linux SDK recovery path, checks preserved quarantine
bytes, saves the verified rebuild in the separate repair slot, then
restores and re-verifies that repair at the original install prefix.
Freshly built SDK files and directories have group/other write bits removed before sealing,
so ordinary cache extraction does not alter the exact receipt. Restored
SDK entries are never chmod-normalized or silently accepted.
No production cache namespace is written or deleted. A successful probe
establishes cache transport and actual SDK recovery on one runner, not
cross-run environment equivalence, native plugin loading or ABI.

### Capture and independently re-audit an exact hosted attempt

With an authenticated GitHub CLI, the capture helper combines the manual
steps above into one read-only operation:

    python3 scripts/capture_run.py --repo OWNER/REPO --run-id RUN_ID --attempt N --output NEW_EVIDENCE_DIRECTORY --engine target/release/obs-ci

The output directory must not exist. It preserves the exact attempt's
run metadata, artifact inventory, current collector report and Loam
import. With a trusted local engine, it downloads the selected packages
by exact names, independently derives the expected matrix, rechecks each
native receipt and any source payload, and compares the results to the
hosted report. The local engine's digest is recorded; its revision is
not assumed equal to the hosted engine pin. No downloaded executable is
run. Named artifacts must agree with the selected receipt; a flattened
singleton is resolved only when its eligible name is unambiguous.
Pending/failed runs and successful runs without an observed collector
produce status-only records. Omit `--engine` to capture a matching report
without re-auditing packages. A missing or invalid current report fails
closed. Partial evidence survives errors, but `capture.json` and the Loam
import are not emitted before requested checks succeed. This command
does not schedule, rerun, install, or publish anything.

### Isolated packaged Linux runtime initialization

For trusted caller packages only, the Linux runtime smoke tool separately
tests the exact downloaded binary against a specified real libobs library:

    python3 scripts/runtime_smoke.py --archive PATH_TO_PACKAGE.tar.gz --qualification qualification.json --engine target/release/obs-ci --libobs /path/to/libobs.so.30 --module MODULE --obs-version 32.2.0 --source-id EXPECTED_REGISTERED_ID --output NEW_EVIDENCE_DIRECTORY

The package must be next to its SHA256SUMS, and its independent native
inspection must match the qualification receipt. The tool checks the exact
runtime version, opens and initializes the actual packaged module, checks
newly registered source IDs and shuts down. It uses a separate Xvfb process,
temporary HOME/XDG paths and a fresh extraction directory. No installation
or live OBS profile changes. It executes trusted plugin code and is NOT a
security sandbox. Requires Linux x86_64, Python 3.11+, Xvfb and a compatible
installed libobs/dependency environment. Repeat `--dependency-dir` for
explicit trusted non-system library paths (e.g. isolated FFmpeg 8 for
OBS 33). Inherited dynamic-library overrides are not used. Output
runtime.json is a separate,
narrow module initialization receipt with archive and libobs digests; no
frontend, rendering or full ABI certification is inferred. A failure keeps
the runtime log but emits no successful runtime receipt.

Repeat `--registry-id KIND=ID` to require newly observed registrations
in a specific category: source, input, filter, transition, output,
encoder or service. The original --source-id remains supported; at
least one requirement of either form is mandatory. The schema-1
runtime receipt adds a versioned registry section containing before,
after and newly added IDs for every category, required typed IDs, and
display names/output flags for new sources. Source categories overlap:
an input is also a source. Numeric output flags describe registered
capabilities, not demonstrated behavior. Built-in registrations do not
satisfy new-ID requirements. Enumeration and display-name callbacks
execute within the trusted isolated worker. This does not instantiate
objects, exercise their lifecycle, or validate audio/video processing.

The optional real-package regression compiles the checked-in registry
fixture and exercises the actual runtime harness against explicitly
supplied Linux OBS 32.2.0 SDK bytes (build the Rust debug CLI first):

    OBS_CI_REGISTRY_SDK=/path/to/sdk python3 tests/test_runtime_smoke.py

Without that environment variable the real SDK case is skipped; the
other boundary and registry contract tests run normally.

For explicit non-video source lifecycle checks, add
`--lifecycle-plan /path/to/plan.json` to the runtime smoke invocation.
For example, the checked-in registry fixture accepts:

```json
{
  "schema": 1,
  "cases": [
    {
      "input": {
        "id": "registry_input",
        "defaults": {"level": 4},
        "properties": ["level"],
        "update": {"level": 9}
      },
      "filter": {
        "id": "registry_filter",
        "defaults": {"level": 4},
        "properties": ["level"],
        "update": {"level": 12}
      }
    }
  ]
}
```

Each case selects a newly registered input and optionally a newly
registered filter. Required defaults and updated settings are explicit
scalar values; named top-level properties must exist. The worker
creates private objects, requires a synchronous update signal (a
nonnull OBS source pointer or merged settings alone is not sufficient
evidence of plugin creation/update), verifies filter lookup/count/parent
on attachment and detachment, releases strong references and checks
weak-reference expiry and destruction signals before shutdown. The
fixture additionally verifies the plugin's own update/destroy logs.
The report includes observed fields, property type codes and canonical
JSON plan SHA-256. The plan is limited to 16 cases and 64 KiB, and each
object to 64 required settings/properties. Video-flagged objects are
rejected because their updates require a video tick. No graphics/audio
pipeline initialization, nested property validation, media output,
device operation or full runtime qualification is implied. Destruction
signals precede plugin teardown; the worker must also exit normally
after shutdown. Only run explicitly trusted modules and plans, since
create/update/property callbacks execute native plugin code.

For an opt-in repeated lifecycle allocation-balance probe, add a
`"repeat"` object to the same lifecycle plan, for example:

```json
"repeat": {"warmup": 4, "iterations": 64, "max_allocation_growth": 0}
```

The worker initializes software OpenGL (64x64) and audio so libobs
can synchronize its media threads and destruction queue. It executes
all lifecycle cases on every warmup and measured iteration, including
reference expiry and destruction-signal checks. After releasing all
objects and weak references, it waits for a destruction-queue pass
that reports no additional work (bounded to 16 passes). The last
warmup's process-wide libobs bnum_allocs count is the baseline.
Each measured count must not exceed baseline plus the explicitly
chosen allowance. A successful receipt records warmup counts,
measured counts, peak/final net growth, completed objects and the
graphics module digest; cases describe the final completed iteration.
The bounds are 1–16 warmups, 2–128 measured iterations, 0–10000
allowed growth and at most 512 total object lifecycles. The usual
worker deadline still applies. The SDK OpenGL/data layout required by
the video probe is also required here. No physical devices or normal
OBS profile are used by the harness.

This checks net outstanding OBS-allocator allocation counts, not
bytes, general malloc/new allocations, GPU/OS resources, or a proof
that no memory leaks exist. Warmup leaks and offsetting allocations
can escape detection; global caches and asynchronous plugin activity
can affect counts. Use a controlled synchronous non-video fixture,
explicit allowance and sanitizer/allocator instrumentation where
stronger evidence is needed. A zero allowance is not a universal
plugin requirement. The separate fixture build with
REGISTRY_LEAK_ALLOC intentionally leaks one bmalloc allocation per
destroyed object solely to verify rejection in a disposable worker.


For deterministic post-filter audio capture, use `--audio-plan`
instead of --lifecycle-plan. It initializes isolated libobs audio at
48 kHz stereo, creates a newly registered audio-only input and filter
using default settings, submits the same explicit planar float block
through obs_source_output_audio before attachment, with the filter
attached, and after removal, and captures actual output with
obs_source_add_audio_capture_callback. Example for the registry fixture:

```json
{
  "schema": 1,
  "input": "registry_input",
  "filter": "registry_filter",
  "input_samples": [[0.5, -0.5], [0.25, -0.25]],
  "expected_samples": [[0.125, -0.125], [0.0625, -0.0625]],
  "tolerance": 0.000001
}
```

Both planes must have the same length (1–4096 frames), finite samples
in [-1,1], and an expected response distinguishable from bypass at the
specified absolute tolerance (positive, at most 0.01). Each stage must
produce exactly one synchronous unmuted capture with the expected
frame count and finite samples. The report records actual samples,
maximum absolute error and SHA-256 of little-endian planar float32
bytes for each stage, plus the plan digest. Intended for synchronous
stateless or immediate-response filter fixtures; buffering/latency,
resampling, source-generated audio, mixer/output devices, monitoring,
and real-time performance are not qualified. No physical audio
capture or playback is requested by the harness. Trusted module
callbacks may themselves access devices or other resources, so use
explicitly approved test modules and plans only.

For synchronous offscreen video checks, use `--video-plan` instead of
--lifecycle-plan or --audio-plan. The explicit libobs library must be
in an SDK layout with sibling libobs-opengl.so and ../share/obs/libobs
data. The worker supplies that data directory to libobs's normal
data search (not an exclusive or verified shader-asset resolver),
initializes isolated software OpenGL video, and uses private source
and filter objects. Example for the runtime-video fixture:

```json
{
  "schema": 1,
  "input": "video_pattern",
  "filter": "video_mirror",
  "width": 64,
  "height": 64,
  "baseline": [[255,0,0,255],[0,255,0,255]],
  "filtered": [[0,255,0,255],[255,0,0,255]],
  "tolerance": 0
}
```

Dimensions are multiples of four from 16 through 512. The two RGBA
colors specify the entire left and right halves, not sparse pixel
probes; every channel of every pixel must satisfy the absolute
integer tolerance (0–8). The expected filtered image must differ
from baseline beyond tolerance. A distinct clear color prevents an
empty draw from passing. Render to an offscreen RGBA texture using
obs_source_video_render, stage and map the texture, account for
row stride, and verify baseline/attached/detached images. The receipt
records observed renderer, dimensions, max error, representative
colors, full-frame RGBA hashes, graphics module hash and plan hash.
The broader rendering_verified flag remains false because this is
a narrow synchronous fixture, not general rendering certification.
No frontend, actual GPU performance, asynchronous frames, HDR,
temporal effects or physical device behavior is qualified. No
automatic workflow gate or caller migration.

### Offline recording quality probe

When a caller has three frame-aligned recordings (original source,
encoder-fed video after any scale/filter/conversion, and encoded output),
run the optional dual-reference diagnostic:

```sh
python3 scripts/quality_probe.py --source source.mkv \
  --encoder-input fed.mkv --encoded recording.mkv \
  --output quality.json --max-frames 300
```

It decodes each distinct input file once with FFmpeg to RGB24, checks
matching dimensions, declared average frame rate and decoded frame count,
and reports per-frame PSNR/MSE against both references plus pre-encode
alteration. Alongside ordinary mean MSE, the report adapts
[VES's rank-weighted ranking](https://github.com/Xaymar/video-encoder-sampler)
to MSE for each comparison: sort frames worst to best, weight the
worst 2, the median about 1 and the best 0. Lower is better. This makes a
single severe quality drop count more than a few clean frames; it does not
rank multiple encoder configurations or compute VMAF. The JSON receipt stamps
SHA-256 checked before and after decode, stream metadata, FFmpeg version and
the metric backend, with the five worst frames for each comparison. NumPy accelerates the pixel arithmetic when
installed; the standard-library path remains available. At most 300 frames
are read by default; inputs must each be at most 1 GiB and at most 3840x2160.
Existing reports are never overwritten, and failures leave no partial report.
Requires local `ffmpeg` and `ffprobe`; it does not run inside OBS or add a CI gate.

Frame timestamps and temporal alignment must be established by the caller;
matching nominal rates and counts alone do not establish correspondence.
RGBA alpha and HDR precision are lost in RGB24. PSNR is a numeric diagnostic,
not VMAF or a subjective quality verdict. A deliberate filter effect can
lower the source comparison while improving the intended result; compare
encoded output with the actual encoder-fed reference to isolate encoding loss.

For explicit module resource and locale lookup, use
`--resource-plan plan.json` as a mutually exclusive probe mode. The
schema-1 JSON object has locale (e.g. es-ES), files (data-root-relative
paths mapped to expected SHA-256), strings (translation keys mapped to
expected values), missing_files and missing_keys (lists of expected
absences). Supply all fields; empty collections are allowed, with
1–128 total checks, a 64 KiB plan and 16 MiB per file read limit.
The worker starts libobs with the selected locale, uses the actual
obs_find_module_file and obs_module_get_locale_string APIs after
module initialization, and verifies exact paths, file hashes, lookup
success/value and expected absences. The parent compares requested
file identities and absences with the extracted package before and
after execution. The report records actual file sizes/digests,
locale observations and plan digest; collector mode is resources.
Expected missing keys use the bool-returning API, not a comparison
with the fallback text. Path requests are restricted to relative
ASCII components without traversal or symlinks. This is explicit
asset lookup, not general shader compilation, locale coverage,
proof of translation source provenance or OBS32/33 compatibility
beyond the actual runtime tested. Trusted module code only.

Every launched runtime worker now produces a separate
`runtime-diagnostics.json` on process completion or timeout. The
parent records the last atomic worker phase (library-load, version,
startup, media initialization, module-open/init, registry, selected
probe, shutdown, complete), first caught exception if any, exit
status, elapsed time and archive/library identities. A successful
runtime receipt also binds the diagnostics SHA-256. Worker rejection,
incomplete result, parent validation failure, timeout and signal
exit are distinct from success. Because xvfb-run is a shell wrapper,
a conventional 128+signal exit is labeled possible-signal-exit,
not a confirmed signal. Python faulthandler is enabled and core
file size disabled in the worker. The default worker deadline is
60 seconds; --timeout-seconds accepts 1–300. Timeout terminates
the new worker process group, not unrelated OBS processes.
The retained stdout/stderr prefix is limited to 8 MiB, with total
observed bytes, truncation flag, retained-log SHA-256 and severity
counts over retained lines. These are log observations, not an
automatic policy against warning/error messages. Preflight failures
before worker launch may lack diagnostics. This is not a sandbox,
a native stack unwinder, a guarantee of descendant cleanup outside
the process group, or a leak detector. Review logs before sharing.

Consolidate explicitly selected runtime runs without executing plugin
code using:

    python3 scripts/runtime_collect.py --manifest expected.json --evidence /path/to/evidence --output consolidated.json

The schema-1 manifest contains a cases array (1–128), each with a
unique name matching a direct child evidence directory. Each case
explicitly declares module, obs_version, target (linux-x86_64),
archive_sha256, libobs_sha256, local_audit_engine_sha256, mode
(registry/lifecycle/repetition/audio/video/resources), plan_sha256 (null for
registry; SHA-256 of canonical sorted-key JSON for other modes),
expected_new_ids (typed, sorted unique lists), and
dependency_directories (ordered absolute paths). Expected identities
should come from the intended package and test configuration, not
from the results being evaluated. The current runtime smoke tool
records these fields even on launched-worker failures. Older reports
without the identity fields must be rerun; no inferred compatibility
or silent fallback to older evidence.

Each case is passed, rejected, missing, or invalid. The collector
checks the exact declared identities, retained log digest/size,
successful receipt binding to diagnostics, normal completion,
registry requirements and selected probe section/scope/plan digest.
It checks evidence consistency, not independent media recomputation,
signature verification, environment equivalence or tamper-proof
provenance. Explicit cases may cover different modules and packages;
they are never treated as evidence for one interchangeable binary.
The report includes all case observations, digests, counts and the
manifest digest. Exit 0 means all explicitly required cases passed;
exit 2 means at least one rejected/missing/invalid case (report still
written); exit 1 indicates a manifest or output error. Existing
output files are not overwritten. runtime_qualified remains false:
this is not blanket platform, hosted, installed frontend or device
qualification. No implicit workflow gate.







For isolated real installer testing, snapshot the known old-owned tree and
the expected-new tree mapped to the installer's destination layout, and
snapshot the fixture destination before and after the actual installer
runs. Include an unrelated user-preset sentinel in the before tree.

    python3 scripts/verify_install_upgrade.py snapshot OLD_OWNED_TREE > old.json
    python3 scripts/verify_install_upgrade.py snapshot EXPECTED_NEW_TREE > new.json
    python3 scripts/verify_install_upgrade.py snapshot ISOLATED_DESTINATION > before.json
    # Execute the documented real installer on the matching OS into the fixture.
    python3 scripts/verify_install_upgrade.py snapshot ISOLATED_DESTINATION > after.json
    python3 scripts/verify_install_upgrade.py verify --before before.json --old-owned old.json --expected-new new.json --after after.json

For a rejected migration use `verify-rejected --before before.json --after after.json`
to confirm no file-byte changes. The validator is read-only and refuses
ambiguous ownership, unowned-path collisions, unexpected files, stale
owned files and changed/missing user files. It does not execute an installer,
verify empty directories/file modes, or cover deliberate relocation to a
backup outside the destination. Those need caller-specific assertions.
Do not point fixture snapshots at live user data or use them as deletion
instructions.

### Managed Linux package deployment (local, opt-in)

For trusted x86_64 packages for OBS 32.2.0 or 33.0.3, the shared
installer uses the existing audit engine, adjacent SHA256SUMS, payload
hash manifest and verified extractor. Use an **existing explicit**
plugin root, initially empty or containing a previous managed install.
The default command is a plan; it prepares and validates a candidate in
temporary space without changing the destination.

```sh
python3 scripts/install_package.py install --engine target/release/obs-ci \
  --archive /path/to/package.tar.gz --plugins-root /path/to/isolated/plugins \
  --module example --obs-version 32.2.0
# To apply only after stopping the destination OBS profile and other writers:
# append --apply --obs-stopped
```

A flat module binary in the selected root is a conflict, not a managed
installation. When the chosen OBS environment searches other existing
directories, pass each one as a repeatable `--check-plugin-root PATH`
argument (for example, an applicable system plugin directory or another
user plugin layout). The installer checks flat, OBS 32 legacy and OBS 33
modern binary paths and refuses conflicts with the exact path. Bundles
check both the primary and shared module. No files in those roots are
changed or removed. Aliases of the selected root are deduplicated; the
selected managed tree still uses the normal ownership checks.
Only explicitly supplied roots are checked, not every system or isolated
OBS profile. This is not automatic runtime discovery or a launch lock.

The first install records exact package-owned bytes in
`.obs-ci-owned.json`. Upgrades reject untracked existing installations,
modified/missing owned files, conflicting unowned paths, symlinks,
hardlinks, or a stale unowned module binary. No ownership is guessed.
An upgrade removes only previous manifest-owned files, copies current
unowned user files, validates every resulting file digest, then uses
Linux renameat2 exchange (no partial visible replacement). A fresh
install uses no-replace rename. Both require a trusted quiescent root
and writable same-filesystem parent; no fallback non-atomic swap.
A cooperating installer lock remains in the parent; the readable
process-map check rejects a mapped module, but cannot certify that
all processes are stopped or that no new writer will start.
A failed exchange may retain its candidate for diagnosis.

Successful upgrades retain the previous complete tree outside the OBS
plugin search directory. The printed JSON receipt identifies it. To
restore its owned files while preserving the *current* user presets:

```sh
python3 scripts/install_package.py rollback --backup /path/from/receipt \
  --plugins-root /path/to/isolated/plugins --module example \
  --obs-version 32.2.0 --apply --obs-stopped
```

Choose the OBS version matching the intended package/backup. A rollback
retains its own previous tree; neither command automatically deletes
backups or migrates unmanaged installs. Archive integrity does not prove
publisher authenticity. These commands do not stop/restart OBS, execute
package code, verify ABI, guarantee crash/power-loss durability or
support hostile concurrent filesystem writers. Do not use the live
profile unless the destination is deliberately selected and quiescent.
Run `python3 tests/test_install_package.py` after building the Rust CLI
(Linux only). The separate runtime verification is still required.

### Shared runtime bundles (local Linux pilot)

For an offline distribution containing a plugin package and a shared
runtime package, use the same managed installer for both:

```sh
python3 scripts/install_package.py install-bundle --engine target/release/obs-ci \
  --archive /path/to/plugin/package.tar.gz --module example \
  --shared-archive /path/to/runtime/package.tar.gz --shared-module synapse \
  --plugins-root /path/to/isolated/plugins --obs-version 32.2.0
# Append --apply --obs-stopped to apply to a deliberately stopped profile.
```

Each archive must be placed in its own directory with its own single-entry adjacent SHA256SUMS (multi-entry manifests are rejected by `obs-ci`). The shared archive owns a descriptor at
`data/shared-runtime.json`, for example
`{"schema":1,"module":"synapse","version":"1.0.0","abi":1}`.
The version is a numeric three-part release; the positive integer ABI
generation promises backwards compatibility across its releases. These
are trusted publisher declarations, not a substitute for ABI tests.

The bundled release is the minimum version required by the caller.
A verified managed copy of the same or newer release with matching ABI and
OBS layout is reused without rewriting files or making a backup. Older
compatible copies are upgraded using the existing byte-verified atomic
directory swap; user files and previous tree are retained. Equal release
with differing owned payloads, incompatible ABI/layout, unmanaged installs
and modified owned bytes fail closed. `ensure-shared` performs the same
decision for a runtime alone, using the ordinary install arguments.

The bundle command audits both packages and preflights both destinations
before publication. Both module locks are held in consistent order for
apply. The shared module is installed first; publication is atomic per
directory, not across both modules. If the primary fails after that step,
the compatible shared copy and any backup remain, and the error includes
the shared receipt. No automatic removal, downgrade or dependency ledger.
Explicit ordinary install/rollback remain operator tools; they do not
enforce shared-version policy. Only the selected plugin root is covered:
system/user duplicates, existing unmanaged Renderloom migration, native
installer wrappers and Windows/macOS still require separate qualification.

The Linux regression compiles native ELF fixture modules, packages them
with obs-ci, and exercises two separate plugin installs, inode-preserving
shared reuse, compatible upgrade, old-bundle reuse, ABI/release conflicts
and bad-package rejection. It does not load Synapse or establish actual
production ABI compatibility. No production caller is migrated yet.

### Synthetic qualification workflow

The manually dispatched **Qualify Rust CI fixture** workflow
(.github/workflows/qualify.yml) calls rust-fixture.yml at the same
repository revision. Every job checks out that run's commit. The planner builds the locked
Linux engine with Rust 1.93.1; selected Windows and macOS targets build
their own engine once each. Optional targets and obs-versions
inputs use the same validated matrix planner; default is all eight
platform/layout combinations.

Each leg compiles a tiny native Rust shared library exporting three
OBS-named symbols, packages it in the selected install layout, performs
verified handoff and native inspection, then uploads the archive, SHA-256
manifest and module receipt. The selected Linux leg also emits source
and cross-verifies its binary payload. A final Linux job downloads the
complete fixture artifact set, checks exact membership and independently
recomputes every receipt before uploading qualification.json.

Local reproduction (Linux example):

    cargo build --release --locked
    matrix=$(python3 scripts/qualify.py plan --targets linux-x86_64)
    work=$(mktemp -d)
    python3 scripts/qualify.py build --work "$work/downloads" --target linux-x86_64 --obs-version 32.2.0 --emit-source
    python3 scripts/qualify.py build --work "$work/downloads" --target linux-x86_64 --obs-version 33.0.3
    python3 scripts/qualify.py collect --downloads "$work/downloads" --matrix-json "$matrix" --output "$work/qualification.json"

This is a synthetic fixture only: no OBS SDK, plugin registration,
runtime module loading, ABI validation, external caller qualification or
release publication. The fixture remains separate from the production build.yml.
The engine is transferred through same-run GitHub artifacts named by
the checkout SHA and platform. Each consumer validates exact bundle contents,
revision, host target, Cargo.lock digest, Rust toolchain version, size and
SHA-256 before restoring executable permissions and invoking it. The
collector reuses the Linux engine without installing Rust. Full qualification
therefore compiles four engines instead of ten; Linux-only qualification
compiles one instead of four. These are planned build counts, not measured
speedups. Linux uses the Ubuntu 24.04 engine on 26.04 as well, pending hosted
confirmation. The receipt checks integrity and identity within the trusted
same-run build; it is not a signature or independent provenance attestation.
For a clean retry, start a fresh dispatch rather than re-uploading existing
immutable artifacts. No release distribution or external caller integration.

### Pinned Linux SDK recipes and source cache

    ./target/release/obs-ci sdk-plan --obs-version 32.2.0 --recipe streaming-minimal
    ./target/release/obs-ci sdk-fetch --cache "$HOME/.cache/obs-ci/sources" --obs-version 32.2.0 --recipe streaming-minimal
    ./target/release/obs-ci sdk-verify-source --obs-version 32.2.0 --recipe legacy-core /path/to/obs-studio-32.2.0.tar.gz

The catalog preserves the observed Linux build contracts:

| Recipe | Pinned OBS versions | Original caller evidence |
| --- | --- | --- |
| streaming-minimal | 32.2.0, 33.0.3 | Streaming Media prepare-obs32-sdk.sh and obs-sdk-pins.json |
| legacy-core | 32.2.0, 33.0.1 | Framerot/UI Augment SDK scripts; HyperShader OBS33 compatibility script |

The versioned source of matrix rows, package layouts, source archive
pins, native dependency dates and supported Linux recipe pairs is
`scripts/obs-catalog.json`. Rust embeds this file; the workflow planner,
legacy native pin file and Linux shell bootstrap/driver retain compatible
generated projections so callers pinned to older engines do not need
a new catalog loader. Update the catalog and run:

    python3 scripts/sync_catalog.py --write
    python3 scripts/sync_catalog.py

The read-only check runs in the workflow contract tests and reports drift;
regeneration is explicit. Other fixture-specific policies and existing
Python layout rules are not yet fully consolidated. OBS 33.0.1 remains a
Linux SDK recipe only, not an additional production matrix row.
The production source artifact remains tied to Linux OBS 32.2.0;
the local fixture planner's existing source selection is unchanged.

Inspect the embedded catalog or negotiate versioned CLI capabilities:

    obs-ci catalog
    obs-ci capabilities
    obs-ci capabilities --require catalog-v1,sdk-fingerprint-diff-v1

Catalog and capability output schema version is 1. A missing/duplicate
required capability fails without emitting a successful JSON report.
All existing SDK recipe digests and receipt shapes are unchanged.


The streaming recipe explicitly disables scripting and browser; the
legacy recipe does not override those options. Both specify the original
core build targets and Development/Runtime install components. Unsupported
version/recipe pairs are rejected. A canonical recipe hash distinguishes
build configurations even when they share identical source bytes.

Source downloads require curl and use HTTPS with checksum verification
before no-clobber cache publication. Cache entries are keyed by upstream
SHA-256, independently of the recipe. Existing entries are rehashed on
every hit; invalid entries fail closed without automatic deletion or
replacement. Use a trusted, user-controlled cache directory. A source
cache hit is not a compiled SDK cache hit. Built SDK caching requires a
separate host/compiler/dependency fingerprint and install-tree verification.

All three source pins were verified by fetching the actual upstream
archives. The catalog and source-cache commands do not execute CMake or migrate
callers; explicit sdk-prepare below performs the native build.

### Linux SDK execution and verified workspace reuse

    ./target/release/obs-ci sdk-fingerprint --obs-version 32.2.0 --recipe legacy-core --work /path/to/new-work
    ./target/release/obs-ci sdk-prepare --obs-version 32.2.0 --recipe legacy-core --cache /path/to/source-cache --work /path/to/new-work
    ./target/release/obs-ci sdk-verify-installed --obs-version 32.2.0 --recipe legacy-core --work /path/to/new-work
    ./target/release/obs-ci sdk-fingerprint-diff before.json after.json

Compare saved schema-1 fingerprint JSON (including the
`OBS_CI_SDK_FINGERPRINT` JSON records printed during cache preparation)
with the read-only diff command. It reports equality, both cache keys
and changed field names, including individual tools. Input records
must have matching internally computed digests; this is consistency
checking, not authentication. The comparison succeeds even when
fingerprints differ; invalid records fail. The Linux driver reports
the same diagnostic before refusing a changed preparation environment,
and installed SDK verification names mismatched fields before scanning
the installed tree. No change to the existing fingerprint or cache-key
algorithm. Equal fingerprints alone do not prove a cache hit: the outer
key also includes the engine revision and optional generation, and
restored contents still require full receipt verification.

For research into dependency-scoped fingerprints, inspect a trusted,
completed CMake/Ninja build without running another build:

    python3 scripts/sdk_dependencies.py /path/to/work/obs-build > sdk-dependencies.json

This Linux-only diagnostic records external paths from Ninja's compiler
dependency log and absolute CMake FILEPATH cache entries, their resolved
paths, current SHA-256 hashes and observation sources. Source/build-local
paths are counted separately; missing, unreadable, oversized and
non-regular external paths are reported rather than silently hashed.
The inventory digest covers the external file records. Ninja VALID/STALE
counts describe the stored dependency records, not proof of current
compilation freshness. The collector is read-only on normal trusted,
quiescent build directories and never executes build targets.

The report explicitly declares `cache_authoritative: false`. It is not
an exhaustive build dependency closure or historical byte attestation:
CMake discovery directories, failed lookups, linker inputs absent from
the cache, compiler subprocesses and implicit runtime dependencies may
be missing. It must not replace the full package database fingerprint.
Fresh pinned SDK observation still requires a successful SDK build.

Map a saved inventory to current installed Debian package file lists:

    python3 scripts/sdk_dependency_packages.py sdk-dependencies.json > sdk-packages.json

The tool validates the inventory digest, matches literal original and
resolved path names (including verified merged-/usr aliases), preserves
multiarch identities and multiple owners, and records installed package
versions, unattributed files and missing package lists. It checks that the
dpkg status digest is unchanged during attribution. This is current file-list
membership, not verified package provenance, and does not establish what
bytes were consumed at build time.

For a deeper investigation, collect per-PID logs of a trusted fresh SDK
build, outside the install receipt, using strace:

    strace -ff -qq -yy -s 4096 -e trace=open,openat,openat2,execve,execveat -o /path/to/logs/trace obs-ci sdk-prepare --obs-version 32.2.0 --recipe legacy-core --cache /path/to/cache --work /path/to/new-work
    python3 scripts/sdk_dependency_trace.py /path/to/logs --exclude-root /path/to/scratch > sdk-trace.json
    python3 scripts/sdk_dependency_packages.py sdk-trace.json > sdk-trace-packages.json

Create the log directory first; keep the cache and workspace under the
explicit scratch root. The parser records currently regular external files
from successful opens with absolute returned descriptor paths and successful
absolute execve paths. Scratch files, pseudo-filesystems, unresolved paths,
and non-regular files are counted separately. Relative or escaped exec
paths, execveat, failed lookups and unsupported trace syntax are not inferred.
An open can be a discovery candidate or output rather than a consumed input;
the full process tree includes preparation overhead. Reports are limited
observations, never authoritative cache keys. Keep raw trace logs private
as they may contain local paths and command arguments.

Add `--roles` to the trace collector for an experimental breakdown of
successful opens by explicitly observed executable role and access mode,
plus absolute ENOENT/ENOTDIR open candidates. A successful relative or
unsupported exec resets the role to unknown; no parent-process identity
is inferred. Relative or unsupported failed-open operands are counted
but not resolved. Role labels are executable-name heuristics, not proof
that a particular file was consumed or that a CMake process only performed
discovery. Negative candidates describe a historical lookup, not a
current existence check; stat/access and directory enumeration are not
covered. The default inventory format is unchanged. Role reports are
still diagnostic only. A real compiler regression demonstrates that
adding a formerly absent higher-priority header changes the compiled
program even while the previously selected header remains byte-identical.





The parent of --work must exist. A fresh preparation checks at least
8 GiB available before fetching source or creating its workspace, verifies
the pinned source again, extracts it, configures with CMake/Ninja and
system GCC/G++, builds the two original targets and installs Development
and Runtime at the final absolute SDK prefix. The build uses a restricted
environment (system PATH, isolated HOME/TMPDIR, no user CMake package
registry); diagnostics are retained in sdk-build.log.

The conservative environment fingerprint includes the recipe, absolute
workspace path, OS release and dpkg status hashes and ten resolved system
tool paths/content hashes. SDK-RECEIPT.json records this fingerprint and
the entire installed tree (file content, type, mode, confined relative
symlinks), required CMake configs and OBS version marker. A repeated
prepare verifies the complete receipt rather than compiling again.
Incomplete or modified workspaces fail closed; choose a fresh path for
a new build. No automatic repair, deletion, cross-prefix relocation or
cross-host sharing of compiled SDKs. Use trusted, isolated workspace and
cache paths; this is an integrity receipt, not a signed attestation or
complete ABI fingerprint (unmanaged headers/libraries are not hashed).

The configure/build/install and receipt reuse path was initially exercised
on a native CMake fixture and subsequently with a full local pinned OBS
32.2.0 SDK build on alternate storage. Its dependency observation and
installed-tree receipt were recorded. Later package-database drift correctly
invalidated reuse; subsequent explicit SDK/runtime tests do not restore
cache qualification. New hosted SDK-cache integration and broader native
qualification remain separate work.

### Verification without distribution

Set `upload-artifacts: false` to keep all build, test, archive and checksum gates while disabling package and optional CTest evidence uploads. This is useful for license-sensitive or source-only qualification. Existing pins and default upload behavior are unchanged.

### Full native caller packages

A caller using the Linux shell hook can dispatch Windows/macOS to
`python scripts/native_caller.py <caller-root>` instead. This uses the
same pinned native OBS source/dependency recipe qualified by EmuLens
and Unscene. Project-specific `.github/scripts/ci-native.py` supplies
configure options and validates the installed assets before packaging.
The shared Rust writer and native inspector verify the resulting
version-specific ZIP. Native compile/package qualification is distinct
from the caller's required Linux runtime suite. No disabled production
feature or native runtime pass is implied.

For callers that explicitly configure and build native tests, set
`native-minimum-tests: N` (positive integer) alongside an updated
pinned engine and caller driver. The default is zero (compile/package
only). The selected matrix must contain at least one Windows/macOS
leg; Linux keeps its existing caller-owned minimum and test hooks.
The shared native adapter runs CTest after compilation, before
installation, for RelWithDebInfo. Callers still own enabling meaningful
tests and declaring display requirements. The native adapter now owns
SDK/Qt runtime search paths. Set `GRAPHICS_TESTS = True` in the caller
hook to build the pinned D3D11 or OpenGL renderer and pass canonical
`OBS_CI_TEST_GRAPHICS_MODULE` and slash-terminated `OBS_CI_TEST_CORE_DATA`
to the test process. The test must use these paths with real libobs;
missing renderer or effect data fails before tests. This requires a
positive native CTest minimum. `stage_standard_install` can preserve
standard CMake install layouts while checking declared notice and asset
bytes, without duplicating native packaging mechanics.
No caller features or SDK components are silently changed.

For ordinary Linux CMake callers, dispatch to
`python scripts/standard_linux.py <caller-root>` with the same native
requirements hook. The shared adapter provisions the pinned SDK, builds,
runs named CTests, checks exact staged payloads, verifies dynamic library
resolution and OBS exports, and uses the Rust engine for archive writing
and readback. Set `FLAT_LINUX_LEGACY = True` only for an existing flat
OBS32 Linux archive contract; the shared standard stage helper takes the
matching `flat_linux_legacy` argument. The legacy flat archive uses the
staged ELF dependency/export checks and Rust archive readback, not the
module-directory archive inspector. Modern archives also use that
inspector. `SOURCE_PACKAGE = True` emits a tracked-HEAD source archive on
Linux OBS32 and cross-verifies its payload manifest against the binary.
`OBS_CI_LOCAL_SDK` is a local-only explicit SDK override, not a hosted
qualification or cache. Specialized Linux callers can declare `LINUX_BUILD_CONFIG = "RelWithDebInfo"`,
a `linux_test(root, work, build, binary, prefix, env, minimum, config)`
post-stage test gate and a `source_export(root, archive, public_name)`
source-selection hook. The engine still owns the pinned SDK, build/install,
archive readback, dependency/export inspection and source/binary cross-audit.
The post-stage gate must raise on failure and preserve caller-specific test
floors and evidence; it runs with the pinned SDK and isolated profile.
Without a specialized test gate the unchanged pre-stage CTest path is used.
Do not replace a specialized test with a generic count-only assertion. For callers with installed-package
functional probes, `verify_archive(root, work, build, archive, version, env)`
runs after archive readback/inspection and before source export.
For enclosed Linux packages, that hook can call the shared
`standard_linux.extract_archive_for_runtime(work, archive, MODULE, version)`
to obtain the actual extracted module and data paths. It reuses the Rust
archive inspector, runtime extractor and exact staged-file digest checker;
missing, extra or changed files reject and a failed extraction is removed.
The destination must be fresh. It does not support the legacy flat OBS32
layout, run a plugin or certify graphics behavior. The hook still owns
its functional probes, environment, timeouts and assertions; use the
returned paths rather than the build-tree module.
 The shared
CTest runner supports an explicit per-case timeout; `qt_report.py` checks
actual named Qt Test functions when a single CTest hides a larger Qt suite.
Both gates fail on missing, duplicate, failed or skipped required cases.

For staged-module runtime tests, `native_ctest.run` also accepts exact
`required` test names, `select_required=True` to select only those named
cases, and an explicit subprocess environment. It rejects missing, disabled,
failed, duplicate or skipped cases and records the observed inventory and
JUnit bytes. `native_sdk.library_environment` supplies pinned runtime search
paths with an optional isolated profile, without requiring a Qt GUI backend.
This supports starter-generated module-load tests after staging as well as
ordinary native CTest suites; caller-specific module/data paths remain local.

The standalone runner can also be used with a configured and built
CMake test tree:

    python scripts/native_ctest.py run --build /path/to/build --output /path/to/new-evidence --config RelWithDebInfo --minimum-tests 2
    python scripts/native_ctest.py verify --build /path/to/build --output /path/to/new-evidence --config RelWithDebInfo --minimum-tests 2

For callers with a checked-in exact test inventory, check the configured tree
before compilation or test execution (after CMake configure):

    python scripts/native_ctest.py preflight --build /path/to/build --config RelWithDebInfo --minimum-tests 2 --required-file tests/ci-test-inventory.txt --extra-test platform-only-case

The required file contains one unique test name per line. Repeat
`--extra-test` for platform-specific required cases, or omit it for a
complete inventory file. Both missing and unexpected registrations are
reported by name; no test executes and no passing-test receipt is created.
The same options work with `run` and `verify` to enforce the full exact
inventory before execution and on receipt re-verification. Python callers can
use `preflight(build, config, minimum, required, env=env)` immediately after
configure and `run(..., required=required, exact_required=True)` later.
Caller hooks can declare `test_inventory(root, target, version)` returning
the complete expected names for that target and OBS version. Both shared
native drivers invoke the preflight after configure and before compiling
the plugin. Existing callers without the hook are unchanged; caller-owned
execution and final evidence gates remain mandatory.

This is opt-in, and does not change existing subset or selected-case
contracts. CMake configuration must already be available, and platform
extras must reflect the caller's actual configuration; this does not prove
compilation or test success.

The selected configuration must match the single-config build cache
or exist in the multi-config list. All discovered named tests must
appear exactly once with successful run status in the CTest JUnit
report, meeting the explicit floor. Missing, skipped, failed,
duplicate or incomplete results fail closed. A fresh output directory
contains inventory.json, ctest.xml and, only on successful execution,
CTEST.json recording the names, configuration, floor and file hashes.
The workflow re-verifies that evidence before package handoff and
uploads it as a separate attempt-specific obs-ci-ctest artifact if
upload-artifacts is enabled. Old engine pins or custom callers that
do not produce the required evidence fail when the option is enabled.
Raw reports may include test output, command arguments and local paths;
review their disclosure before enabling upload. The receipt is trusted
build observation, not a signature, package-byte binding, independent
hosted attestation or full OBS runtime qualification. The existing
static collector still does not claim test execution verification.


### Opt-in Linux build evidence (local caller)

Set `OBS_CI_BUILD_RECEIPT=true` when invoking the shared
`scripts/run-linux-caller.sh` with a fresh build directory. This produces
`caller-work/build-inputs.json` and `caller-work/build-receipt.json` under
RUNNER_TEMP, separately from the normal verified package and SHA256SUMS.
The build input snapshot hashes Git index identity and actual tracked
working-tree bytes, observed SDK tree (including internal links), and
engine source identity/executable. The final gate refuses changed observed
inputs, incompatible SDK version or CMake source/SDK selection, missing
or failed/skipped/duplicate named CTests, and invalid archive checksums or
native metadata. The receipt records CMake cache/compile-command hashes,
selected tool executable hashes, JUnit digest and names, and package receipt.
A local SDK's declared source pin and any observed prior SDK receipt
are not equivalent to verification by the current shared SDK preparer.

This is evidence from a trusted local build, not a signed attestation or
a hermetic/reproducible build guarantee. Ignored/untracked source inputs
and external system dependencies are not fully captured. Submodules,
unmerged indexes, externally linked SDK files and existing-build reuse
are intentionally unsupported in this opt-in mode. The receipt hashes
rather than exports source contents, raw CMake cache or CTest logs.
Hosted upload/attestation integration is not enabled; normal package
and collector contracts are unchanged.

### Specialist Streaming Media Source idle probe

`fixtures/streaming-idle-probe.c` is a caller-specific manual pilot
for the retained OBS 32.2.0 Streaming Media Source package, not a
generic runtime certification. Compile against matching OBS headers
and explicitly link the package-managed libobs. Supply the seven
positional arguments: disposable module-config directory, libobs
data directory, absolute OpenGL library, absolute obs-ffmpeg module
(or "-" for the missing-dependency control), its data directory,
audited caller module binary and its data directory. Use a fresh
temporary HOME, XDG directories and TMPDIR, explicit LD_LIBRARY_PATH,
unset inherited preload/plugin overrides and use bounded isolated
Xvfb execution with LIBGL_ALWAYS_SOFTWARE=1. For example:

    cc -Wall -Wextra -Werror -Wno-deprecated-declarations -I"$SDK/include/obs" fixtures/streaming-idle-probe.c "$LIBOBS" -o "$WORK/probe"
    timeout -k 2 15 xvfb-run -a "$WORK/probe" "$CONFIG" "$OBS_DATA" "$OPENGL" "$FFMPEG" "$FFMPEG_DATA" "$CALLER" "$CALLER_DATA"

The legacy obs_add_data_path API is deprecated but available on the
tested version. Verify archive payload hashes and explicit dependency
identity before execution. Require both PROBE_PASS lines and
PROBE_SHUTDOWN_COMPLETE with exit zero; the missing-dependency control
must fail before caller creation. No URL is submitted. This is not a
sandbox or playback test; FFmpeg initialization can probe hardware.
The earlier full network-syscall trace timed out; narrower tracing
and untraced repetitions passed. No claim of stress qualification.

### Specialist local FFmpeg decoder probe

The separate `fixtures/ffmpeg-local-decoder-probe.c` exercises the
actual OBS 32.2.0 ffmpeg_source directly, not the Streaming Media
Source URL resolver. Generate a deterministic two-second fixture in
a new temporary working directory:

```sh
python3 - "$WORK" <<'PY'
import pathlib, sys, struct
p = pathlib.Path(sys.argv[1])
(p/"video.yuv").write_bytes(
    ((bytes([64])*32+bytes([192])*32)*64+bytes([128])*2048)*60)
(p/"audio.pcm").write_bytes(struct.pack("<hh",8192,-4096)*96000)
PY
ffmpeg -v error -f rawvideo -pixel_format yuv420p -video_size 64x64 -framerate 30 -i "$WORK/video.yuv" -f s16le -ar 48000 -ac 2 -i "$WORK/audio.pcm" -c:v ffv1 -c:a pcm_s16le -threads 1 "$WORK/media.mkv"
cc -Wall -Wextra -Werror -Wno-deprecated-declarations -I"$SDK/include/obs" fixtures/ffmpeg-local-decoder-probe.c "$LIBOBS" -o "$WORK/decoder"
timeout -k 2 15 xvfb-run -a "$WORK/decoder" "$CONFIG" "$OBS_DATA" "$OPENGL" "$FFMPEG" "$FFMPEG_DATA" "$WORK/media.mkv" 64
```

Use the same isolated environment and explicit matching library
paths as the idle probe. Require exit zero and DECODER_PROBE_PASS.
The last argument is the expected left-half luma; 63 instead of 64
is the negative control and must exit nonzero. The probe verifies
all observed I420 plane values, at least 45 distinct increasing
frame timestamps, exactly 96000 stereo audio frames within 1e-5
absolute sample tolerance, playing/ended states, 2000 ms duration,
weak-reference expiry and clean shutdown. Polling the current
async frame is not exhaustive frame delivery: 59/60 frames were
observed per tested run. No physical output, network streaming,
caller audio forwarding, hardware decoding or timing qualification.

### Specialist cached-media wrapper playback probe

The Linux-only manual `fixtures/streaming-cached-media-probe.cpp`
exercises the retained Streaming Media Source OBS32 package using
its existing TikTok temporary-MP4 route. No production source or
provider validation is changed. The deliberately fake extractor
`fixtures/streaming-cached-extractor.py` is copied only into a fresh
private test PATH, never installed or shipped in plugin packages.
It emits synthetic provider metadata and copies a generated local
MP4. It is not yt-dlp or proof of provider/network compatibility.

Use the same isolated environment and explicitly matching system
OBS32.2.0 libobs/OpenGL/obs-ffmpeg paths as the idle probe. Verify
the retained archive and caller module payload, then create a new
WORK directory (tmpfs with at least 128 MiB free for the caller's
download disk-space policy). Generate and run the fixture:

```sh
mkdir -p "$WORK/bin" "$WORK/tmp"
python3 - "$WORK" <<'PY'
import pathlib,sys
p=pathlib.Path(sys.argv[1])
(p/"video.yuv").write_bytes(
    ((bytes([64])*32+bytes([192])*32)*64+bytes([128])*2048)*120)
PY
ffmpeg -v error -f rawvideo -pixel_format yuv420p -video_size 64x64 -framerate 30 -i "$WORK/video.yuv" -f lavfi -i 'aevalsrc=0.25*sin(2*PI*1000*t)|0.125*sin(2*PI*1000*t):s=48000:d=4' -t 4 -c:v libx264 -preset ultrafast -crf 0 -pix_fmt yuv420p -c:a aac -b:a 192k -threads 1 "$WORK/clip.mp4"
cp fixtures/streaming-cached-extractor.py "$WORK/bin/yt-dlp"
printf '#!/bin/sh\nexit 99\n' >"$WORK/bin/deno"
chmod +x "$WORK/bin/yt-dlp" "$WORK/bin/deno"
g++ -std=c++17 -Wall -Wextra -Werror -Wno-deprecated-declarations -I"$SDK/include/obs" $(pkg-config --cflags Qt6Core) fixtures/streaming-cached-media-probe.cpp "$LIBOBS" $(pkg-config --libs Qt6Core) -o "$WORK/wrapper"
for mode in positive bad-host bad-size; do
  PATH="$WORK/bin:/usr/bin:/bin" TMPDIR="$WORK/tmp" PROBE_MODE="$mode" timeout -k 2 18 xvfb-run -a "$WORK/wrapper" "$CONFIG" "$OBS_DATA" "$OPENGL" "$FFMPEG" "$FFMPEG_DATA" "$CALLER" "$CALLER_DATA" "$mode"
done
```

Require WRAPPER_PROBE_PASS and exit zero for all three assertions:
positive plays/ends with 3900–4100 ms duration, at least 100 rendered
frames matching the entire 64x64 luma pattern within four levels,
at least 180000 stereo frames in accepted RMS blocks (left
0.12–0.23, right 0.05–0.12, ratio 1.7–2.3), no nonfinite audio,
at most four unmatched audio blocks and weak-reference expiry.
Negative modes require expected caller error with no observed
playing state or matching media. Extractor call counts must be
2/1/2 respectively and no obs-tiktok-* directories may remain.
Run with an explicitly disposable profile and no actual provider
extractor in the selected fixture PATH. The GPU conversion flag is
required for the I420 output readback; software GL remains enforced.
This is narrow rendered-luma and block-RMS evidence, not exhaustive
pixel/color/audio waveform or A/V synchronization qualification.
It covers the combined Streaming Media input, not the dedicated
Streaming Audio provider path. The fixture does not perform
network I/O; the native process is not a sandbox.

#### Cached-media controls

For the additional controls mode, generate the eight-second fixture
instead of the four-second fixture above:

```sh
python3 - "$WORK" <<'PY'
import pathlib,sys
p=pathlib.Path(sys.argv[1])
a=(bytes([64])*32+bytes([192])*32)*64+bytes([128])*2048
b=(bytes([192])*32+bytes([64])*32)*64+bytes([128])*2048
(p/"video.yuv").write_bytes(a*120+b*120)
PY
ffmpeg -v error -f rawvideo -pixel_format yuv420p -video_size 64x64 -framerate 30 -i "$WORK/video.yuv" -f lavfi -i 'aevalsrc=0.25*sin(2*PI*1000*t)|0.125*sin(2*PI*1000*t):s=48000:d=8' -t 8 -c:v libx264 -preset ultrafast -crf 0 -g 30 -pix_fmt yuv420p -c:a aac -b:a 192k -threads 1 "$WORK/clip.mp4"
PATH="$WORK/bin:/usr/bin:/bin" TMPDIR="$WORK/tmp" PROBE_MODE=controls timeout -k 2 22 xvfb-run -a "$WORK/wrapper" "$CONFIG" "$OBS_DATA" "$OPENGL" "$FFMPEG" "$FFMPEG_DATA" "$CALLER" "$CALLER_DATA" controls
```

Require exit zero, WRAPPER_PROBE_PASS, four extractor calls per run
and no remaining obs-tiktok-* temporary directories. This checks
playing with initial pixels/audio, paused position within 120ms and
at most one captured unmuted audio block over 500ms after settling,
resumed clock/audio, forward seek to 5500ms with position within
5400–6800ms plus reversed luma pattern and new audio, restart with
initial pattern/audio and position 200–1799ms, and stopped state
with no additional captured unmuted audio blocks after settling.
For the negative control, use a valid eight-second clip with the
original pattern for all 240 frames; the seek assertion must fail
even if the reported clock advances. These are bounded observations
of one synthetic media item, not exhaustive timing, waveform or
network recovery qualification.

### Baseline-to-candidate registry regression gate

For explicitly trusted packages, run the existing isolated runtime smoke
tool separately on a known-good baseline and candidate. Use registry-only
probes with identical required typed IDs, OBS version, libobs digest,
audit engine digest and dependency directories. Record each expected
identity (the same case fields as runtime_collect's manifest) independently
of the evidence being checked. The canary manifest has schema 1 and two
named case objects, baseline and candidate, rather than a cases array.
Place both evidence directories under the same evidence root.

    python3 scripts/runtime_canary.py --manifest canary-manifest.json --evidence EVIDENCE_ROOT --output NEW_CANARY_REPORT.json

The read-only gate reuses runtime_collect validation of diagnostic, log
and runtime receipt identities. It also requires internally consistent
complete registry snapshots and source capability metadata, and matching
pre-module registry snapshots. A candidate may add registrations but
must preserve every baseline registration across all seven categories
and each retained source's numeric output flags exactly. Missing, failed,
or invalid evidence cannot pass. An intentional API or capability change
requires separately reviewing a new baseline; no bypass or automatic
baseline promotion. Exit 0 means this narrow comparison passed; exit 2
means failed comparison; exit 1 means invalid invocation/manifest or
I/O failure. Reports never mark runtime_qualified true.

This does not run either package itself, authenticate evidence producers,
compare dependency file contents, test actual rendering/audio, validate
frontend state, automatically apply updates or perform rollback. It is
a gate for explicitly selected trusted evidence, not a security sandbox.
The ordinary CI suite runs the comparator's boundary regression;
the optional real registration-loss test uses OBS_CI_REGISTRY_SDK and
the built debug engine:

    OBS_CI_REGISTRY_SDK=/path/to/sdk python3 tests/test_runtime_canary.py

## Draft release promotion (source-backed native caller packages)

Use the opt-in `release-draft.yml` reusable workflow from a manually dispatched
caller workflow on main, or `scripts/release_draft.py` locally with an authenticated
GitHub CLI and trusted locally compiled audit engine. Pin the reusable release
workflow and its release-engine-revision to the same immutable shared CI commit.
The initial contract supports literal three-part CMake project versions or the OBS template buildspec.json version, the
full eight-leg native caller matrix, retry-safe artifacts, and verified
corresponding source payloads. Partial matrices, failed runs, PR runs, changed
versions and existing tags/releases are rejected. It is not a universal
installer publisher or a substitute for per-project redistribution review.

Inputs identify the exact successful main-push run ID, latest attempt, caller
revision, original build pin, module and version. Select ci.yml (default), obs33-compatibility.yml or shared-ci.yml with the build-workflow input; the exact recorded workflow path must match. The original caller workflow
and literal flat Linux legacy layout declaration are inspected at that SHA;
caller scripts and downloaded binaries are never executed. The promotion
rechecks the eight package-producing jobs, retrieves exact artifact IDs, verifies
GitHub wrapper SHA256 and inner archive manifests, independently inspects native
module metadata and audits the corresponding source payload. It retains the
original archive bytes under versioned filenames and emits SHA256SUMS.txt and
qualification.json. This is static package evidence, not runtime or ABI proof.

Without `--create-draft`, the CLI stages review files only. The explicit
`--license-reviewed --create-draft` combination requires operator review of
distribution rights and creates only a draft pre-release with the exact
qualified commit as its target. No tag or existing draft is overwritten; no
automatic publication, nightly release or stable promotion is implemented.
Review draft assets, installation instructions and runtime limitations before
publishing manually. A failed upload can leave a partial draft requiring review;
do not blindly rerun or overwrite it.

For a no-mutation hosted preview, use the separately permissioned
`release-audit.yml` reusable workflow with the same run/revision/version
inputs (no redistribution declaration). It downloads and re-audits the
same candidate, stages local runner files, and uploads only the audit
receipt, checksum manifests and draft notes as Actions evidence. It has
no contents-write permission and does not create tags or releases.

Release promotion accepts main or master only, and the selected branch must match the actual repository default branch.
