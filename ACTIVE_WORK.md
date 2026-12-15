# Development and qualification history

For the current summary see [Qualification status](docs/QUALIFICATION.md).
The entries below retain historical checkpoints; their older next steps and
pending statements are not current status unless repeated at the end.

## Original checkpoint

Desktop audit identified original OBS-template workflows, pinned SDK
verification workflows, and specialist codec/inference pipelines. Several
local checkouts are alternate release or older development copies; avoid
migrating duplicates. Streaming Media merged baseline 2fbb807 passed all
eight hosted jobs but run 45554656640 uploaded zero artifacts.

First pilot: one reusable workflow with a consistent eight-job matrix,
archive names, checksum handoff and 14-day test artifacts. Red/green
contract tests passed; an actual older verified Linux archive passed the
handoff after name normalization. Streaming Media uses a temporary local
copy and its existing verified native drivers. No hosted run yet.

Next: publish shared workflow when authorized, run the Streaming Media
pilot on GitHub, confirm eight downloadable archives, exact payloads and
SHA-256 files; switch the caller to the shared immutable commit. Then
generalize SDK preparation, native verifier and package policies from
actual Timeline, Framerot, emuLens, HyperShader and other active repos.
Do not remove specialized CI until replacement passes. No releases.

## Published pilot

Owner authorized publication and qualification. Public repository created
at https://github.com/myrqyry/obs-plugin-ci, main db6c0a2. Streaming Media
branch ci/shared-plugin-build 367c131 calls the exact published workflow
commit; duplicate local workflow removed. Hosted run 45558327793 started
all eight jobs. Verify completed jobs and download every artifact, check
names, exact contents, and SHA256SUMS before merging or migrating callers.

Next candidate: ~/loam/framerot-release (clean, tracks myrqyry/framerot).
Its existing Linux CI has 18 native/codec/GPU tests and publishes binary
and source archives plus two checksum manifests. It installs both OBS
Development and Runtime components and builds libobs-opengl; retain this
GPU test environment and source-distribution artifact. Separate Windows
and macOS codec qualification tests do not yet build/install full plugins.
Do not replace them with an unqualified eight-job plugin matrix. Extend
shared contract to accommodate independently qualified platform subsets
and supplemental artifacts without weakening exact payload verification.
HyperShader and Timeline local checkouts have unpublished commits; do
not sweep those into a CI migration. emuLens-release is clean but uses
template packaging with plugin-specific GPU tests and resources.

## Public package naming

Owner requests streaming-media-source instead of obs-streaming-media for
public names. Run 45558327793 completed all eight jobs and returned eight
artifacts via the Actions API. Added optional package-name input, preserving
module name and verified binary contents; verified archive is renamed and
checksum manifest rewritten after the original integrity gate. Contract
regressions 4/4 passed. Next caller revision pins this change; old run
artifacts retain their existing names. Hosted naming qualification pending.

## Qualified artifact handoff (2026-11-25)

Streaming Media branch ci/shared-plugin-build, commit 875f6b1, hosted run
45566510651 completed all eight jobs successfully. Downloaded all eight
artifacts to its ignored build/ci-artifact-audit.EdpbBG directory. Every
outer artifact has the streaming-media-source public name, exactly one
matching inner archive and SHA256SUMS. All eight SHA-256 digests matched.
All ZIPs passed integrity tests. Inspected archive contents: three files
per Linux/Windows archive (module and two license files), five per macOS
bundle (module, two licenses, Info.plist and ad-hoc signature resources).
OBS32 Linux/Windows legacy and OBS33 modern layout confirmed. No actual
cross-platform runtime install or playback claimed. Public naming and
shared artifact contract are qualified; no merge performed.

Next caller remains Framerot, from clean framerot-release. emuLens-release
and obs-retro-effects are also clean. HyperShader has 12 unpublished
commits, Timeline one, Aftermarket checkout 19 and a modified source
file; isolate future CI work from those changes. No other caller adopted
the shared workflow yet.

## Framerot migration slice

Extended shared build.yml with a validated full/linux-obs32 matrix selector,
caller-owned verifier driver, and separately verified optional source archive.
Preserves the native default driver's eight target/version combinations.
Six contract tests pass (including actual plan-step execution, invalid inputs,
checksum handoff and missing/corrupt source artifacts). Framerot's existing
pinned SDK, 18 tests, install payload and source checks remain caller-owned.
Hosted qualification of this new workflow revision is pending.

Framerot caller pushed at 1dbe750 on ci/shared-plugin-build, pins shared
afeed7458c9fa5da341cc464042fa0f878ecf33c. Existing SDK/GPU/codec build
script unchanged. All five Framerot infrastructure tests passed (one
archive adapter, three CTest receipt, one README link test); six shared
contract tests passed. Downloaded previous successful run 45418891803
to /tmp/framerot-shared-ci-audit.bFTm1h; actual old archive bytes passed
both new shared gates, and all seven binary payload file digests matched.
The new hosted run must complete the real build and all 18 native tests;
verify both uploaded archives and receipts before merging. Codec-only
Windows/macOS qualification workflow unchanged. No other plugin migrated.

## Framerot hosted qualification (2026-11-25)

Run 45577168933 at caller 1dbe750, shared afeed74, succeeded on
Linux x86_64 / OBS 32.2.0 with all 18 native tests passing. Downloaded
both artifacts to /tmp/framerot-hosted-audit.odZZKx: exact outer/inner
file sets, matching SHA256SUMS, all seven installed-file digests match
PAYLOAD-SHA256SUMS, and the source tar contains all 63 tracked file
paths and no extras. No Windows/macOS full plugin qualification or
runtime OBS installation claimed. No merge performed.

## Shared contract hardening

External architecture audit identified late input validation and weak payload
manifest path validation. Reproduced 16 failing regression subcases, moved
existing identifier/test-floor validation to plan without altering accepted
inputs, and reject unsafe or duplicate payload paths. Seven contract tests
pass; the new source gate accepts the actual hosted Framerot artifact.
New revision is local-only and requires hosted qualification before callers
update pins. Next: common archive structural validation against real pilot
archives, cross-platform case-only rename handling, self-testing CI, then
shared SDK provisioning and caching. Preserve caller-specific verifiers.

## Binary archive gate and case-only renames

Added independent binary archive structure and checksum validation before
public rename/upload. Reject empty payloads, malformed/truncated containers,
unsafe paths, links/special members, duplicate and case-colliding names,
file/directory conflicts and selected forbidden payloads. Keep exact layout,
license and resource policy caller-owned. Case-only rename now compares
literal names and distinguishes a filesystem alias from a real destination;
uses a temporary intermediate and preserves original bytes on rollback.
Regression tests reproduced checksum-valid nonarchives and simulated
case-insensitive alias collision before fixes. Ten contract tests pass.
Replayed the new gate against all eight downloaded Streaming Media archives
from run 45566510651 and the Framerot binary from run 45577168933:
all nine passed, SHA-256 bytes unchanged. Native Windows/macOS execution
of the rename remains unqualified; source archive structural inspection,
self-testing workflow and reusable SDK provisioning remain next.
No callers changed or pushed.

## Source verification and self-testing CI

Added source tar/gzip readability and single-root validation, safe paths,
regular files/directories only, root LICENSE/COPYING and common compiled
binary suffix exclusions. Full tracked-file/license/payload policy stays
caller-owned. Fixed prior summary newline escape bug, reproduced with an
explicit GITHUB_STEP_SUMMARY regression test. Replayed nine hosted binary
archives with real summary paths and verified Framerot hosted source against
the final source policy. Twelve local contract tests passed. Added read-only
ci.yml running tests on all four runner families, pinned checkout and
setup-python v6 SHA, Python 3.11, pinned PyYAML test dependency. Actual
native case-only rename test is cross-platform; alias simulation only runs
on case-sensitive filesystems. Hosted self-CI has not run; no publishing
or downstream pin changes. Next: matrix/source host selection, synthetic
workflow-call fixture, and SDK provisioning extraction based on real callers.

## Rust CI engine first slice

Owner clarified Rust should be considered for implementing the infrastructure,
not merely for building Rust plugins. Added standalone obs-ci crate with
plan (current matrix and validation contract) and audit (read-only binary
archive validation and JSON receipt). Cargo lockfile retained. Red/green
CLI tests, persistent Python/Rust parity suite, fixed ZIP reader duplicate
name deduplication and Unicode full case folding before checkpoint.
Three Rust integration tests and two parity tests (14 planner cases, 24
archive cases) passed, along with all 12 existing workflow tests and
Clippy. All nine actual hosted binary archives pass final Rust audit;
six valid planner combinations match Python JSON. Self-CI now includes
pinned Rust 1.93.1 checks across the four runner families. Python workflow
remains authoritative. Rust source-package and rename support, composable
selectors and deterministic source host, qualification fixture, and pinned
tool distribution remain open. No publishing or caller migration.

## Rust source audit and matrix filters

Extended obs-ci plan with validated comma-separated targets and pinned OBS
versions. Existing row ordering/fields retained; additive emit_source selects
exactly one Linux job in catalog order, including OBS33-only plans. Reject
unsupported/duplicate selectors, empty intersections and source without Linux.
No claim that arbitrary selections are qualified for a specific plugin.

Added read-only audit-source with source structure and manifest validation
plus optional exact binary payload hash cross-check. Shared archive parser
now hashes/inspects using the same open file handle. Actual Git-generated
Framerot source exposed global PAX comment header; added regression coverage
and limited acceptance to a single leading comment-only header, rejecting
global path overrides. Real hosted source passes with 63 regular files,
11 directories, seven installed hashes verified against the actual binary.
Five Rust tests, three Python/Rust compatibility tests (including 38 prior
cases plus two PAX cases), 12 existing Python tests, formatting, Clippy and
release build passed. Production workflow still uses Python; new selectors
and source auditor are local tooling until hosted qualification. Next:
safe package rename and synthetic workflow-call fixture, followed by
revision-pinned executable distribution and SDK provisioning.

## Rust verified handoff and native binary inspection

Added handoff with pre-audit, portable filename validation, same-extension
requirement, exact source name, destination collision protection including
case-only hard links, staged recovery and atomic manifest replacement.
Tested normal/case-only rename, tampered input, collisions, and simulated
manifest write failure with byte-preserving rollback. Requires isolated
same-filesystem staging and hard-link support; not crash-atomic.

Added inspect-module using goblin, exact OBS32/33 module path, 64-bit
ELF/PE/thin Mach-O architecture and library type checks, three required
OBS exports and linked-library receipts. No code executed; static checks
do not qualify ABI, dependency resolution, code signing or runtime load.
All nine downloaded hosted packages passed native inspection on Linux,
and temporary renamed copies passed checksum and module verification
with unchanged archive SHA-256. Compiled real cdylib fixture exercises
positive and missing-export cases; native Windows/macOS CI still pending.
Eleven Rust tests, three parity tests, 12 workflow tests, formatting,
Clippy and release build passed. No production workflow changes or push.
Next: synthetic workflow-call fixture, revision-pinned executable
distribution, then SDK provisioning/caching.

## Rust workflow qualification fixture

Added manually dispatched qualify.yml calling local rust-fixture.yml at
the same revision. Rust planner selects all eight qualified layouts by
default or validated target/version subsets; source host chosen exactly
once when Linux is selected. Each job builds the locked engine at the
run's SHA, compiles a synthetic Rust cdylib, packages it, runs handoff and
native inspection, uploads exact binary/source archives and receipts.
Collector downloads the full fixture set, checks exact directories/files,
recalculates native and source receipts, rejects mismatches and writes
qualification.json. No actual OBS SDK linkage, runtime load or production
caller change; explicit synthetic-fixture-only report scope.

Red/green local fixture tests include both native OBS layouts, tampered
receipts, unexpected files, changed binary bytes, full/filtered source host
selection. Actual reusable workflow plan/build/collect run blocks replayed
locally on Linux with a simulated artifact download (directory copy);
both layouts and exact source/binary hashes pass. Full suite: 11 Rust,
12 workflow, three parity, two qualification tests (28 methods), fmt,
Clippy, release build and diff check passed. actionlint v1.7.11 accepts
both new workflows; existing ci.yml only flags macos-26-intel as unknown,
verified real successful GitHub job 139042519813 uses that exact label,
so narrowly excluded this known false positive for the combined lint.
No hosted fixture run yet; no push. Next: hosted qualification when
authorized, revision-pinned executable distribution and common SDK
provisioning based on actual callers.

## Same-run revision-pinned engine transport

Qualification now compiles the Linux engine once in the plan job and
one engine per selected non-Linux architecture, not per OBS version.
Producer packages exact binary + ENGINE.json; artifact name includes
run checkout SHA and target. Consumer checks checkout HEAD, host platform,
Cargo.lock digest, pinned Rust version, file size and SHA-256 before
restoring executable permissions. No release or cross-run artifact trust.
Linux collector reuses the plan engine without installing Rust.
The full matrix compiles four engines instead of ten; Linux-only one
instead of four. Additional engine-build jobs and artifact transfers
mean elapsed time improvement is not yet measured. Ubuntu24 engine on
Ubuntu26 and all non-Linux hosted paths remain to be qualified.

Two engine-bundle test methods exercise deduplication, wrong target/revision,
mutated receipt fields, extra files, changed bytes and no overwrite.
All 30 test methods, fmt, Clippy, release build and actionlint passed
(same documented macos-26-intel lint exception). Actual Linux workflow
plan, bundle, simulated download with stripped mode, two fixture builds
and collector shell blocks passed using one release executable. Fresh
dispatch required for clean retry rather than replacing immutable uploads.
Existing production build.yml unchanged; no push. Next: hosted fixture
qualification, shared SDK provisioning/caching based on caller evidence.

## Shared SDK recipe catalog and source cache

Compared actual Streaming Media, UI Augment, Framerot and HyperShader
Linux preparation scripts. Preserve streaming-minimal (32.2.0/33.0.3,
scripting/browser OFF) vs legacy-core (32.2.0/33.0.1, no overrides).
Added Rust sdk-plan with source pins, configure options, build targets,
install components and canonical recipe SHA-256; sdk-verify-source and
sdk-fetch implement verified, content-addressed source archive reuse.
No-clobber temp publication, fail closed on corrupt existing cache, reject
symlinked content directory and nonregular source file. Source identity
does not imply compiled SDK compatibility.

Real upstream sources 32.2.0 (16185428 bytes), 33.0.3 (16258068 bytes)
and 33.0.1 (16255057 bytes) all matched their caller-recorded SHA-256.
32.2.0 cache reused across both recipes; 47 MiB total at
/tmp/obs-ci-sdk-audit.SEI4D0 (temporary verification cache). 35 test methods
on Linux passed (16 Rust, 12 workflow, three parity, two qualification,
two engine bundle), fmt, Clippy, release build and diff check passed.
Desktop root filesystem reported only 5.4 GiB available, so no full
SDK compilation was started. Next: shared CMake execution and host/ABI
fingerprint with installed SDK receipt verification, then hosted pilot.
Production workflow and downstream callers unchanged; no push.

## Shared SDK executor and verified local reuse

Added sdk-fingerprint, sdk-prepare and sdk-verify-installed in Rust.
Conservative Linux x86_64/Debian-compatible fingerprint binds exact
workspace/prefix, recipe, OS, dpkg status and ten tool binary digests.
CMake/Ninja execution keeps original build targets and component install
order, uses system GCC/G++ and isolated environment, records logs.
New workspace only, pinned source verified before extraction, 8 GiB
preflight; no overwrite or repair. Receipt verifies full install tree
including file modes/content and confined relative links, required
configs and version marker. Matching completed workspace reused without
fetch/build; changed fingerprint/tree or missing receipt fails closed.

Actual CMake C/C++ shared-library fixture built/installed with the shared
executor; reuse, modified library, extra file, escaping symlink and
wrong recipe verified. Real host fingerprint repeatable; real low-space
guard rejected new build before source fetch or work creation (5.0 GiB
available). 37 test methods (18 Rust, 12 workflow, three parity, two
qualification, two bundle), Clippy, fmt and release build passed.
No complete OBS SDK build executed; no claim of ABI compatibility or
cross-host cache reuse. Unmanaged dependencies remain outside the
fingerprint. Next hosted qualification and actual OBS SDK pilot, then
evaluate portable SDK/cache receipts and declarative package policies.
Production workflows untouched; no push.

## Shared package writer and Linux-only matrix

Added Rust pack and payload-manifest commands: caller prepares a quiescent
stage; engine writes ZIP or tar.gz, preserves Unix file modes, hashes and
re-reads exact bytes via existing auditor, refuses links, unsafe names,
case collisions and existing output directories. No source policy or ABI
claim implicit. Added linux profile (both OBS32.2.0 and 33.0.3) with Rust
planner and production workflow parity. Copied the exact hosted-qualified
EmuLens Linux SDK script for pinned reuse; experimental SDK executor remains
separate. 40 local test methods passed, fmt, Clippy and release build passed.
No existing caller pin changes. New branch is a candidate for HyperDSP's
Linux-only pilot; hosted qualification not established.

## 2026-11-27: shared checkout preflight, executable transport and Linux SDK reuse

Branch ci/shared-preflight (based on hosted-contract-qualified e9eb704).
Preflight opt-ins checkout-submodules and required-paths validate before
expensive native jobs. Real Git submodule fixture rejected uninitialized
checkout, then passed after initialization. Shared Linux caller accepts a
separate valid public archive name without altering module identity.
Optional engine-revision compiles one locked engine per selected target,
restores only verified same-run executable bundles, and exports
OBS_CI_ENGINE_ROOT for adapters that explicitly opt in. Actual Linux restore
step replayed with real compiled executable, including rejection of tampering.
Existing pins/default caller engine bootstraps unchanged.

Actual Rust SDK executor compiled OBS 32.2.0 legacy-core in 8.832s; verified
exact same receipt on reuse in 0.042s, no source cache access. Optional
linux-sdk-cache requires engine-revision; caller dependency hook precedes
fingerprint, exact cache key includes engine SHA, environment, recipe and
workspace. Cache only installed SDK and receipt, no fallback key. Partial
restored cache fails before plugin compile. Real V4L2 Log Quiet caller built
and passed native CTest and staged-module checks both cold and simulated
restore; archives were byte-identical SHA-256
e502b6b9355c3038381d96c6dbfac765745ceca18cb53b868dcc2365026ba685.
Restored SDK + receipt 2.7 MiB; no source fetch or SDK compilation. Local Linux
OBS32 only, not actual GitHub cache restoration or cross-repo cache sharing.
No SDK compatibility claim for Windows/macOS or OBS33 cache path.

52 local test methods passed (20 Rust, 20 workflow, 4 native caller,
3 parity, 2 synthetic qualification, 3 engine transport); fmt, Clippy,
release build, actionlint and diff check passed. Next: hosted contract
qualification on candidate branch, then a small real caller pilot using
both opt-ins before changing existing production pins. Cross-repository
SDK distribution, targeted production matrix filters, cancellation,
ecosystem dashboard and native runtime qualification remain separate work.

## Hosted cache rejection recovery — Aftermarket run 46110039221
OBS33 cache key matched and GitHub restored the SDK, but its exact receipt
rejected the installed tree; old diagnostics cannot distinguish changed
modes/content from fingerprint mismatch. OBS32 cache miss passed and saved.
Split restore and save, verify or quarantine/rebuild at the exact prefix
before caller compilation, save only a freshly verified miss, retain strict
verification in the actual caller phase. Report the first changed SDK entry
and mode/content distinction. No cache data deletion or relaxed verification.
All 54 local shared checks passed, strict Rust/clippy and actionlint passed.
Real pinned OBS32 SDK rebuilt after deliberately invalid receipt, preserved
rejected bytes, then exact tar transport/restoration passed. OBS33 local
attempt rejected cache and started pinned rebuild but stopped because
desktop FFmpeg 6.1 is below required 8.0; no system changes. Hosted new
namespace and OBS33 rebuild remain to qualify.

## Local OBS33 FFmpeg 8 development path
Linux Mint 22.3/Noble has FFmpeg 6.1.1; existing OBS32 links its ABI.
Installed official FFmpeg 8.1.3 shared build in a separate versioned
user prefix, signature verified against the official fingerprint and
source SHA-256 7138d28c96d9d3e3af4ee3d8cad72741f8ffb40da90c1112235dea3ecd3178a3.
Native H.264/AAC encode/probe/decode passed; ffmpeg8/ffprobe8 expose
the new executables without changing the default ffmpeg. Existing
OBS32 linkage remains FFmpeg 6. Local-only shell SDK prefix opt-in
rejects hosted, OBS32 and invalid prefixes before download; seven
native caller contract tests passed. Real pinned OBS33.0.3 SDK
built successfully with all five header/library paths resolving to
FFmpeg 8.1.3, verified dynamic linkage, copied relocatable installed
SDK to a persistent user-local versioned prefix. No production OBS
installation, hosted cache changes, global linker configuration or
system package upgrades. This local path uses shell SDK preparation,
not the Rust fingerprinted hosted cache.

Aftermarket checkpoint 329df2e: independent clean local OBS33.0.3 / Qt6.4.2 / FFmpeg8.1.3 Release build passed all 49 CTests without skips and verified the four-file modern package, restart helper, archive checksum and ELF exports. The full OBS33 frontend was not installed or launched. Evidence: /tmp/aftermarket-local-obs33.gBeMkP/pilot.log.

## 2026-11-30: audit-driven shared CI hardening

Local candidate based on 539b814; preserve existing caller pins/defaults.
Three opt-in production inputs: retry-safe-artifacts (package/source
artifact names only, suffix on attempts >1), workflow-audit (pinned
engine source and isolated PyYAML policy check before native matrix),
verify-source-payload (pinned engine cross-verifies the Linux OBS32
source manifest against binary before upload). Existing archive names,
checksum format, engine artifact names, caller scripts and matrix
unchanged. Full engine producer reruns still require fresh dispatch.
Added explicit sdk-quarantine-source for a quiescent cache: preserves
mismatched regular archive, refuses verified bytes/links, frees slot for
fresh verified fetch; no automatic hosted bad-cache eviction.

Standalone scripts: collect_caller.py derives the expected production
artifact set from the Rust planner, rejects ambiguity/tampering,
independently verifies native metadata and source/payload, and emits
static-only JSON (declared revision/pin/run/variant, no claimed test
execution or hosted provenance). audit_workflows.py checks parse
coverage, duplicates, timeouts, immutable refs and permissions.
run_report.py categorizes observed failed-step boundaries and explicit
budget blocks without guessing causes. verify_install_upgrade.py
compares isolated old-owned/new/before/after file hashes, requires a
user sentinel, refuses ambiguous ownership and detects stale/missing/
modified files. It does not execute installers or cover backup relocation.

Verification: pinned Rust 1.93.1 restored locally (default stable left
unchanged); 22 Rust tests, 23 workflow, 5 static audit, 2 installer,
1 run-report, 3 parity, 3 qualification, 3 engine bundle and 7 native
caller tests passed (69 total; final audit/report changes retested).
Pinned fmt/Clippy/debug build and git diff checks passed. actionlint
1.7.11 reports the unchanged macos-26-intel label as unknown; only
that known label warning excluded for a second successful lint, shell
and pyflakes integrations disabled. Actual source gate shell command
accepted real compiled synthetic package and rejected altered payload.
Static collector audited the existing local Aftermarket 329df2e OBS33
Qt6.4.2/FFmpeg8.1.3 archive (4 files, ELF x86_64, required exports,
SHA256 e35bd686d6ed1d0755c512337368fe8eaf05b6cdaf0ef094b0cdd3c90ab4b3e7).
Real HyperShader installer used existing OBS32 archive in private temp
destination: same-layout reinstall preserved all 139 owned files and
one sentinel, modern-layout-only fixture over stale legacy rejected
with entire destination file snapshot unchanged. This is not OBS33 ABI
or successful legacy-to-modern migration proof. Real Aftermarket run
46110039221 report correctly identified three failed caller-build-test
steps, not their underlying causes. No live installs changed.

Remaining: hosted self-CI and opt-in caller pilot; engine-producer
retry transport across partial reruns, hosted immutable bad-cache key
eviction/recovery policy, automatic hosted downloaded-artifact collector
job and dashboard integration, real target OS installer/runtime and
feature verification. No caller migration, push or release.

## 2026-11-30: retry-safe engine transport and immutable SDK cache recovery

Continuation of f1197e5. Added opt-in retry-safe-engine-artifacts,
linux-sdk-cache-recovery, and linux-sdk-cache-generation. Default engine
artifact names, one-day retention, primary cache key and existing callers
remain unchanged. Opted-in engine producers retain first-attempt names and
suffix subsequent attempts; 14-day retention. The exact pinned
download-artifact implementation flattens a singleton even with
merge-multiple false; selector handles both flat and named directories,
chooses highest numeric eligible attempt, verifies the existing full
engine receipt, rejects malformed names/future attempts in directory sets
and never falls back on a corrupt newest bundle. Singleton artifact name
is unavailable; receipt is verified, attempt is not inferred. Producer
checks that the selected engine pin implements the selector.

SDK recovery prefers a separate repair slot bound to the original exact
fingerprint. A matched repair restore prevents overlay with primary,
including nonexact matches. A rejected immutable primary hit is quarantined
and rebuilt through the existing pinned SDK path; only a successful
verified recovery can populate the repair slot. Future runs prefer it.
Explicit bounded generation creates fresh primary/repair namespaces if
both immutable slots fail. Guard rejects old pins that ignore requested
generation or omit repair key. No cache deletes, no new token permissions.
Existing direct SDK build modes remain fail-closed. Updated run-report
step categories.

Verified local pinned Rust 1.93.1: 22 Rust, 25 workflow, 5 static audit,
2 installer, 1 run-report, 3 parity, 3 qualification, 5 engine bundle,
7 native caller tests (73 total); fmt, Clippy, debug build, workflow policy
audit and diff check passed. Actionlint 1.7.11 passed with only prior
macos-26-intel label warning suppressed, shell/pyflakes integrations off.
Real restore shell replay used current selector in a pinned local Git
fixture and actual compiled executable: flat and partial-rerun downloads
passed; corrupt latest failed before installation. Namespace guard and
real fingerprint generation checked, SDK recovery/reuse transition
tested with controlled SDK acquisition fixture; existing real SDK
qualification retained but no new full SDK rebuild (local disk low).
No new hosted runs, cache upload/restore or caller migration. Hosted
matrix/partial rerun pilot, automatic production artifact collector job,
dashboard integration and target runtime/feature qualification remain.

## 2026-11-30: automatic independent production package qualification

Continuation of 293a1a4. New opt-in collect-qualification requires a pinned
caller engine and upload-artifacts. The planning step emits the exact
expected package-family glob; the collector job runs only after plan,
engine and entire selected native matrix succeed. It checks out the pinned
engine, reuses the verified Linux executable (exact or retry-aware same-run
transport), independently compares the Rust plan against the original
workflow matrix, and downloads only expected package families. It emits
qualification.json and a short summary only after successful audit, then
uploads an immutable attempt-specific report for 14 days. No additional
token permissions, caller checkout/execution, SDK build or release.

Manual collector remains strict about duplicate candidates unless explicit
select-latest/run-attempt is provided. Latest mode selects numeric latest
per leg, rejects future attempts/unexpected artifacts, never falls back on
corrupt newest bytes, requires source and matching binary attempts to
agree, and handles flattened single-binary downloads without inventing
the artifact name or attempt. Report records candidate names, repository,
caller SHA, run ID/attempt, engine pin separately from the declared
workflow pin, matrix reconciliation, static module and source receipts.
Requested test minimums, metadata and attempt-name inferences are not
proof of test execution, hosted provenance, ABI or runtime. Run-report
classifies collector-specific failures.

Local pinned Rust 1.93.1: 22 Rust, 27 workflow, 5 static audit, 2 installer,
1 run-report, 3 parity, 6 qualification, 5 engine bundle, 7 native caller
tests passed (78 total); final run-report classification change retested.
Fmt/Clippy/build, static workflow audit and diff checks passed.
Actionlint 1.7.11 passed with the previously documented macos-26-intel
label exception (shell/pyflakes off). Local minimatch confirmed expected
brace patterns; actual hosted download still untested. Replayed actual
collector shell step using a pinned local script fixture and real compiled
engine/native package: named attempts and singleton succeeded, tampered
archive and mismatched matrix produced no report or success summary.
Source/binary attempt mismatch rejected and matching source payload passed.
No new hosted run or caller migration. Next: pilot hosted collector and
partial rerun behavior; dashboard ingestion and real target runtime/feature
qualification remain. No push or release.

## 2026-11-30: hosted collector pilot and Loam workspace export

Remote qualification candidate 4c3828f51557bf8088de67bf5e2a447d2d101ec1
pushed ONLY to obs-plugin-ci ci/qualification-collector-pilot. Retro Effects
separate worktree ~/loam/.worktrees/obs-retro-effects-qualification-pilot
created from previously green 1984a2f; workflow-only commit
57e51717c338720c0c59187a92f4598953152e2d pushed to the caller's same-named
pilot branch. Neither main branch changed. Caller selected linux-obs32,
25 required CTests, same build/stage hooks, retry-safe packages/engine,
SDK cache and recovery, collector enabled; source-package false.
Whole-repository workflow-audit not enabled (unrelated inherited upstream
workflows still have mutable tags). No releases, PRs or live installs.

Actual GitHub run https://github.com/myrqyry/obs-retro-effects/actions/runs/46392759118:
- Attempt 1 succeeded: plan, engine, Linux OBS32 build and collector.
  Logs observed two cache misses, pinned SDK build, verified 25/25 CTest
  cases, 36 installed assets. Downloaded report and package; independent
  local Rust inspect-module reproduced exact hosted receipt (ELF x86_64,
  required exports, 38 regular files, 462864 archive bytes, SHA256
  86853b4c2fe82f4cfb17a6ea3350b3cfbf8beb82a496bd366bb6f588419aabe0).
- Attempt 2 explicitly reran only collector job 141760864555. Run
  completed successfully. Original plan/engine/build timestamps unchanged;
  only collector executed again (09:45:31–09:45:49 UTC).
  Separate immutable attempt-1 and attempt-2 reports downloaded, with
  identical module receipts and distinct declared run attempts. Artifact
  inventory confirmed one original binary, one engine, two report artifacts.
  Singleton package name/attempt unknown in receipt as intended.
  This proves actual hosted single-target collector and partial reuse,
  not multiple producer-attempt selection or hosted rejected-cache recovery.
  OBS module runtime/ABI, OBS33, Windows/macOS, and source package hosted
  qualification remain separate; prior tests not silently generalized.

Read-only local evidence retained at
~/loam/.cache/obs-ci-observations/obs-retro-effects/46392759118/attempt-{1,2}/
(run.json, report/qualification.json, loam-ci-import.json; attempt-1 also
downloaded package). New dashboard_export.py emits existing Loam Active Work
workspace schemaVersion 1 mergeable records, preserving source fields,
stable repo/run/attempt IDs, identity checks and explicit scope. The
original dashboard HTML recovered from file library was inspected; its
actual validator and merge functions accepted both live exports, preserved
an unrelated local record and deduplicated re-import. No live browser
storage changes, no automatic sync. Actual gh --attempt URL includes
/attempts/N, now accepted only if it matches declared attempt. Tests added
to contract workflow. Latest import available at attempt-2/loam-ci-import.json.
Final local validation: pinned Rust 1.93.1 fmt/test/Clippy/build; 22 Rust,
5 static audit, 2 installer, 1 run-report, 5 dashboard, 27 workflow,
3 parity, 6 qualification, 5 engine transport, 7 native caller tests
(83 total) passed. Static audit and diff check clean. Actionlint 1.7.11
passed with existing macos-26-intel label warning excluded, shell and
pyflakes integrations disabled. Dashboard exporter remains a local
checkpoint; hosted pilot pins 4c3828f, not this later documentation/export
commit. Next: broader hosted matrix, named multiple producer attempts,
actual rejected cache repair and runtime/ABI qualifications before
general caller rollout.

## 2026-11-30: full-matrix hosted pilot and repeatable evidence capture

Retro Effects isolated pilot worktree workflow-only commit
bc20f0fc5f59bf90de3582063720d75cd19004b3 expands linux-obs32 to full;
all other inputs, required paths, tests and shared pin 4c3828f unchanged.
Pushed only to ci/qualification-collector-pilot and dispatched
https://github.com/myrqyry/obs-retro-effects/actions/runs/46403115189.
Observed plan and Linux, Windows, macOS Intel engine jobs successful;
macOS arm64 engine still queued as of 10:49 UTC. Build matrix and
collector not yet executed at that observation. No other callers or
main branches changed. No release.

Separately requested engine-producer-only rerun on previously successful
run 46392759118, from attempt 2 engine job 141761713218. Attempt 3
observed in progress; intended dependent build/collector will test
coexisting immutable engine and package artifact names. Must verify
actual jobs, artifact inventory, receipt selection and cache logs;
dispatch is not qualification. No deliberate cache corruption.

Added scripts/capture_run.py: explicit repo/run/attempt, fresh output
directory, read-only gh CLI metadata/artifact pagination, current
qualification artifact selection, optional exact selected package download
and independent Rust plan/native/source re-audit, report comparison,
local engine digest, Loam import and capture.json completion record.
Never runs downloaded code, never assumes local engine revision matches
hosted declaration, rejects stale/ambiguous artifact names and incomplete
or mismatched current reports. Preserves partial evidence if verification
fails. Pending and failed runs produce status-only observations.

Four new capture tests use a controlled GitHub boundary and genuine
native fixture packages; cover pending, destination collision,
current-report identity, named/singleton selection, receipt replay,
tampering, missing report and local engine digest. Full pinned Rust 1.93.1
suite passed (87 tests), fmt/Clippy/build/static audit/diff check passed.
Actual gh capture + re-audit of run 46392759118 attempt 2 succeeded with
final implementation. Evidence:
~/loam/.cache/obs-ci-observations/obs-retro-effects/46392759118/capture-attempt-2-final/
Local engine SHA256 17f50d82e880ec63a4d12fd078ce11c6e4818a4c2963929485ebfa33753e7fee.
Current full and producer-rerun results remain pending; no claim of
new platform, cache-repair or runtime qualification before completion.

## 2026-11-30: hosted producer retry passed; isolate SDK recovery qualification

Retro Effects run 46392759118 attempt 3 completed successfully. Engine
producer, Linux OBS32 build and collector all green; observed 25/25 CTests,
36 installed assets. Independent capture_run re-audit confirmed newest
named package obs-retro-effects-linux-x86_64-obs32.2.0-test-attempt-3
and receipt SHA256 86853b4c2fe82f4cfb17a6ea3350b3cfbf8beb82a496bd366bb6f588419aabe0.
Artifact inventory preserves original and attempt-3 engine/package
bundles plus three separate report artifacts. No overwrite. This is
actual hosted multi-attempt transport/selection and matching binary
receipt, not runtime qualification. Evidence retained at
~/loam/.cache/obs-ci-observations/obs-retro-effects/46392759118/capture-attempt-3/.

The attempt-1 and attempt-3 compiled SDK cache keys differed
(51d53f15257e3e63eaf7532b7d411a4f22c0d6fbfc29209ffb696606b527e6d3 vs
c289eb271927b06a84a69eb404f960d35b936c4419b0021ca47d5b7c2162b57b).
Both cold builds succeeded; no cache hit or repair claim. Actual changed
fingerprint field is unknown because earlier logs only exposed opaque keys.
Added a structured OBS_CI_SDK_FINGERPRINT line at the existing key phase;
no key or verification policy changes. Includes hashes, prefix and tool
paths, not package DB contents. Real local fingerprint test checks exact
JSON equality.

Added branch-scoped sdk-recovery-probe.yml, using the existing production
dependency command, real pinned engine and shared SDK helper, pinned GitHub
cache save/restore, a unique probe-run-attempt namespace, an invalid
sentinel seed, preservation of rejected bytes and re-verification of the
actual rebuilt SDK after restoring the separate repair cache. Same-run
probe deliberately uses one unchanged environment; not proof of reuse
across different runners. Normal caller workflows and cache entries remain
untouched. Workflow static test checks branch/namespace and cache paths,
dependency parity and recovery boundary. Hosted result must be checked
before claiming cache repair qualification.
Validation: 88 local tests passed (22 Rust, 66 Python); pinned toolchain
fmt/Clippy/build passed; workflow audit and actionlint 1.7.11 passed
(existing macos-26-intel label exception, shell/pyflakes off). Fixed
brittle audit count assertion to check exact live file inventory and
parse coverage. Full-matrix run 46403115189 remains queued for macOS
Apple Silicon engine; do not generalize prior results.
Probe candidate 53c4bccf18b6a71df72d18036598476217d67e4e pushed only
to ci/sdk-recovery-probe, triggered actual hosted run
https://github.com/myrqyry/obs-plugin-ci/actions/runs/46405180556
(in progress at 11:00 UTC). Check restore hit, quarantine, recovered=true,
repair save/hit and recovered=false in logs before claiming success.

## 2026-11-30: hosted cache probe exposed permission transport defect

Run 46405180556 attempt 1 failed only at Verify restored repair. Invalid
primary save/restore, quarantine, real pinned SDK rebuild, repair save
and repair cache hit all succeeded. Exact verifier rejected restored
share/obs/libobs directory: expected 0775, actual 0755, unchanged content.
Fresh SDK sealing now removes group/other write bits (022) on validated
regular files and directories only, preserves all other bits and links,
then computes the exact receipt again. Restored SDKs are never normalized;
any permission change still fails. Regression forces 0775/0664 on a real
CMake fixture, confirms 0755/0644 on fresh seal, exercises ordinary GNU tar
cache round trip under umask 022 and verifies permission-only tampering
is rejected. Red reproduced, green passed, full 88-test suite plus
Rust 1.93.1 fmt/Clippy/build and diff checks passed. No production caches
deleted or rewritten; new engine pin naturally isolates cache keys.
Full matrix run 46403115189 failed before plugin jobs: Apple Silicon
engine cancelled with GitHub check annotations "The job was not acquired
by Runner of type hosted even after multiple attempts" and explicit
macOS arm64 capacity constraints. Other three engine jobs succeeded.

## 2026-11-30: repaired SDK cache probe qualified, explicit platform subsets

Run 46429062476 attempt 1 at 7814b8b succeeded on GitHub-hosted Linux.
Logs prove actual isolated primary save/hit, quarantine of the rejected
bytes, pinned-source SDK rebuild (recovered=true), separate repair save/hit,
and receipt-verified reuse (recovered=false). Probe checked the original
sentinel, exact rebuilt receipt bytes, parsed receipt equality and absence
of the invalid sentinel from the repaired SDK. This is same-run,
same-environment cache transport/recovery, not cross-run reuse or runtime
qualification. Raw log and run metadata retained under
~/loam/.cache/obs-ci-observations/obs-plugin-ci/46429062476/attempt-1/.
No production cache namespace changed.

Because full matrix 46403115189 was blocked by Apple Silicon runner
capacity, added opt-in targets and obs-versions filters to pinned caller
workflows. Default full profile unchanged. Validated intersection, exact
identifiers, no duplicates, no empty matrix; collector requires a Linux
target and source-package requires Linux OBS32. Collector passes the
explicit selection to independent Rust plan and records it, rejects drift.
Tests replay collector workflow on real native fixture with explicit
subset, compare independent planner and workflow output (including engine
hosts), reject invalid selections and preserve legacy contract.
Full regression suite now 90 local tests (22 Rust, 68 Python), pinned
fmt/Clippy/build, static audit and diff checks passed. Actionlint passed
with prior macos-26-intel label exception (shell/pyflakes off).
Pilot candidate 1d3ef7a4abe9d79a85dd8f9a9d9548b187919c54 pushed only
to shared ci/qualification-collector-pilot. Retro Effects same-named
pilot branch workflow-only commit fc4c0925899930bf68c0d29bc799e87f019aee39
pins it and selects linux-x86_64,windows-x64,macos-x86_64 for both OBS
versions, retaining 25 required tests and all other inputs. Actual run:
https://github.com/myrqyry/obs-retro-effects/actions/runs/46429763581
Dispatched, not yet qualified. Full eight-leg run remains failed due
to Apple Silicon runner allocation; preserve omitted arm64 scope.
Original run metadata and actual check annotations retained at
~/loam/.cache/obs-ci-observations/obs-retro-effects/46403115189/attempt-1/.
No release, default-branch publication, other caller migration, or
production cache deletion. Next inspect six-leg results and collector,
then qualify Apple Silicon separately when runner capacity permits
(explicit filter with Linux for collector) and source/runtime boundaries.

## 2026-11-30: six real native legs qualified; independent follow-up pilots

Run 46429763581 attempt 1 at shared pin 1d3ef7a and Retro Effects
fc4c092 completed successfully (all 11 jobs). Both OBS 32.2.0 and
33.0.3 on Linux x86_64, Windows x64 and macOS Intel. Downloaded all six
packages, current report and run metadata with capture_run.py; independent
local engine re-audit reproduced all six native receipts exactly.
Linux logs verified 25 required CTest cases and 36 installed assets on
each OBS version, with primary SDK cache saves observed. Evidence and
Loam import retained at
~/loam/.cache/obs-ci-observations/obs-retro-effects/46429763581/capture-attempt-1/
including both Linux job logs. Static package qualification is not
blanket runtime/ABI qualification. Apple Silicon excluded explicitly.

Created isolated Retro Effects worktree
~/loam/.worktrees/obs-retro-effects-arm64-pilot, branch
ci/qualification-arm64-pilot, commit 59e1371, same engine pin and caller
tests, targets linux-x86_64,macos-arm64 (both OBS versions). Pushed
only pilot branch and dispatched
https://github.com/myrqyry/obs-retro-effects/actions/runs/46441153176
Apple Silicon engine queued at first observation.

Created isolated Framerot worktree
~/loam/.worktrees/framerot-source-pilot from clean 6690e5f, branch
ci/qualification-source-pilot. Commits c4a0115 and 9aa0907: updated
shared workflow/engine pins, Linux OBS32 profile, cache recovery,
retry-safe artifacts, source cross-verification and collector. Adapter
uses verified engine checkout and exact workflow pin instead of
duplicating compilation. Preserved source archive, payload manifest and
18-test floor. All eight existing/new Python contract tests and README
link check passed; bash syntax and diff check passed. New test rejects
missing and wrong-revision engine using a real isolated Git checkout;
initial simulated Git test triggered pre-push guard, replaced without
bypassing guard. Pushed only pilot branch and dispatched
https://github.com/myrqyry/framerot/actions/runs/46441299600
No production caller pins, main branches, or release changed.

## 2026-11-30: source payload and packaged Linux runtime qualification

Retro Effects run 46429763581 attempt 2 succeeded. Exact capture and
independent local audit reproduced all six package receipts; selected
Linux OBS32 attempt-2 plus original five other package artifacts.
Framerot run 46441299600 attempt 1 succeeded all four jobs at shared
pin 1d3ef7a and caller 9aa0907. Actual downloaded source archive contains
68 regular files, SHA256 8c75d57eb68603da935fbe9a46914611137d9da0df95c9aeaf6b58be282ceaea;
all seven binary payload manifest entries matched. Independent capture
reproduced native and source receipts. Evidence at:
Evidence paths under ~/loam/.cache/obs-ci-observations/
obs-retro-effects/46429763581/capture-attempt-2/ and
framerot/46441299600/capture-attempt-1/.
Apple Silicon isolated run 46441153176 failed again before acquisition
of macos-26 hosted runner (explicit GitHub capacity annotation). Metadata
and annotations retained under its attempt-1 evidence directory.

Compared actual OBS32 fingerprints of six-leg attempts 1 and 2: only
cache_key and package_db_sha256 differ. OS, recipe, tools and install
prefix identical. No exact cache hit; cold rebuild succeeded. Two
separate environment keys now saved; requested one further selective
Linux job rerun on the same run to check actual cross-run reuse without
relaxing fingerprint. Attempt 3 not yet qualified.

Added scripts/runtime_smoke.py, explicit Linux x86_64 trusted module
execution against exact libobs version. Fresh directory, temporary
home/config/cache/data/runtime, Xvfb subprocess, explicit optional
dependency directories, no inherited loader overrides. Independently
inspects copied archive + SHA256SUMS and compares complete report
receipt before safe extraction. Opens actual packaged module, initializes,
checks expected newly registered source IDs and shuts down. Records
library and audit-engine digests, archive digest and declared run
identity. No installation, no live OBS profile edits; not a security
sandbox, rendering, frontend or comprehensive ABI certification.
Final implementation actually passed:
- Retro Effects hosted OBS32 archive against installed libobs 32.2.0,
  expected obs_retro_effects_filter registered.
- Framerot hosted OBS32 archive against same real libobs, expected
  framerot_filter registered.
- Retro Effects hosted OBS33 archive against earlier locally built
  libobs 33.0.3 in /tmp/local-obs33-ffmpeg8.HDJQOx/sdk and explicit
  ~/.local/opt/ffmpeg-8.1.3/lib; expected filter registered. This is
  a local libobs SDK library, not an installed full OBS33 frontend.
All three shut down cleanly. Receipts retained in corresponding capture
directories runtime-obs32-receipt-v1 and runtime-obs33-receipt-v1.
Negative actual OBS33 package test on installed libobs32 rejects exact
version mismatch before module initialization, no success receipt.
Three new boundary tests (receipt selection, exact version and extraction
digest/layout), CI contract runner updated. Full 93-test suite passed
before final additive receipt metadata; final code re-ran focused tests
and all three actual package smoke checks successfully.
No main publication, release, production pin or cache changes.

## 2026-11-30 — Isolated ASan/UBSan and TSan qualification

Added independent non-distributable Linux CMake/CTest runner, not a second
SDK or package engine. Fresh out-of-tree build, explicit caller options,
separate address+undefined and thread instrumentation, isolated test HOME,
fatal diagnostics, JUnit floor and no skip acceptance. Engine self-CI
runs real ASan/UBSan negative controls on Linux; manual dispatch can
require TSan race negative control. Local Clang 18: 7/7 runner fixture
tests with TSan explicitly enabled, including actual UAF, signed overflow
and pthread race detection. Actual starter at 087d2a4: both address and
thread modes 3/3 native CTests (real libobs module load included).
Streaming Media working checkout after c74705d, with concurrent clock-fault
development present, address mode 11/11 CTests; no claim for its
unregistered network smoke or race coverage. Static workflow audit clean,
5/5 workflow audit tests, 29/29 workflow contracts. Evidence under
/tmp/obs-sanitizer.ve73wJ (logs/JUnit). Local-only: hosted sanitizer
qualification, adoption by individual production callers, instrumentation
of third-party dependencies and broad race coverage remain open. No
package, live install, hosted dispatch, push or release.

Exact Streaming Media c74705d git archive, separate TSan build: 9/11
CTest cases pass; dock-theme-test reports Qt/GLib DBus eventfd race;
process-runner-test hits TSan tsan_rtl.cpp:253 clone/ForkAfter internal
assertion. Local Qt 6.4.2, Clang 18.1.3. Two standalone Qt-only probes
(QApplication/QDBusConnection and QCoreApplication/QProcess /usr/bin/true)
independently reproduced the same failure classes; no libobs/plugin code.
Kept full-suite failure and all diagnostic logs. Probe sources preserved
in fixtures/qt-sanitizer-probe; no suppressions or production changes.
Evidence /tmp/obs-sanitizer.ve73wJ/thread-media.log and qt-only.log.
ASan/UBSan and TSan results are not interchangeable. Next: qualify
against pinned newer Qt/dependency environment before broad TSan gating.

## 2026-11-30 — Managed Linux package installer

Added scripts/install_package.py, default plan and explicit apply/rollback
for trusted x86_64 OBS32.2.0/33.0.3 packages. Reuses obs-ci inspect-module
and payload-manifest, runtime_smoke.extract_verified (optional ordinary
file mode preservation), and verify_install_upgrade byte validation.
Explicit existing plugin root and stopped-profile confirmation, cooperative
lock, best-effort mapped-inode detection; no inference of old ownership.
Atomic Linux no-replace/exchange, retain complete old tree outside search
root, rollback rebuilds owned files while preserving current unowned
presets. Reject corrupt/mismatched package, modified owned paths, stale
unmanaged module, unowned collisions and symlink/hardlink tree entries.
Trusted quiescent filesystem required; not crash/power-loss durability,
untrusted archive authenticity, or live OBS compatibility certification.

6/6 managed-install tests passed (real packed synthetic ELF, migration,
rollback preserving post-upgrade edit, corruption/collision, mapped
binary, injected exchange failure and corrupt backup). Existing runtime
boundary 3/3 and installer verifier 2/2 passed; static workflow audit
clean. Linux self-CI test added, not yet hosted.
Actual all-feature generated starter (c649be4) built against local
32.2.0 and 33.0.3 SDKs. Separate isolated install root:
  /tmp/obs-managed-real.PuNTUJ
Install 32, upgrade 33, rollback 32 each loaded actual installed
module, gain, solid-source and dim pixel tests passed, unloaded.
User sentinel preserved even after editing following upgrade;
stale owned binary and resource removed both directions.
Actual archives SHA-256:
  de93792c4c20d824a9d62d9f46e4ffa1e65417faed44e3d45b39c58e09151fa9
  efd0a86830e611ddee2d709a17b9aaed0fe1005cfac1709d8730ca7723232f2a
Receipts install32.json, upgrade33.json, rollback32.json and corresponding
runtime logs in that directory. Dock code linked but no desktop frontend
exercise in this installer test. No live install, hosted dispatch, push,
or caller pin changes. Windows/macOS installer execution unqualified.

## 2026-11-30 — Engine transport test path aliases

Actual hosted run 46499513611 failed Windows x64 and Intel macOS
test_retry_selection_handles_flat_and_multiple_downloads: selector returns
canonical executable path, expected fixture TEMP used Windows short path
or macOS /var rather than /private/var. Linux job succeeded; Apple Silicon
cancelled before steps. Reproduced the same inequality on Linux with a
symlinked parent using actual pack/select and Rust 1.93.1. Fixed the test
expectation to canonical path; added regression also checking samefile.
All 6 engine-bundle tests passed, including real restore and corrupt latest
refusal. No engine selection/integrity logic weakened; no hosted rerun or
publication. Evidence /tmp/obs-ci-alias-{red,green}.log.

## Observed Linux build evidence

Added opt-in OBS_CI_BUILD_RECEIPT=true to the shared Linux shell caller;
separate local build-inputs.json and build-receipt.json in caller-work.
Hashes exact tracked source/index bytes, engine source and executable,
observed SDK installed tree and prior receipt if present. Before/after
change refusal; validates selected SDK version and CMake source/SDK
location, records CMake cache/compile-command/tool hashes, checks named
JUnit cases and shared inspect-module receipt. No signed attestation,
hermetic build, comprehensive external dependency capture or automatic
hosted upload. Local SDK receipt observed, not certified by current
driver. New script deliberately rejects unsupported submodules/external
links/existing build reuse. Shared package/collector formats unchanged.

RED initial missing evidence implementation; final five Linux tests
passed, including actual Git mutation, SDK mutation/link/version
refusal, JUnit failures, real ELF package tamper, repeatable pack and
Rust/native/legacy source pin parity for 32.2.0/33.0.3. Self CI Linux
contract step includes tests; workflow audit clean and 29 workflow
tests passed. No native runner or hosted job dispatched.

Actual end-to-end local starter revision 3ec0970 (clean) with engine
3ce2373 plus staged receipt implementation (dirty evidence explicitly
recorded), local OBS32 SDK:
  /tmp/obs-starter-evidence32.j7JU3d/qualification.log
  /tmp/obs-starter-evidence32.j7JU3d/caller-work/build-inputs.json
  /tmp/obs-starter-evidence32.j7JU3d/caller-work/build-receipt.json
Receipt SHA256 29ce8259f57b38ed947a85558de938355c7a8902f1d21b2b3488d978d7810604.
10 generator, 3 manifest, 7 dependency cache, 5 native adapter, privacy,
all 16 real feature subsets, base 5/5 native CTests, real staged load/
unload and static archive inspection passed. Package SHA256
e9dcfbe51a1d0d78bd2ad5c058f4d2ff995460c2b23b81d34f6e29eb0d7dbfb8
byte-identical to independently built previous baseline at
/tmp/obs-starter-native32.1kUITU/plugin-ci and a fresh actual staged
repack. This is observed baseline package reproducibility on same
local environment, not all builds/compilers. Starter subsequent
native-only planner correction qualified separately at 20982a9.
No publication or caller pin advancement.

## Shared CI publication qualification and formatter workflow

Local main 6f855e6 was seven commits ahead of origin/main 4f0d20e
(including the remote merge and previously local canonical-path fix,
sanitizer runner, installer and observed build evidence). Hosted run
46554402891 failed all three non-Linux jobs on the known canonical
path comparison already fixed by 3ce2373. Ubuntu passed.
Requalified accumulated local revision with Rust 1.93.1 fmt/test/
clippy/build locked offline, all 91 Python contracts passed, including
explicit OBS_CI_TEST_TSAN=1 and real diagnostic negative controls.
New reusable format.yml pins clang-format 19.1.1 and gersemi 0.21.0,
read-only caller checkout, checks all tracked source using NUL-delimited
paths and caller root configs, no event-diff inference, no editing.
CUDA .cu/.cuh opt-in. Three executable contract tests use actual
formatters, including RED missing workflow, unformatted spaces-path
and CMake, successful repair, untouched untracked source, opt-in CUDA,
missing config and symlink rejection. Final workflow audit clean,
30 workflow tests passed, actual starter complete 40 C-family and 25
CMake file check passed (CUDA disabled). Evidence
/tmp/obs-ci-upgrade.1RxkT4 and /tmp/obs-ci-format-red.log.
Hosted qualification remains separate from local Linux tests.


## 2026-12-03 — Resource-bounded archive audit (roadmap #30, first slice)

The supplied architectural review identified archive resource exhaustion,
cache churn, duplicated catalog/contracts, platform qualification gaps and
weak static ABI analysis. Checked actual clean main d6f3a2e against the
audit. Start with bounded archive reads rather than broad workflow or
caller migrations. Preserve receipt schema, CLI and pinned callers.

Rust audit adds 2 GiB compressed/decoded ceilings, ratio budget 1024x
with 64 MiB allowance, count/depth/path/index caps, bounded checksum
manifests, checked arithmetic and exact actual ZIP output size/CRC
draining. Tar/gzip's whole decoded stream including tail shares one
budget. Streaming data-descriptor ZIPs still work (central aggregate
size can be unknown; per-entry accumulation covers this). Existing
128 MiB module capture cap preserved. No single-pass hash refactor yet.
Limits are deliberate new rejection boundaries for unusually large
packages, not silently equivalent to historical Python behavior.

RED actual CLI accepted excessive ZIP path depth. GREEN final Rust
1.93.1 fmt/test/clippy/build locked offline, 8 unit + 19 CLI tests,
5 Python parity tests (new streamed ZIP and manifest ceiling case),
6 qualification and 6 managed-install tests, workflow static audit
zero findings. Gzip budget test exercises concatenated members and
truncated footer using tiny fixtures. First qualification invocation
used the wrong default Rust toolchain and refused; rerun with
RUSTUP_TOOLCHAIN=1.93.1 passed. Evidence /tmp/obs-ci-archive-*.log.
No hosted qualification, no publication or caller migrations.

Remaining #30: ZIP library central directory allocation and tar hidden
extension metadata parsing need separate pre-allocation bounds and
adversarial/fuzz coverage; this checkpoint is not a proof of bounded
peak memory for all hostile inputs. Next roadmap slices: #17 streaming
tar SHA-256 and audit (preserve checksums/footer), #39 hash-locked
workflow Python tools with cross-platform wheels, #13/#83 dependency-
scoped SDK fingerprint and explainable diffs (must not drop relevant
headers/libs), then #1 catalog/#88 capability negotiation and #14/#16
cost-aware engine cache/Linux gate. Static ABI #25–29 and cross-platform
CTest #47 follow with explicit hosted pilot. Remaining review items
stay proposed, not implemented or guaranteed; no broad pin migrations.


## 2026-12-03 — Single-pass tar/gzip audit (#17, tar portion)

Continued from bdcd5eb. HashingReader wraps the compressed byte budget
and feeds MultiGzDecoder; the decoded budget and tar member policy are
unchanged. Drain the entire decoder before finalizing the SHA-256,
check exact compressed byte count, compare the expected manifest digest
before returning any receipt or payload. Manifest syntax/name checked
before parsing. Well-formed but incorrect digests now may incur bounded
decompression work before rejection; no output is published. ZIP remains
hash-first and seek-based, with compressed size checks. No full-archive
buffer, new dependencies, receipt schema or CLI changes.

RED forward-only test missing streaming path. GREEN 9 unit + 20 CLI
tests, 5 Python/Rust parity, 6 qualification, 6 managed-install and 4
capture tests; pinned Rust 1.93.1 locked offline fmt/clippy/build;
workflow audit clean. Forward-only 11-byte chunks, concatenated gzip,
corrupt footer, compressed size mismatch, wrong checksum/no output,
per-member digest tests. Actual CLI strace on deterministic 8 MiB
fixture: archive 8391384 bytes, read exactly 8391384, zero seeks,
digest a1e48cfb6a7ee25b17f31a8c67d969e4b8457c30de1280d8cf2bca0581809b44.
Evidence /tmp/obs-ci-stream-proof.bo9ihv76 and /tmp/obs-ci-stream-*.log.
Read volume reduction only, not a wall-clock benchmark.

Remaining #17 ZIP random-access optimization; #30 hidden parser metadata
allocation limits, including gzip header parsing, still open. Next
high-ROI slice #39 hash-pinned Python tooling (verify transitive and
platform wheel coverage), followed by #13/#83 scoped SDK fingerprints.
No publication, hosted qualification or caller pin changes.


## 2026-12-03 — Hash-locked workflow Python tooling (#39)

Preserve existing formatter and PyYAML versions. Pin gersemi's
appdirs 1.4.4 and lark 1.3.1 transitive dependencies explicitly.
Reviewed SHA-256 wheel digests from official PyPI release JSON;
requirements/{yaml,format}.txt and matching inline reusable locks
enforce wheel-only hash validation. No new caller inputs, checkout,
engine dependency or changed minimum tests. Inline copies keep older
engine pins working and contract tests catch drift. Own CI uses
checked-in locks directly.

RED old format workflow fails hash enforcement assertion. GREEN actual
reusable formatter install block in fresh Linux CPython 3.12 venv
from verified wheels, pip check, real formatting tests 3/3,
workflow contracts 30/30, workflow audit 5/5 and static policy clean.
Official hash-checked wheel downloads succeeded for CPython 3.11
Linux x86_64, Windows amd64, macOS x86_64/arm64; formatter closure
downloaded for Linux CPython 3.11 and installed/tested for 3.12.
Wrong-hash negative control refused. Initial local secondary-index
DNS retries avoided with isolated official PyPI configuration;
initial YAML plain-scalar colon parse error fixed with block scalar.
Evidence /tmp/obs-ci-lock-official.uE7SEL. Native Windows/macOS execution,
CPython 3.11 formatter execution and hosted CI not qualified here.
Next #13/#83 SDK fingerprint diagnostics; no caller pin migration,
publication or automatic release.

## 2026-12-03 — Explainable SDK fingerprint differences (#83)

Added sdk-fingerprint-diff before.json after.json: offline bounded
schema-1 record comparison, self-digest validation, deterministic
changed-field/tool names and both keys. Same fingerprint hash algorithm,
no new dependencies, no outer cache namespace change. Installed receipt
checks validate fingerprint before tree inventory; build-time environment
drift and Linux driver preflight/recovery report components and fail
closed. Driver preserves observed record alongside original rather
than replacing the planned fingerprint. Diff is diagnostic, not trust
or proof of cache hit; engine revision/generation are external keys.

RED real CLI missing command and Linux driver silent on valid different
recipe record. GREEN 10 unit + 20 CLI tests, including actual CMake
install/restore/mutation fixture; native caller 7/7, parity 5/5,
qualification 6/6, managed install 6/6, fmt/clippy/build and static
workflow audit clean. Evidence /tmp/obs-ci-fp-*.log.
Scope #13 remains intentionally conservative: full dpkg status and
resolved tool identities retained until build dependency closure
(including CMake discovery, compiler internals, system headers and
libraries) is evidenced. No measured cache-hit improvement, hosted
pilot, push, or caller migration. Next consider dependency inventory
capture in a real pinned SDK build, then safe opt-in scoped identity.

## 2026-12-03 — Observed dependency inventory (#13, evidence first)

Added scripts/sdk_dependencies.py for a trusted completed Linux
CMake/Ninja build. Reads stored Ninja dependency records and absolute
CMake FILEPATH entries; deduplicates paths, counts local paths and
VALID/STALE records, records external resolved paths, current hashes
and observation sources. Bounded file/path hashing; missing/unreadable
or unhashable paths carry explicit status. JSON explicitly non-authoritative
for cache reuse. Existing conservative fingerprint and receipt unchanged.
No source/build execution, new workflow inputs or caller migration.

RED actual tiny CMake/Ninja build missing command; GREEN 2/2 real build
tests, stable repeated observation, external header discovered by both
channels, mutation changes digest, missing header explicit, empty build
refused. Actual existing Aftermarket build (not pinned SDK) observed
143 valid, 0 stale records, 934 external paths (all hashed), 215 local,
26 cache and 908 Ninja paths. Build metadata verified unchanged.
Digest f9ea585d4191c890d0a2a90becf662903a462330541ddd35d27a5cee3ff9eba2.
Evidence /tmp/obs-ci-dependency-evidence.5iMW7a and /tmp/obs-ci-deps-*.log.
Linux self-CI test wired; workflow contracts 30/30, audit 5/5, format
3/3 using previously hash-locked venv (initial default PATH lacked
formatters), static workflow policy zero findings.

Fresh pinned SDK build blocked by only 5.4 GiB free on Linux filesystem
(existing guard requires 8 GiB). No cleanup, build, push or hosted run.
Observed inputs are not exhaustive: discovery, absent candidates,
compiler subprocesses, linker and runtime dependencies need separate
evidence. Next capture on a fresh pinned SDK when space permits and
develop package attribution plus closure tests before proposing a new
opt-in fingerprint. No cache-hit savings claimed.


## 2026-12-03 — Fresh pinned SDK dependency evidence using alternate storage

User identified Windows drive free space. Mounted NTFS at
/media/myrqyry/Windows has 616 GiB free, but an isolated probe showed
chmod 0600/0755 both reported 0777; relative symlinks and case-sensitive
names worked. Do not use that mount directly for a Linux SDK receipt
whose verification includes POSIX modes. Used private temporary Linux
tmpfs workspace /dev/shm/obs-ci-sdk-evidence.VxAjHK instead, 31 GiB
available before build; Windows loam-experiments/obs-ci-sdk-evidence.j1iKiI
retains data-only source archive, receipt, dependency JSON, build log
and tar of installed SDK/receipt (mode/link metadata preserved inside
archive). Archive comparison and all SHA256SUMS checks passed.

Actual checksum-pinned OBS 32.2.0 legacy-core sdk-prepare and separate
sdk-verify-installed succeeded, receipts byte-identical. 119 VALID and
0 STALE Ninja records, 784 external files all hashed, 235 local paths,
711 Ninja paths and 73 CMake-cache paths. Inventory digest
525d4700f17cba1b6928082895e4f914863bf653e04cae75c892bc54b21591c6.
RAM workspace approximately 83 MiB; no root storage cleanup, system
mount alteration, dependency install, or guard relaxation. Temporary
workspace is volatile and an SDK restored elsewhere cannot satisfy its
original absolute-prefix receipt. Retained data is diagnostic, not a
portable verified cache. NTFS mount lacks private file-mode enforcement;
use these reports only as local evidence and reverify source/SDK before
reuse. No claim that discovery, absent candidates, linker, compiler
subprocesses or runtime dependencies are exhaustively captured.
Next package attribution and closure tests; keep conservative cache
identity unchanged. No push or hosted qualification.


## 2026-12-03 — Package attribution and actual SDK syscall observation (#13)

Added sdk_dependency_packages.py and sdk_dependency_trace.py as explicitly
non-authoritative diagnostics. Exact current dpkg file-list membership
for observed and resolved paths, merged-/usr aliases, multiarch/multiple
owners, missing-list and unattributed counts, inventory digest validation
and before/after dpkg status hash. Trace reader limits input size/count
and recognizes successful absolute fd opens and absolute execve from
trusted per-PID strace output; no claim of complete trace parsing or
consumed dependency closure. No change to cache keys, receipts or callers.

Actual pinned OBS32.2.0 legacy-core metadata inventory: all 784 files
attributed, 127 distinct package owners, 72 paths with multiple owners,
5198 installed packages, 2 missing package lists. dpkg status matched
original SDK receipt. Separate fresh pinned SDK prepared under strace in
/dev/shm/obs-ci-sdk-evidence.VxAjHK/trace.UAJhWW, exact receipt reverified.
1398 per-PID logs; 1598 currently regular external observed paths, 416
owners, 323 additional owners not in metadata inventory (union 450),
4 unattributed paths, including local libobs pkg-config metadata and
system loader/package metadata. Actual cc1, cc1plus, collect2 observed.
Trace also includes CMake/pkg-config discovery reads, not necessarily
linked dependencies. Skips: 6352 scratch, 151 pseudo, 22 non-regular.
Reproduced both trace reports byte-identically via new scripts. Raw
compressed trace, reports and verified receipt/build log retained on
Windows in prior evidence directory, TRACE-SHA256SUMS verified.
No root-space cleanup or system changes.

RED missing commands. GREEN 5/5 dependency evidence tests (actual
CMake/Ninja fixture, real dpkg attribution and unowned path, tampered
inventory rejection, literal/multiarch/alias test, trace parsing and
attribution), 30/30 workflow, 5/5 workflow audit, static policy clean.
Logs /tmp/obs-ci-deps-package-*.log. No hosted run or push.
Next: classify actual compiler/linker discovery vs incidental accesses,
account for negative lookups and search paths, test dependency closure on
clean runner. 127 observed package owners demonstrably insufficient as a
cache identity. Full conservative package fingerprint stays in effect.


## 2026-12-03 — Classify SDK trace roles and negative lookup evidence (#13)

Optional --roles on sdk_dependency_trace.py records explicit per-PID
execve role transitions, successful open access modes, absolute
ENOENT/ENOTDIR candidate paths, and unknown/unsupported counters.
No fork inheritance guesses or relative failed-path resolution.
Roles are executable-name heuristics, not consumption or isolation
proof; read-only discovery may be significant. Default trace inventory
reproduced byte-identically. No changes to SDK fingerprint or receipts.

Reprocessed the actual pinned OBS32.2.0 trace: 1598 external files,
805 discovery, 724 compiler, 67 linker/assembler read-only paths
(overlaps); 772 discovery-only read paths. 83 distinct package owners
among compiler/linker read-only paths (36 compiler, 52 linker);
2349 absolute failed-open candidates: 2075 compiler, 77 linker, 197
discovery. 153 unresolved negative opens, 51269 excluded negatives
(scratch/pseudo), 533 other/unsupported opens, 1380 exec transitions.
Inventory digest 53d434af2adfb67f563f2c71d961d530a33c7c2578e83fda9a780fd5c7abdbe7.
Role report retained in Windows evidence directory with verified
ROLES-SHA256SUMS.

RED missing --roles. GREEN 7/7 dependency tests including real GCC/
strace experiment: adding an absent earlier include candidate changed
program exit code 7 to 9 while original header SHA-256 remained equal.
30/30 workflow, 5/5 workflow audit, static policy clean.
Logs /tmp/obs-ci-role-*.log. No system changes or hosted run.
Current evidence argues against positive-file-only scoped identity.
Still need non-open discovery operations, directory/search resolution
and clean-runner closure comparisons for a safe scoped key.
Recommend advancing compiled engine cache (#14) next while preserving
this research; no push or caller migration.


## 2026-12-03 — Opt-in compiled Linux engine bundle cache (#14)

Added linux-engine-cache=false default; plan requires pinned caller
engine. Cache eligible only GitHub-hosted Linux default-branch push/
workflow_dispatch. Key v1 binds exact revision, target, lock, image
identity, Rust/Cargo, compiler/linker versions, OS/dpkg hashes; clean
checkout required, missing image/recognized Cargo or compiler override
skips cache. Only engine-bundle executable/receipt, exact restore no
fallback, verify before reuse or save, unchanged same-run artifact
transport. Reject corrupt/non-exact/preexisting bundle; disable cache
for cold recovery. Cache trust remains caller default-branch writers
and hosted image; receipt not cryptographic provenance. No cross-repo
cache, no Windows/macOS cache, no caller migrations.

RED contract missing opt-in. GREEN 31/31 workflow contracts, 8/8 engine
bundle tests including key stability/image drift/override/dirty refusal,
actual warm hit with cargo sentinel, corruption/partial/missing and
preexisting refusal, 5/5 workflow audit, static policy zero findings.
Actual clean pinned b81b72f checkout in Linux tmpfs:
  /dev/shm/obs-ci-engine-cache-proof.ROgYTn
Executed exact new workflow key + compile/verify blocks, offline Rust
1.93.1, synthetic image and cache outputs, 8.071s cold release compile/
pack/verify, 0.033s warm verify, 0.053s key, 2938638 bundle bytes.
Identical cold/warm executable, warm --version succeeded. Not a hosted
cache benchmark, no network transfer measured. Windows evidence folder
engine-cache-proof contains logs, receipt and measurements with checksums.
No actionlint binary available; hosted action/service and runner-expression
qualification still pending. No publication or caller migration. Next
#16 Linux-first qualification gate design, preserving selected matrix
coverage and avoiding expensive jobs only on explicit opt-in.


## 2026-12-03 — Opt-in Linux-first qualification (#16)

Added linux-first=false default. Pinned caller-only option requires
at least one selected Linux row. Original plan matrix/engine set and
package pattern retained; partition Linux rows and their single engine
producer from remaining rows/engines, preserving coverage and avoiding
duplicate artifact names. Baseline job definitions share exact original
steps/env via YAML anchors/aliases (GitHub Actions documentation
confirms anchors and job if evaluation before matrix expansion).
Remaining engines and builds require baseline success when enabled.
Linux-only plan skips empty remaining jobs; collector requires success
of all scheduled phases, still audits entire original planned matrix.
Default parallel path remains with explicit skipped baseline guard;
un-pinned native callers still skip engine jobs. No caller migration.

RED contract lacked linux-first. GREEN 33/33 workflow tests: full,
Linux-only, OBS32-only, filtered OBS33 selection, invalid/pin/no-Linux
rejection, disjoint exact partition, shared steps/env, actual job
condition boolean truth table covering success/failure/cancellation/
unexpected skip, Linux-only collection and legacy no-engine path.
8/8 engine bundle, 6/6 qualification (real local collector fixtures),
5/5 Rust parity, 5/5 workflow audit, static policy zero findings.
Evidence /tmp/obs-ci-linux-first-*.log. Conditions exercised locally,
not an Actions scheduler emulator. No hosted pilot or push. Baseline
job IDs differ; review required checks/external job-ID consumers before
enabling. Full green runs may have longer critical path; nine non-Linux
jobs avoided on failed full-profile baseline, not measured CI savings.
Next #1/#88 catalog and capability negotiation; preserve support and
existing pins, then #25–29 static ABI and #47 cross-platform tests.


## 2026-12-03 — Embedded OBS catalog and versioned engine capability gate (#1/#88)

Canonical scripts/obs-catalog.json records existing source pins, native
dependency dates, Linux recipe pairs, caller default recipes, layouts
and eight production rows. Rust SDK plan, matrix and module inspection
consume embedded catalog; historical 33.0.1 remains SDK-only.
sync_catalog.py check/explicit --write regenerates matching native
pin JSON, inline workflow rows and Linux shell bootstrap/driver
projection. No new loader requirement for old pinned engines.
Workflow selector sets derive from catalog rows. Fixture-specific
source-host semantics and remaining Python layout logic deliberately
unchanged. All four old SDK recipe SHA-256 values preserved exactly;
no SDK support expansion or receipt format change.

New catalog and capabilities CLI JSON schema 1. Versioned capability
names describe implemented CLI contracts, not actual hosted/runtime
qualification. Optional required-engine-capabilities workflow input
requires full pinned caller engine, validates syntax/duplicates and
runs verified bundle's capabilities --require after compile/reuse and
before cache save/artifact upload. Empty default keeps old pin path;
unsupported or old CLI fails closed when requirements requested.
Shared baseline aliases automatically inherit gate.

RED missing commands/projection. GREEN 10 Rust unit + 21 CLI tests,
34 workflow contracts including disposable drift detection/regeneration,
9 engine transport tests including actual verified binary capability
success/unsupported/tampered refusal, 5 Rust parity, 6 qualification,
5 build receipt, 5 workflow audit, 7 native caller, fmt/clippy/build
locked offline Rust1.93.1, static policy clean. Evidence
/tmp/obs-ci-catalog-*.log. No hosted run, push, or caller migration.
Catalog consolidation partial for other Python fixture/runtime/install
layout logic. Capabilities are not platform availability promises.
Next #25–29 static ABI inspection; #47 native CTest parity separately.


## 2026-12-03 — Linux ELF ABI evidence (first slice of #25–29)

New opt-in inspect-elf-abi command and inspect-elf-abi-v1 capability.
Shared archive/layout capture and existing native module validator,
unchanged inspect-module receipt. Separate schema-1 report of undefined
global/weak dynamic symbols, GNU version requirements and per-import
associated version libraries, SONAME, RPATH/RUNPATH. Missing version
sections advertised by dynamic tags, inconsistent lengths/counts and
unknown version indices fail closed. Additional 250k symbol and 32 MiB
import/version string budget (not complete hostile parser bounds).
No runtime execution, resolver, SDK symbol compatibility claim or
mandatory gate. Linux x86-64 only; PE/Mach-O extended reports pending.

RED real C linked version-script fixture missing CLI. GREEN fixture
verifies custom EXAMPLE_1.10 provider, GLIBC puts, unversioned weak
optional import and RUNPATH, unchanged nested old receipt, missing
version section refusal. Real OBS32.2.0 pinned SDK C module compiled
and inspected: 6 imports and libobs.so.30 exactly matched readelf.
Read-only copy of actual installed Aftermarket binary (module-only
fixture archive, not distributable) matched readelf for all 2133
imports (5 weak), symbol versions and 11 direct libraries. Highest
numeric observed versions GLIBC_2.38, GLIBCXX_3.4.29, CXXABI_1.3.9,
Qt_6.4; not a complete runtime floor. No OBS start/install changes.
Reports and small SDK fixture archive preserved on Windows under
prior evidence directory elf-abi-proof, checksum verified; raw
Aftermarket copy remains temporary.

32 Rust unit/CLI tests, 5 parity, 6 qualification, 9 engine bundle,
34 workflow and 5 workflow audit tests passed; pinned Rust fmt/clippy/
build locked offline, static policy clean. Evidence /tmp/obs-ci-elf-*
and /dev/shm/obs-ci-elf-proof.ihGqIg. No hosted run, push or caller
migration. Next version-aware explicit SDK/provider export comparison,
numeric runtime version policy (opt-in), then PE/Mach-O extended
reporting and #47 cross-platform CTest parity. Keep diagnostics
distinct from runtime loadability.


## 2026-12-03 — Explicit ELF provider comparison (#25–29 continued)

Added compare-elf-providers /path/to/archive --module --obs-version
--provider (repeatable, max 16), schema-1 separate report and
compare-elf-providers-v1 capability. Existing inspect-module and
inspect-elf-abi shapes unchanged. Provider x86-64 ELF ET_DYN, SONAME
must be a direct DT_NEEDED, canonical path/bytes/SHA256 recorded,
duplicate or unrelated SONAME refused. GNU version definitions checked
for count/completeness; visible global/weak/GNU unique exports matched
by name/version, unversioned candidates use unversioned or default
exports. Distinct versioned-match, versioned-missing, provider-not-supplied,
unversioned-candidate, unversioned-unresolved; missing declared versions
reported separately. Diagnostic, not mandatory or runtime qualified.
Explicit files only, no library resolution, relocation/type checks,
transitive dependencies or dynamic loader claims.

RED C version-script fixture missing command; genuine libc provider
initially rejected for valid PT_INTERP (libc also executable), regression
and correction distinguish provider from module validation. GREEN
EXAMPLE_1.10 exact match and wrong EXAMPLE_1.9 same-SONAME mismatch,
missing declared version, libc puts version match, absent provider,
weak unresolved and unrelated module refusal. 32 Rust unit/CLI tests,
fmt/clippy/build locked offline Rust1.93.1; 5 parity, 6 qualification,
9 engine bundle, 34 workflow and 5 workflow audit, static policy clean.

Real pinned OBS32.2.0 SDK receipt reverified; C SDK fixture has 2
libobs candidates/4 unresolved weak imports. Actual installed
Aftermarket copy: first five explicit providers found 262 SDK export
candidates (232 libobs, 30 frontend), 80 exact versioned matches,
1781 absent providers, 10 unresolved unversioned. Expanded to all 11
direct providers (verified SDK + local system libraries): 1861 exact
versioned matches, 269 unversioned candidates, 3 unresolved weak
(_ITM_deregisterTMCloneTable, _ITM_registerTMCloneTable, __gmon_start__),
zero missing declared versions. Not a runtime load test. Reports,
SDK receipt and checksums retained in Windows elf-abi-proof/providers.
Logs /tmp/obs-ci-provider-*.log. No OBS changes or push.
Next: opt-in numeric runtime version policy and Windows PE/Mach-O
extended reporting, then #47 cross-platform CTest parity.


## 2026-12-03 — Explicit numeric ELF version policy (#25–29 continued)

Added check-elf-versions and check-elf-versions-v1 capability, repeatable
--max-version FAMILY=VERSION (1–32 constraints). Explicit selected
case-sensitive FAMILY_ prefixes over declared version requirements;
numeric component comparison with trailing zeros ignored. Fail closed
on absent family, duplicate/malformed limit, nonnumeric selected
requirements, or exceeded ceiling; detailed library-specific errors,
no successful JSON on failure. Separate schema-1 success report binds
unchanged module receipt, ceilings and observed maxima; runtime_qualified
false. No default limits or workflow behavior changes. Does not check
unselected families, transitive dependencies, actual loadability or OS
compatibility; numbers are user-selected policy, not universal baselines.

RED real linked version fixture missing CLI. GREEN EXAMPLE_1.10 vs
1.9 rejection, equal trailing-zero version, duplicate/malformed/absent
family rejection, libc constraint, real EXAMPLE_PRIVATE rejection.
Actual installed Aftermarket copy accepted at GLIBC 2.38, GLIBCXX
3.4.29, CXXABI 1.3.9, Qt 6.4 and rejected at all four lower ceilings
(2.37, 3.4.28, 1.3.8, 6.3) with exact library-specific diagnostics.
32 Rust tests; pinned Rust1.93.1 fmt/clippy/build locked offline.
5 parity, 6 qualification, 9 engine bundle, 34 workflow, 5 workflow
audit and static policy checks passed (local). Evidence
/tmp/obs-ci-ceiling-*.log and Windows elf-abi-proof/version-policy.
No install, hosted run, push, or caller migration.
Next PE and Mach-O extended static reporting; cross-platform CTest
parity remains separate.


## 2026-12-03 — Windows PE import evidence and opt-in debug CRT policy (#25–29)

Added inspect-pe-abi and inspect-pe-abi-v1 capability, separate schema-1
report with unchanged module receipt; ordinary imports by normalized DLL,
named symbol + hint or ordinal-only, recognized runtime/debug CRT DLLs,
subsystem version, explicit delay-import-directory presence. Bounded
file-backed RVA traversal (4096 descriptors, 250k imports, 32 MiB
accounted strings), terminating descriptors/thunks required, independent
library set and import count compared with existing parser. Not a bound
on all parser allocations. Optional --deny-debug-crt rejects recognized
Microsoft debug runtime families and any delay-import directory because
delay imports are not decoded yet. No default gate, no signature,
transitive resolution or Windows runtime qualification.

RED real clang x64 Windows/MSVC COFF + pinned Rust lld linked fixture
missing command. GREEN named/hint and ordinal imports, case-normalized
debug DLL, deny rejection, truncated ordinary directory rejection,
advertised delay-directory report and fail-closed policy, runtime DLL
name unit cases. Native Windows fixture extended for future hosted run.
No new compiler installed. Retained Streaming Media Source OBS32.2.0
and OBS33.0.3 Windows CI packages inspected under actual module identity
obs-streaming-media (not public artifact name). Each has 1063 unique
imports and 14 direct DLLs, exact name/hint/ordinal/DLL agreement with
llvm-readobj-18, seven recognized release runtime/API-set libraries,
no recognized debug CRT, no delay directory, opt-in policy passed.
Reports saved to Windows elf-abi-proof/pe-abi, checksummed; no source
artifact changes or DLL execution. Local 34 Rust tests, 5 parity,
6 qualification, 9 engine bundle, 34 workflow, 5 workflow audit,
fmt/clippy/build locked offline Rust1.93.1, static policy clean.
Logs /tmp/obs-ci-pe-*.log. No hosted run, install, push or migration.
Next extended Mach-O inspection and universal-slice handling; delay
imports need a separate bounded parser before enabling a complete
debug CRT gate. Cross-platform CTest parity remains separate.


## 2026-12-03 — Mach-O load commands and universal slice evidence (#25–29)

Added inspect-macho-abi and inspect-macho-abi-v1 capability. Separate
schema-1 archive/member report, per-slice size/SHA256, minimum macOS,
SDK version, ordered dependency paths/kinds/current and compatibility
versions, RPATHs, install name, code signature and binding metadata
presence, required exports. Explicit thin ARM64/Intel or universal
(two slices, standard big-endian FAT_MAGIC 32-bit-offset). Bounds,
alignment, overlap, CPU/subtype match, load-command region bounds,
macOS deployment metadata and exports verified independently.
FAT64 unsupported; no import stream decoding (retained macOS builds
use chained fixups), signature/notarization verification or runtime
qualification. No matrix or old inspect-module contract change.

RED real clang/pinned Rust lld Darwin cross-linked fixture missing
command. GREEN thin arm64, universal arm64/x86_64, deployment/SDK/
RPATH, wrong target, CPU mismatch and overlapping ranges rejected.
Four retained Streaming Media Source macOS CI artifacts (OBS32.2.0
and OBS33.0.3 x arm64/x86_64): each declared minOS13.0 SDK26.5,
15 dylib dependencies, one RPATH, signature and chained-fixups
commands present; dependency paths, RPATHs, deployment/SDK and
presence flags matched llvm-objdump-18. Temporary llvm-lipo-18
universal OBS32 pair preserved both original slice SHA256 values.
Not a release package or actual macOS load test.
Evidence /tmp/obs-ci-mach-*.log, /dev/shm/obs-ci-mach.zmKRqQ and
Windows elf-abi-proof/mach-abi. 35 Rust unit/CLI tests, 5 parity,
6 qualification, 9 engine bundle, 34 workflow, 5 workflow audit;
pinned Rust fmt/clippy/build locked offline and static policy clean.
No hosted run, install, push or migration.
Next #47 native cross-platform CTest parity. Remaining ABI followups:
bounded delay-load and chained-fixup import decoding, stricter path
policy and actual platform signature/runtime verification.


## 2026-12-03 — Opt-in native CTest parity (#47)

New cross-platform scripts/native_ctest.py run/verify for configured
build tree, explicit configuration and floor. Fresh report directory,
CTest JSON inventory, actual unfiltered CTest execution, JUnit names
exactly match unique registered names and all status=run with no
failure/error/skipped, hash-bound CTEST.json only after successful run.
No stale reuse, absent/empty/too few/disabled/failed/mismatched config
refused. Single configuration must match CMAKE_BUILD_TYPE, multi
configuration must contain requested configuration. 16 MiB evidence
read limits, 60s discovery/900s execution deadline, default per-test
timeout 120s. No package provenance or runtime-qualified claim.

Optional native-minimum-tests=0 default, positive requires pinned
caller and selected non-Linux leg; native_caller runs RelWithDebInfo
CTest after build/before install. Workflow re-verifies exact report
before handoff, separate attempt-specific evidence artifact only if
upload-artifacts. Old pins/custom caller without evidence fail when
opted in. Linux test hooks, existing minimum, package inventory and
static collector unchanged. Caller owns enabling tests and required
DLL/framework paths/display setup. Raw reports contain potentially
private paths, args or output; review before upload. No automatic
caller migrations. Own four-host contract matrix includes new tests.

RED missing runner/workflow input; real single-config Release was
incorrectly accepted as RelWithDebInfo before cache check, regression
now passes. Actual fresh CMake C executable linked to verified pinned
OBS32.2.0 SDK: Ninja single and Ninja Multi-Config each ran two tests
(libobs version and exact config), both reverified. No OBS frontend
started. Local tests: 7 native caller, 3 native CTest (multiple real
fixture variants), 35 workflow, 5 workflow audit, 5 build receipt,
6 qualification, 9 engine bundle, 5 Rust parity; static policy clean.
Evidence /tmp/obs-ci-native-ctest-*.log, /dev/shm/obs-ci-native-ctest.wxIvJI
and Windows native-ctest-proof. Hosted Windows/macOS execution pending;
no push/install or production caller changes. Next finish CTest
evidence integration for caller-specific environments and hosted pilot
when authorized, or advance #53/#57–63 runtime registry/lifecycle.


## 2026-12-03 — Typed headless OBS registry observation (#53)

Extended trusted isolated Linux runtime_smoke worker with seven
registry enumerations (source/input/filter/transition/output/encoder/
service), before/after/delta, typed --registry-id KIND=ID requirements,
source display names and numeric output flags; preserves --source-id
and existing receipt fields. At least one explicit requirement; duplicate,
invalid or absent typed registration fails before successful receipt.
Bounded enumeration; newly observed IDs only, no builtin substitution.
No object creation, frontend, audio/video, installed-plugin or hosted
qualification. Real fixture registers input/filter/output, optional
OBS_CI_REGISTRY_SDK test compiles and packages it with Rust CLI,
runs actual isolated libobs and checks wrong-kind rejection.

RED missing registry functions; GREEN all five runtime tests including
real package with explicit OBS32.2.0 library, flags input=2 filter=6,
display names, three typed registrations, shutdown and wrong-kind
negative control. Prior pinned SDK environment receipt re-verification
now fails package_db_sha256 (system packages changed). Did not weaken
the check or rebuild/reuse as a verified cache; exact runtime version
and library bytes hash observed in runtime receipt, prior receipt and
failed re-verification diagnostic retained. Evidence in Windows
runtime-registry-proof, /tmp/obs-ci-registry-*.log. Existing runtime,
install upgrade, installer, workflow, workflow audit, qualification,
Rust parity suites passed; static policy clean. No normal OBS startup,
installation, push or migration. Next #57–63 explicit isolated source
creation/settings/property/update/release checks, then audio/video
fixtures, with no implied frontend or device qualification.


## 2026-12-03 — Explicit private source/filter lifecycle (#57–63 first slice)

Added scripts/runtime_lifecycle.py and optional --lifecycle-plan on
runtime_smoke. Schema-1 bounded plan (16 cases/64 KiB, explicit scalar
defaults/update values and required top-level property names); newly
registered input and optional filter only. Reject video flags because
updates are deferred until a video tick. Private object creation,
default/property observations, actual synchronous update signal (not
just settings merge), updated settings assertions, filter attachment/
lookup/count/parent and removal, strong-reference release, weak expiry
and destruction signal with callback lifetimes retained until libobs
shutdown. Separate lifecycle section with canonical plan SHA256;
existing registry-only path unchanged. No audio/video processing,
nested property inspection, frontend or device qualification. Destroy
signal precedes plugin callback; fixture logs independently confirm
actual update and destroy callbacks and successful shutdown.

RED real fixture missing lifecycle option, then missing plan digest.
GREEN six runtime boundary tests including actual freshly compiled
registry fixture against explicit OBS32.2.0 library, level 4 -> 9 input
and 4 -> 12 filter, attached/detached, update and destroy signals,
expired weak refs, fixture update/destroy log values, nonexistent
required property and wrong typed registration rejection. Prior SDK
environment receipt remains invalid due to package_db_sha256 drift;
no verified cache reuse claim. Explicit libobs runtime version/hash.
Evidence /tmp/obs-ci-lifecycle-*.log and Windows runtime-lifecycle-proof.
Existing install, upgrade, workflow, audit, qualification and Rust
parity suites passed; no normal OBS startup, installed plugin change,
hosted run, migration or push. Next explicit graphics/audio pipeline
fixtures and structured log/error capture; avoid treating source
registration or lifecycle alone as functional media processing.


## 2026-12-03 — Deterministic post-filter source audio (#57–63)

Added optional --audio-plan (exclusive with lifecycle), bounded
schema-1 explicit two-plane input/expected sample vectors, tolerance
and newly registered audio-only input/filter IDs. Uses isolated
libobs audio initialization at 48000 Hz stereo, default object
settings, obs_source_output_audio and actual post-filter capture
callback. Baseline/attached/detached stages require one synchronous
unmuted capture, exact frame count, finite samples, and pointwise
tolerance. Expected response must distinguish from bypass; attachment
and detachment verified. Release references and require normal
shutdown. Report actual samples, max error, planar little-endian
float32 digest, plan digest. No hardware capture/playback requested,
no mixer, monitoring, source-generated audio, latency/buffering,
resampling or performance claims. No change to default registry or
lifecycle path.

RED missing audio option; GREEN real fixture with distinct stereo
vectors, deliberate bad expected sample rejected (no success
receipt), invalid plans rejected, prior lifecycle/registry checks
preserved. Additional 1024-frame x2-channel x3-stage experiment
using real compiled/packaged registry fixture on explicit OBS32.2.0
libobs: all 6144 samples exact, max error 0, baseline/detached SHA
identical, filtered SHA different; gain 0.25; incorrect expectation
rejected at error 0.25. Prior SDK environment receipt remains invalid
(package DB changed); runtime version and libobs SHA observed, no
verified-cache claim. Evidence /tmp/obs-ci-audio-*.log, Windows
runtime-audio-proof. No normal OBS frontend, install, push, hosted
run or caller migration. Next offscreen video pixel measurement,
then structured diagnostic classification.


## 2026-12-03 — Deterministic offscreen video readback (#57–63)

Added runtime_video.py and optional --video-plan, mutually exclusive
with other probe modes. Bounded schema-1 plan specifies newly
registered video input/filter, dimensions 16–512 multiples of 4,
explicit left/right RGBA colors for baseline and filtered image,
integer tolerance 0–8. Expected change must distinguish bypass.
Explicit sibling SDK OpenGL library and data directory, normal
libobs shader lookup (not exclusive asset provenance). Isolated
Xvfb/software OpenGL, private objects, synchronous source rendering
to GS_RGBA texrender, staged readback with stride, compare every
channel of all pixels; clear sentinel distinct from all expectations.
Attachment/detachment checked, hashes/representative colors/errors/
renderer/plan and graphics module digest recorded. Normal shutdown
required. Existing broader rendering_verified=false unchanged.
No asynchronous source, temporal, hardware, HDR, frontend or full
rendering qualification.

RED actual C video fixture missing option; initial real rendering
caught incorrect culling and mirror matrix order, corrected both.
Additional sentinel validation RED/GREEN. Fresh compiled and packaged
video_pattern/video_mirror on explicit OBS32.2.0 libobs + Mesa
llvmpipe LLVM20.1.2, 64x64 red/green -> green/red -> red/green.
All 12288 pixels/49152 channels exact, maximum error zero, both
baseline/detached frame hashes identical and independently checked
against expected raster bytes. Deliberate incorrect expected blue
rejected with error255, no success receipt. Prior SDK environment
receipt remains invalid due to package_db_sha256 drift; explicit
runtime and graphics library hashes observed, no cache verification
claim. 68 regression/contract tests (9 runtime, 2 upgrade, 6 install,
35 workflow, 5 audit, 6 qualification, 5 parity); static policy zero.
Evidence /tmp/obs-ci-video-*.log and Windows runtime-video-proof.
No normal OBS startup, install, push, hosted run or caller migration.
Next structured runtime logs/error classification and lifecycle
failure diagnostics; broader runtime qualification remains staged.


## 2026-12-03 — Structured runtime diagnostics and process deadlines

Added runtime_diagnostics.py atomic worker phase journal, first caught
failure retained through shutdown, bounded streaming combined stdout/
stderr (8 MiB prefix; count/flag/hash/levels on retained log), distinct
process outcomes, parent validation rejection and incomplete-worker
checks. Success receipt binds diagnostics digest; unchanged default
60s worker deadline, explicit 1–300s option. Private process group
terminated on timeout, worker TMPDIR isolated, faulthandler enabled
and RLIMIT_CORE zero. Direct negative signal status distinguished
from conventional wrapper 128+n status (possible only). No warning
severity gate, native backtrace/allocator leak claims, sandbox or
guarantee of cleanup beyond group. Preflight failures may have no
diagnostics. Windows import compatibility retained (resource imported
only inside Linux worker); process tests Linux-only.

RED missing diagnostics module. GREEN actual process success/nonzero/
SIGTERM/timeout/log overflow tests and journal failure preservation.
Real OBS32.2.0 fixtures: registration and video assertion rejected
with exact failure phase; compiled abort fixture exits wrapper 134
with faulthandler Abort, last phase module-init; compiled sleeping
module terminated at explicit deadline, same phase; neither produces
runtime.json. Real registry/lifecycle/audio/video continue passing.
71 local regression/contract tests across diagnostics, runtime,
upgrade, install, workflow, audit, qualification, parity. Prior SDK
package DB drift remains, explicit runtime bytes only; no new verified
SDK cache claim. Evidence Windows runtime-diagnostics-proof and
/tmp/obs-ci-diagnostics-*.log. No normal OBS startup, install, push,
hosted run or caller migration. Next repeated lifecycle leak probes
with meaningful allocation/reference measurements, then consolidated
runtime reports.


## 2026-12-03 — Repeated lifecycle OBS allocation balance

Optional lifecycle plan repeat policy (warmup 1–16, iterations 2–128,
max_allocation_growth 0–10000, max 512 total objects). Explicit
software GL64x64 and audio init enable libobs media/destruction
synchronization; every cycle executes original lifecycle checks and
releases strong/weak refs. Pinned OBS32 source confirms queue wait
returns whether tasks were processed, not success; bounded 16 waits
until no further work observed. bnum_allocs process-wide outstanding
count sampled after each cycle; last warmup baseline, positive growth
checked each measured cycle. Receipt records all counts, peak/final
growth, object count, final iteration case observations, graphics
module SHA and existing plan hash. Default lifecycle unchanged.
Not a general leak detector: counts not bytes, excludes malloc/new
and GPU/OS resources, warmup leaks/offsetting allocations possible,
global/asynchronous activity can affect count. No universal zero
threshold; explicit caller policy only.

RED repeated plan rejected, then initial incorrect queue return
interpretation caught in actual libobs run. GREEN real fixture with
8 measured cycles and negative control (REGISTRY_LEAK_ALLOC bmalloc
per destroy). Expanded OBS32.2.0 experiment 4 warmups +64 measured
cycles, 136 object lifecycles, all counts 2610; zero growth. Leaky
fixture baseline2618, first measured2620, rejected +2, no success
receipt. Prior SDK package DB drift remains, explicit libobs and
graphics hashes, not verified SDK reuse. Evidence Windows
runtime-repeat-proof and /tmp/obs-ci-repeat-*.log.
71 regression/contract tests, static workflow audit zero findings.
No normal OBS startup, install, push, hosted execution or migration.
Next consolidate explicit successful and rejected runtime evidence,
bind identities and diagnostics without overclaiming platform support.


## 2026-12-03 — Explicit consolidated runtime evidence

Added runtime_collect.py schema-1 explicit case manifest (1–128
unique names/direct child directories), exact module/version/target/
archive/libobs/audit engine hashes/mode/plan digest/typed registry
requirements/dependency directory identity. Current worker diagnostics
record these identities on success and failure, with repetition
distinguished from ordinary lifecycle. Collector verifies retained log
digest/size, receipt diagnostic binding, successful completion,
registry expectations and selected probe section/scope/plan digest.
Passed/rejected/missing/invalid separately; all_required_passed only
if every required case passed. Report writes on incomplete coverage
(exit2), invalid manifest/output exit1, all selected pass exit0.
No existing output overwrite, legacy evidence without identity fields
must rerun, no implied interchangeable binary, platform certification,
independent media recomputation or signature/hosted provenance.
No default workflow gate; tests added to shared CI contract suite.

RED missing collector, GREEN synthetic evidence mismatch/tamper/
missing/rejected/duplicate controls and actual isolated lifecycle/
repetition receipt collection. Actual freshly rerun OBS32.2.0 fixture
probes: five selected passes (registry, lifecycle, repetition,
audio, video), four correctly rejected controls (allocation leak,
wrong pixels, abort, timeout) and one missing case. Passing manifest
exit0; mixed manifest exit2 with 5 pass/4 reject/1 missing/0 invalid.
72 local regression/contract tests passed; static policy clean.
Explicit libobs bytes only; prior SDK environment receipt remains
invalid due to package DB drift. Evidence in Windows
runtime-collection-proof; no normal OBS startup, install, push,
hosted execution or caller migration. Next review the completed
runtime qualification sequence against original assessment, tighten
remaining evidence/provenance gaps and choose a real caller pilot
before broader migration.

## 2026-12-03 — Assessment checkpoint and real Streaming Media pilot

Reopened original 100-point architectural assessment
(Pasted text(20261204-001042).txt) and reconciled the 24 local commits
through f1645f6. Numbering correction: #53 is native Windows/macOS
runtime support, still open; typed registry is #57, lifecycle #58,
diagnostics #59/#61 partial, repeated allocation #62 partial and
audio/video #63 narrowly implemented.

High-value recommendation status:
- #13/#83: dependency evidence and exact fingerprint difference
  implemented; dependency-scoped authoritative cache still unsafe
  (failed search candidates and system identity must be accounted for).
- #25–29: opt-in static ABI evidence substantially advanced; delay
  imports, chained Mach-O fixups, portability/path policy, signature
  verification and verified per-version provider catalogs remain.
- #14/#16: opt-in Linux engine cache and Linux-first stage gate;
  hosted validation pending, #15 native SDK cache still open.
- #1/#88: shared catalog and engine capabilities; #2/#3 broader
  workflow/script consolidation incomplete.
- #47: optional native CTest evidence implemented; actual hosted
  Windows/macOS execution pending. #50 audited universal packaging
  job not implemented (inspection is not assembly qualification).
- #57–63: isolated Linux registry, lifecycle, allocation, audio/video
  and diagnostics proven on controlled fixtures; #60 data/locale,
  #53 native hosts, structured native log/error policy, actual
  caller-specific media/device and full shutdown leak tests remain.
- #39 hash-locked tools implemented; #37/#38/#40 signing,
  attestations and SBOM outstanding.
- #52/#67–76 cross-platform managed lifecycle, durability, adoption,
  receipt gates outstanding; existing Linux installer retained.
- #77–80/#84 triage/provenance integration remains partial; explicit
  runtime collector does not merge hosted qualification subsets.
- #17/#30 streaming tar/gzip hash and bounded inspection implemented
  with known parser gaps; ZIP still hash-first. #9/#18/#95
  onboarding, fused/parallel packaging and fuzzing remain.

Real pilot selected Streaming Media Source because retained artifacts
cover the exact eight-leg prior hosted contract. Run 45566510651,
caller 875f6b1bf64b6eee0921ce9503f92041c25c37e8, workflow pin
197937941f13cd2adabd302a19691b44b62b2032, public name
streaming-media-source/module obs-streaming-media, minimum-tests 9.
Current engine collect_caller independently audits all eight retained
packages; historical run attribution is declared, not authenticated.
Actual OBS32 Linux package archive SHA256
1b232ae9250ebb09075a5a8da6ad0e0397cd65cc356cd172d011f4fb221f668b:
784 ELF imports, 11 direct libraries. Isolated real libobs32.2.0
open/init, registered streaming_media_audio and streaming_media_youtube
with expected types/display names, clean shutdown; rerun using
all-eight collector report, explicit runtime manifest accepted.
No playback or object creation: caller depends on ffmpeg_source and
specialized Qt/decoder environment; do not treat bare libobs as full
frontend or actual playback test. No OBS33 library execution and no
Windows/macOS runtime. Prior SDK package DB drift remains; explicit
libobs binary version and hash only, not verified SDK cache.

Actual managed Linux install to new disposable /dev/shm root,
OBS32 legacy -> OBS33 flat -> rollback OBS32, exact file hashes
against actual payload manifests, 3 owned files each, stale binary
removed in both directions, simulated unowned preset retained and
post-upgrade edit preserved. This is file-byte verification, not
OBS33 runtime compatibility or runtime load from installed path.
No real OBS profile touched, no network playback, no caller edits,
no hosted triggers/push. Checksum-bound evidence Windows
streaming-media-real-pilot (both Linux packages retained).
Next: add #60 explicit module asset and locale resolution checks
with real packaged resources, then caller-specific dependency-aware
functional probe. Prioritize immutable evidence identities and
hosted small pilot before broad migration; do not weaken SDK
fingerprint merely to regain cache hits.

## 2026-12-03 — Explicit module resource and locale resolution (#60)

Added runtime_resources.py, mutually exclusive --resource-plan and
resources collector mode. Schema1 locale, explicit relative paths /
SHA256, expected translation keys/values, expected missing paths and
keys. Bounded plan64KiB/128 checks/file16MiB; no path traversal,
absolute or symlink resource resolution. Actual libobs module
lookup APIs, free allocated file paths, true lookup status for
translation not fallback text comparison. Parent snapshots requested
extracted resource hashes/absences before worker and checks again
after successful execution against plan; observed files/sizes/hashes,
locale values and plan digest. Scope is explicitly requested lookup,
not complete locale or shader validation nor translation provenance.

RED missing resource module and package snapshot API; GREEN real
compiled packaged module using OBS_MODULE_USE_DEFAULT_LOCALE,
es-ES Title Hola and en-US fallback Default only, three exact file
hashes and expected missing path/key; incorrect translation/hash,
unexpected present file/key rejected. Snapshot mutation regression.
Actual retained Streaming Media Source OBS32 package resolved both
license resources (35149 and 4683 bytes), matching independent
payload manifest; no en-US locale file or requested key present as
expected. Collector accepted resource case. No positive localization
claim for Streaming Media; no OBS33/native runtime. Prior SDK package
DB drift remains; explicit libobs bytes only. 75 regression/contract
tests, static policy no findings. Evidence /tmp/obs-ci-resources-*.log
and Windows runtime-resources-proof. No installed plugin edits,
hosted run, caller migration or push. Next dependency-aware functional
caller pilot: exact FFmpeg source/runtime availability and isolated
source creation with no network before considering playback.

## 2026-12-03 — Real dependency-aware Streaming Media idle lifecycle pilot

Retained OBS32.2.0 Linux Streaming Media Source artifact from prior
hosted run45566510651 (caller875f6b1bf64b6eee0921ce9503f92041c25c37e8),
exact package payload reverified in disposable rollback root. Actual
system package obs-studio 32.2.0-0obsproject1~noble supplies matching
libobs, libobs-opengl and obs-ffmpeg; explicit /usr/lib/x86_64-linux-gnu
paths, not older /usr/local copy. dpkg -V showed no differences.
Probe compiled against retained OBS32 headers, linked explicitly
against system libobs, runtime checks exact version. This is not a
claim of renewed SDK cache verification. Captured library/module
hashes, package version, source and probe hashes in evidence.

New specialist fixtures/streaming-idle-probe.c, isolated Xvfb/private
HOME/config/cache/data/tmp, software GL64x64 and audio48k stereo.
No frontend startup, no submitted URL; remote requests/recovery/hw
decode off. Negative control without dependency rejected required
ffmpeg_source before caller creation. Real dependency initialized;
both streaming_media_audio and streaming_media_youtube created,
actual caller status procedure returns empty title/error, stopped
state, enumerates exactly one ffmpeg_source child with disabled
mixers, actual child get_duration procedure reports zero, both
weak references expire after source release/queue wait. Clean libobs
shutdown. Initial full strace network syscall run timed out (124)
after Streaming Audio creation; exact cause unknown. Phase-marked
untraced run, five repeat runs and connect-only traced run succeeded.
Connect-only trace observed two AF_UNIX X11 connects, not proof of
network isolation; module initialization did probe VAAPI render
devices and logged unsupported AV1 hardware encoder. No playback,
decoder sample/frame validation, hardware performance or stress
qualification, no generic collector mode or hosted gate. No changes
to actual OBS profile, caller repo, or installed plugins. Evidence
Windows streaming-idle-proof, including unsuccessful trace.
Next: reproduce broad trace timeout with precise phase markers and
separate real local-file decoder playback fixture; do not conflate
idle source lifecycle with streaming or resolver correctness.

## 2026-12-03 — Real local FFmpeg decoder playback evidence

Reproduced previous idle experiment with phase-marked probe and
full strace network tracing in a new private environment; exit0,
both caller source types released and clean shutdown. Initial
timeout did not recur; no causal diagnosis or fix claimed.
Previous trace showed repeated local X11 recvmsg, not evidence
of Internet streaming. Kept both original and latest evidence.

Added specialist fixtures/ffmpeg-local-decoder-probe.c and
reproduction instructions. Actual package-managed OBS32.2.0
libobs/OpenGL/obs-ffmpeg, exact version and SHA256 identities,
software OpenGL, audio48k stereo, fresh local generated FFV1/I420
64x64 30fps + PCM s16 stereo Matroska 2s. Independent ffmpeg
decode matched original YUV and PCM bytes. Direct ffmpeg_source
(no Streaming Media wrapper or URL resolver), source audio callback
checks L=0.25 R=-0.125 within 1e-5, async frame polling verifies
Y=64/192 left/right and U/V=128 in every observed frame; minimum
45 distinct increasing timestamps (not exhaustive decode delivery).
Require exactly 96000 audio frames, 2000ms duration, playing and
ended states, weak expiry and normal shutdown. Three final runs
59/60 observed frames, zero wrong plane values and zero bad audio,
94 audio blocks, 96000 stereo frames each. Wrong luma63 negative
control rejects 120832 plane mismatches, no success marker. All
compiled with warnings-as-errors except deprecated OBS data-path
API. No physical output, hardware decoding/performance or caller
media forwarding/network qualification. FFmpeg init can probe
hardware. No generic runtime mode or workflow changed. Evidence
Windows ffmpeg-local-decoder-proof. Prior SDK cache drift unchanged.
Next: caller-specific safe local-media injection or resolver
fixture via supported API in Streaming Media repository, without
weakening production URL validation or treating direct FFmpeg
playback as caller streaming qualification.

## 2026-12-03 — Real cached-media wrapper playback pilot

Existing TikTok bounded temporary-MP4 route provides deterministic
extractor process seam without changing production code, supported
URLs, TLS or provider validation. Retained OBS32.2.0 Linux hosted
Streaming Media package (caller875f6b1, run45566510651) unmodified,
payload reverified against archive. Matching package-managed
libobs/OpenGL/obs-ffmpeg, private Xvfb/HOME/XDG/TMPDIR. Added
specialist fixtures/streaming-cached-media-probe.cpp and
streaming-cached-extractor.py. Fake yt-dlp only in isolated PATH,
stub deno never required, synthetic approved TikTok URL/metadata,
generated 4s lossless H264 luma pattern + AAC stereo tones.
Actual production metadata parsing, format/host/size validation,
QProcess download, private MP4 cache, decoder update, parent audio
handoff, scene output and EOF. No real extractor/network request.
First positive test returned real audio and EOF but zero matching
video frames: I420 output setup lacked gpu_conversion=true.
Changing probe only restored actual expected luma 64/192 under
Mesa software OpenGL; public-scene diagnostic experiment also
logged double-destroy warnings, final private scene/source does
not. Final two positive runs (one strace connect): each 119
matching 64x64 luma frames (tolerance4), 188/188 accepted stereo
RMS blocks, 192512 audio frames (AAC padding, not exact PCM
delivery), final block RMS .123190/.061635, no nonfinite samples,
4000ms duration, playing/ended, weak expiry and clean shutdown.
Wrong host rejected before download (1 extractor call); wrong
declared size rejected after download (2 calls), both expected
error without matching video/audio or playing. Positive 2 calls.
No temporary obs-tiktok directories remain. Traced connects only
AF_UNIX X11, not network isolation proof. VAAPI initialization
still probes hardware and logs unsupported AV1 encoder.
Manual specialist verification, no generic gate, no new caller
production code, installed plugin modifications or push. Evidence
Windows streaming-cached-media-proof, including failed initial
video measurement. Dedicated Streaming Audio playback, actual
provider network/extractor behavior, waveform accuracy, exhaustive
frame delivery, A/V sync, seek/recovery and current caller HEAD
remain unqualified. Next: choose controlled seek/pause/restart
cases for cached clip and then opt-in native hosted pilot when
authorized; preserve prior qualification scope.

## 2026-12-03 — Cached-media controls through real caller

Extended existing specialist cached media probe and test-only
extractor controls mode; no production module changes. Matching
OBS32.2.0 system libraries and same retained hosted caller875f6b1.
Eight-second H264/AAC clip with distinct luma halves reversed after
4s, keyframes every second. Actual OBS pause/resume/seek/restart/stop
APIs. Three final positive runs: 8000ms duration, pause delta0 and
zero new unmuted audio blocks over500ms after250ms settling, resumed
clock and audio, seek request5500ms from933ms observed5400ms with
reversed rendered pattern and new audio, restart observed200ms with
original pattern and new audio, stopped stable after settling.
Four extractor calls per run (initial resolution and restart);
weak-reference expiry/normal shutdown and no cached MP4 dirs remain.
Negative control same duration/audio but missing reversed luma
pattern: seek clock advanced to6800ms yet seek assertion failed,
exit1, no success marker. Original 4s positive, wrong-host and
wrong-size probes rerun and passed their assertions. Warnings-as-
errors compilation except deprecated data path. Evidence Windows
streaming-controls-proof. No generic CI gate or caller changes,
no physical output or actual provider network/extractor, no
installed plugin modification, no push. Prior SDK receipt drift
and intermittent broad-trace timeout remain unresolved. No claim
of precise A/V sync or recovery under faults. Next prioritize
qualification of a fresh current caller build and shared-engine
hosted integration after explicit publication authorization, rather
than indefinitely extending tests against an old retained package.

## 2026-12-03 — Fresh current Streaming Media caller qualification

Caller clean tracked HEAD758661f (Add native async image input and
worker-decoded media thumbnails); existing untracked
.github/scripts/__pycache__/ excluded using git archive HEAD. Exact
revision in evidence. Fresh tmpfs Ninja RelWithDebInfo build,
matching system OBS32.2.0 libobs/frontend CMake configs and
/usr/include/obs websocket header, /usr/local prefix excluded,
legacy layout, no bundled runtime. Build 47 steps. First orchestration
command finished build but used isolated HOME for subsequent cd;
corrected absolute repo working directory, ran tests on same fresh
build. All 12 actual CTests pass, including async image native
red/blue pixels, failed decode retention, refresh, unload/show,
animated GIF progression and worker thumbnails; CTest evidence
run/verify floor10, no skips. Package via current local engine,
static module/ELF inspection and payload manifest, 5 files
(binary plus 4 license docs), isolated install byte-identical to
staged package. Local one-row receipt uses existing static-audit
schema for harness compatibility; no downloaded or hosted run
provenance asserted. Exact three input IDs newly registered, all four
bundled licenses resolved, absence checks passed, consolidated
registry/resources two cases pass. Native image functional test
uses compiled test target, not packaged image source rendering.
Real packaged caller idle probe with system FFmpeg child passed
both input types and weak expiry/shutdown. Original cached 4s
positive (119 luma frames,188/188 accepted audio blocks) and wrong
host/size rejection controls passed. Three 8s control runs passed:
pause delta0 and no new audio, resume, seek933->5400ms with
reversed pixels, restart200/233ms with original pixels, stop.
All expected extractor call counts, no leftover temp MP4 dirs.
No real provider/network playback; fake extractor only private PATH.
Exact local package and runtime hashes, CTest evidence and logs
preserved Windows streaming-current-caller-proof. No caller
production changes, real install, push, hosted job, SDK cache
reverification or Windows/macOS/OBS33 runtime claims.
Shared engine local 30 commits before this checkpoint; hosted caller
still pinned197937941f13cd2adabd302a19691b44b62b2032. Next
prepare a narrow opt-in hosted pilot plan and review publication
boundary with user before triggering; avoid broad caller migration.

## 2026-12-03 — Hosted pilot preflight and caller notice regression

Read actual run46664104351 (HEAD758661f; old pin1979379).
All eight jobs executed steps; Linux32/33 failed immediately
after install of new MingCute notices (Linux32 explicitly 12/12
CTest pass), Windows32/33 explicitly rejected two unexpected
notice files, all four macOS legs green but CMake resource list
omitted notices. Actions enabled, both repositories public;
current spending/runner eligibility not established by historical
success. No budget-blocked conclusion or new hosted run.
Caller commit b14e2a2a96680359b915fb78d843bcf588b520b1 fixes exact
notice validation across all three OSes, adds Mac bundle resources.
RED 8 layout subcases, GREEN 9 native verifier tests; synthetic
Windows/Mac layouts, mocked Mac architecture commands only.
Actual complete caller Linux verifier against explicit retained
OBS32 SDK bytes (prior SDK cache receipt still invalid) and pinned
websocket header: all12 CTests, payload, dependency checks,
checksum/extraction pass. Actual current shared workflow embedded
planner selects exactly one Ubuntu24.04/OBS32.2.0 leg, checkout
preflight passes, exact handoff step renamed/audited real package,
Rust module inspection accepted. 35 workflow tests, zero audit
findings. Evidence Windows streaming-hosted-preflight-proof.

Prepared fixtures/streaming-hosted-pilot.yml (inert draft, not
installed workflow). The old production pin does not support
profiles; use full immutable local shared commit
82f5fd2fd93769d415d9450017ffea1ada2a7486. When authorized,
check remote branch existence and eligibility first, publish
shared commit to isolated ci/qualification-pilot ref (main stays
unchanged, no PR). Create disposable caller branch from b14e2a2,
copy draft as .github/workflows/qualification-pilot.yml and commit,
push only that ref; existing caller CI push branch allowlist
does not include it, so only new pilot workflow runs. No PR or
default branch push. One plan job and one native Linux build,
no engine transport/cache/new pinned caller adapter, source
package, release or publication of binaries outside temporary
test artifact. Stop on failed run, inspect actual logs, download
exact artifact and independently audit/load/test before expanding
to OBS33 or Windows/Mac. Subsequent explicit pinned caller
adapter pilot needed for new engine/cache/collector gates. No
claim all 31 prior engine changes qualified. No push or branch
created in either repository, existing untracked caller pycache
untouched. Await explicit publication authorization.

## 2026-12-03 — Authorized isolated hosted qualification launched

User explicitly authorized the two isolated pushes. Actions enabled,
both repositories public; billing endpoint returned 404/missing user
scope, no auth scopes changed and eligibility remains unconfirmed.
Published shared ci/qualification-pilot at exact approved workflow
pin 82f5fd2fd93769d415d9450017ffea1ada2a7486. Caller branch created
in separate worktree from b14e2a2; pilot-only workflow commit
177dfac91e78e01082bc5c305be5fbfe254e4f71 pushed to matching branch.
Verified remote refs: default shared main d6f3a2e, caller master
758661f unchanged. No PR, release, cache mutation or wider migration.
Caller hosted run47264390198:
https://github.com/myrqyry/streaming-media-source/actions/runs/47264390198
Initially queued; no hosted pass yet. Next inspect actual job
conclusions and steps, download exact artifact on success and audit
against the selected module/OBS layout; isolated runtime probes
before expanding qualification. If blocked/fails inspect reason,
do not automatically rerun. Local caller worktree at path recorded
in /tmp/obs-ci-hosted-launch.path (tmpfs); branch commits durable.

## 2026-12-03 — Hosted Linux OBS32 pilot passed and artifact qualified

Run47264390198 completed success, actual plan and Ubuntu24.04
OBS32.2.0 native build jobs green, all unselected/engine/cache/
collector legs skipped as intended. Exact caller177dfac and shared
pin82f5fd2. Actual hosted logs 12/12 CTests, package verification
and artifact upload. Artifact15808825095 independently downloaded
by exact run/name; SHA256SUMS verified, local collector selected
one linux-obs32 row; ELF inspection and payload manifest verified
binary plus all four notices. No claim of hosted engine execution,
native CTest receipt or cryptographic provenance from log alone.
Matching local system libobs32.2.0 loaded exact downloaded package:
three expected inputs registered, four license files resolved and
two absence checks passed, consolidated registry/resources 2/2.
Installed only into disposable root, all five payload hashes exact.
Actual hosted module passed FFmpeg-dependent idle lifecycle for
both streaming inputs; cached MP4 wrapper positive 119 matching
luma frames,188/188 audio blocks,192512 stereo frames,4000ms EOF.
Bad host and size rejected; controls start/pause/resume/seek/
restart/stop pass, pause delta0/audio delta0, seek933->5400ms,
restart200ms and reversed/original frame content. All expected
extractor calls and no leftover temporary cache directories.
Checksum-verified evidence Windows streaming-hosted-qualified-proof.
No actual provider networking, OBS33/native Windows/macOS runtime,
packaged async image render, full AV sync or SDK cache qualification.
No additional push, release, actual install or default branch change.
Next logical step: explicit pinned caller adapter pilot or broaden
native matrix with authorization; current pilot only validates native
Linux path. Do not treat this as qualification of all shared changes.

## 2026-12-03 — Pinned shared-engine adapter preflight

Prepared separate local caller branch ci/shared-engine-pilot from
b14e2a2; commit9859a51 adds narrow ci-verify.sh, negative-input
test and branch-only workflow. Exact already-published pin82f5fd2,
single Ubuntu24.04/OBS32.2.0 leg, caller driver, three required
capabilities catalog/inspect-module/archive-audit v1, retry-safe
engine/package artifact names and independent qualification collector.
Both caches disabled; retain caller's already-hosted-qualified
native SDK bootstrap and complete verifier, not replace with generic
SDK recipe or package gate. Explicit local SDK override rejected on
hosted runners. No new engine download/build inside caller adapter.
Adapter fails out-of-scope target/module/identity/test floor/cache/
pin/host override; 10 negative subcases pass after RED missing adapter.
Actual offline locked release build at pinned detached checkout,
real pack/verify/select and byte-identical restore into separate
consumer checkout; corrupted bundle rejected. Actual workflow plan
and checkout preflight pass. Local complete caller build via restored
engine and explicit retained OBS32 SDK (old receipt drift remains,
no hosted SDK/cache claim): 12/12 CTests, five-file exact payload,
module inspection and actual shared artifact handoff passed.
Local collector selected one planned row; caller revision and
local attempt1 supplied, no hosted run identity. Real libobs resource
probe registered all three IDs, four license bytes verified, clean
shutdown. Bundle9/workflow35/collector6 regression tests passed
after building required debug executable (initial test failure
was missing target/debug executable, not engine transport defect).
Evidence Windows streaming-shared-engine-preflight-proof.
No new push, installed plugin changes, default-branch change or
hosted run. Shared engine revision is already published on
ci/qualification-pilot; no additional shared push needed.
Next: publish only caller ci/shared-engine-pilot after authorization,
check runner eligibility/annotations, observe plan/engine/build/
collector steps, download and audit actual artifacts on success.
No broader platform migration or default branch changes implied.

## 2026-12-03 — Isolated shared-engine hosted pilot launched

Continued the approved narrow qualification effort with the caller's
separate ci/shared-engine-pilot branch, exact commit
9859a518b85342c0a1e973df8aaa20e6c2f42aed. Rechecked local preflight
receipts, clean caller worktree, existing immutable remote shared pin,
absent new branch and Actions enabled. Pushed only caller pilot ref.
Remote shared main d6f3a2e and caller master 758661f unchanged;
shared qualification branch remains82f5fd2. No new shared push,
PR, release, caches or production migration. Run47265995172:
https://github.com/myrqyry/streaming-media-source/actions/runs/47265995172
Initially in progress; hosted qualification not yet established.
Billing access limitation unchanged. On completion verify actual
plan/engine/build/collector jobs, download exact engine/package/
qualification artifacts, validate pinned engine receipt and package
hashes, independently audit and exercise actual downloaded module.
Stop on failures/eligibility blocks, no automatic retry.

## 2026-12-04 — Hosted shared-engine qualification passed; documentation refresh

Run47265995172 successful plan, Linux shared-engine producer, Linux
native caller and independent collector. Caller9859a51, shared pin
82f5fd2; all12 hosted CTests passed. Downloaded exact engine artifact
15808134985, package15808916483, report15809495987. Verified actual
engine receipt (revision/host/lockfile/toolchain/size/hash), required
capabilities and package checksum. Named local re-audit initially
differed only in artifact-name metadata and matrix-cross-check flag;
replayed actual flattened singleton and planned matrix, reproduced
entire hosted parsed report exactly. Static audit remains static.
Exact downloaded package loaded in private matching system libobs;
all3 registrations, all4 licenses, install hashes, idle child lifecycle,
4s cached wrapper playback 119 luma frames/188 matching stereo blocks,
host/size negative controls, pause/resume/seek/restart/stop and temp
cleanup pass. No real provider or frontend qualification. Evidence
Windows streaming-shared-engine-qualified-proof. Prior SDK cache
environment drift remains. No cache enabled in hosted pilot.
README updated stale claims and documentation links; new CHANGELOG
and docs/QUALIFICATION.md consolidate evidence and remaining work.
Historical ACTIVE_WORK retained; current status linked at top.
Pre-push Rust fmt/test/clippy/build locked offline, all Python suites,
catalog and policy checks run. Initial format failure missing gersemi
resolved by installing exact hash-locked wheels in a temporary venv;
SDK dependency trace tests initially failed because TMPDIR was
/dev/shm (intentionally excluded by diagnostic trace policy), passed
with normal /tmp. Optional TSan negative control not enabled.
User explicitly requested documentation and push shared main; no
production caller migration, release, or extra caller branch push.

## 2026-12-04 — Shared native test infrastructure / Unscene consumer

Unscene PR #3 run47465563354 confirms both Linux legs pass, Windows row
tests now pass, four macOS jobs collide with renderer dSYM files, Windows
canvas fails locating effects (upstream check_path concatenates path + name
without a separator), and Windows inspector still exceeds viewport.
Centralize native renderer targets, exact Release output discovery, canonical
slash-terminated core data path, Qt/SDK subprocess runtime environment and
standard CMake stage/notice verification in existing native_sdk/native_caller
adapters. Opt in through GRAPHICS_TESTS and native CTest floor. RED missing
shared functions; GREEN 9 native caller, 3 native CTest, 35 workflow tests.
No broad caller migration or hosted claim. Pilot Unscene with preserved full
matrix, source archive and exact payload. Maintain flat legacy Linux archive
contract until shared Rust packaging supports it without changing layout.

## 2026-12-04 — Native hosted evidence and standard Linux adapter

Unscene run 47468234932 at caller 0c78356 / engine 4664574: four shared
engine producers passed; Linux 2/2, macOS ARM/Intel 4/4 passed; both
Windows legs passed actual canvas/row tests but failed only wide-font
inspector (322 > 276). No renderer/runtime setup failure remains in the
eight-row run. Added standard_linux.py for simple CMake callers, sharing
SDK, CTest, exact payload staging, Rust pack/readback and source audit.
Explicit flat legacy Linux layout preserves current archive member names;
ELF dependency/export checks are performed on staged module, not the
enclosed-layout archive inspector. RED missing flat layout/source helpers,
GREEN 13 adapter tests incl real Rust pack/source cross-audit and 3 CTest
runner tests. Host qualification of new adapter remains distinct.

## 2026-12-04 — Coordinated consumer migration

Latest Unscene hosted run 47469679155: all four shared engine producers,
both standard Linux legs and four macOS legs passed. Windows inspector
remains the only failure (279>276); no shared infrastructure failure.
Audit identified old per-leg engine transport, duplicated SDK bootstrap
and test execution across consumer repositories. Move reusable staged
module test execution (exact selected names and evidence, explicit env)
and isolated pinned native library search paths into shared engine for
OBS starter. RED missing API; GREEN 4 native CTest and 14 native caller
contract tests. Do not overwrite other active branches, preserve native
tests, source and asset policy, and qualify candidate pins before merge.

## 2026-12-04 — Specialized shader consumer migration

Extend standard Linux caller with validated RelWithDebInfo selection,
post-stage plugin-owned functional gate and custom committed-source exporter.
The shared engine continues to own SDK/build/stage/pack/inspect and source
manifest cross-audit. Ordinary CTest path unchanged. RED missing interfaces;
GREEN 16 adapter cases including actual Rust archive/source audit, 4 CTest
and 35 workflow contracts. Preserve HyperShader shipped-effect render audit
and EmuLens required GPU cases + existing optional Python-only skip; retain
legacy OBS31 baseline workflows separately.

### Consumer verification and continuation

HyperShader candidate ac1f618 and EmuLens d0d1cec both pin d97fd3f.
Local actual OBS32.2 SDK builds through standard Linux entry: HyperShader
51/51 shipped effects rendered, 202 binary payload hashes; EmuLens 55
executed tests passed of 56 (existing optional PythonIntegrationTest
skipped), 76 payload hashes, all required GPU cases and source privacy
checks. Both Rust source/binary cross-audits passed. GitHub qualification
runs 47473297228 and 47473332536 launched on dedicated branches, not main.
EmuLens initial dispatch rejected a leftover placeholder pin, corrected
before second dispatch; floor remains 56, not stale assertion 54.
Starter run 47472424690 passed all three OBS32 native legs. Frame Rot
47472431488 seven plugin legs passed, Intel macOS OBS33 pending at check.
Sight run 47472427774 revealed plugin source portability errors before
CTest: macOS 13 deployment target cannot use floating-point from_chars
introduced in macOS 26; MSVC rejects GNU visibility attribute in
fast-face-detector.hpp. Fix source with portable regression and rerun
without changing deployment target or test coverage. Unscene Windows
inspector remains 279>276; do not classify these as engine failures.
Remaining consumers: HyperDSP, Timeline, Aftermarket (active edits in
original worktrees), URLSource, Retro Effects, Streaming Media, Sound,
Chatterino12, ShaderFilter. Work in isolated qualification branches;
retain baseline workflows and specialized test/packaging policy until
replacement is qualified.

## 2026-12-04 — DSP and Qt consumers

Frame Rot candidate 47472431488 passed all eight plugin legs.
Add shared Qt function-report gate (not outer CTest count), bounded
per-test timeout and post-archive runtime callback to standard Linux
caller. RED missing functions; GREEN 5 CTest/Qt and 17 adapter
regression tests, 35 workflow contracts. Use isolated worktrees from
remote main for HyperDSP, Timeline, Aftermarket, preserving local
feature work and existing PRs.

### DSP/Qt qualification results

Shared engine candidate `47121f8` pushed. Timeline `a032bd7`: actual local
OBS32 build, 141/141 Qt functions, 3-file verified package; hosted run
47474411845. Aftermarket `25fb9b6`: 57/57 CTests and 4-file verified
package, extracted restart helper executable mode and notices checked;
hosted run 47474494196 (cache still enabled; local explicit SDK run is
not cache qualification). HyperDSP `55337be`: all 68/68 exact inventory
CTest cases pass, real extracted speech runtime and LADSPA catalog/scanner
and effect CLI pass, 11 presets checked, 392 source/binary payload hashes
cross-audited; hosted run 47474677471. All candidates pushed; no merges.
Original HyperDSP and Timeline feature worktrees and Aftermarket local
commits untouched. Frame Rot, HyperShader and EmuLens complete hosted
8/8 at their respective pins; starter 3/3 OBS32 native. Sight and Unscene
source portability/inspector issues remain. Next: URLSource, Retro Effects,
Streaming Media, then Sound/Chatterino12/ShaderFilter, with exact consumer
policies preserved.

## 2026-12-04 — URLSource, Retro Effects, Streaming Media

Shared engine `d7d358f` adds bounded native CTest timeout hook; 18 adapter,
5 CTest/Qt and 35 workflow regressions pass. URLSource private development
candidate `344803b` based on PR #1 head `93496f0`: verified shared checkout,
transport, SDK cache and missing JSON include path fix; actual local OBS32
HTTP/TLS, worker-state and snapshot gates all pass and 3-file package
inspected. Pushed only to private dev remote; public branch already uses
shared transport/cache and is unchanged. Hosted 47476282381.
Retro Effects `35aa9c6` from public main: shared named CTest evidence
retains exact glyph atlas gate, SDK cache, separate codec/release workflows.
Local 25/25 incl real renders, 36 assets, 38-file inspected package; hosted
47476364747. Initial gh dispatch selected fork upstream; corrected using
explicit repository.
Streaming Media `d7e6562` on top of local notice fix b14e2a2: remove five
duplicate SDK/build/test scripts, use standard Linux and native adapters,
12 Linux and 11 native minimums, actual Linux async-image gate, preserve
60/90s timeouts, four license notices, public package name and native
module identity. Local `027bc63` clean OBS32 build 12/12, 5-file archive
inspected. Follow-up refactors pure pin selection after pre-push policy
rejected mock import; real downloads verified both OBS version digests
and configure options at final revision. Hosted 47476415439.
All three candidates pushed, no merges/releases. Local tests used existing
pinned SDK, not hosted cache evidence. HyperDSP first attempt failed at
Intel Mac engine artifact upload ENOTFOUND before plugin jobs; failed-job
rerun requested, attempt 2 queued. Timeline run 47474411845 Linux OBS33
failed inside Qt testMacroStripBlankAreaAddMenu (300s Qt timeout,
109 passed); source-level test issue to investigate, not shared engine
transport failure. Aftermarket 7/8 legs passed at check. Next: Sound,
Chatterino12, ShaderFilter; revisit outstanding native failures and
qualify/publish migration PRs without merging until justified.

## 2026-12-04 — PR review and failure follow-up

Audited eight open migration PRs, addressed all 27 outstanding threads
and confirmed zero unresolved threads on the eight PRs at last check.
Shared engine PR #4 `07029c5`: optional unload and pkg-config preservation,
19 adapter + 5 CTest/Qt + 35 workflow tests passed. HyperShader #4
`9d7859e`: actual hosted Linux failure was two interleaved debug/result
lines despite 53 passing renders; single complete result record writes
restore reliable parsing. Local staged 51/51 verified unique intact rows.
EmuLens #2 `b528fdf`: logging, intentional layout policy, pinned API
and environment docs, exact SHA equality test. Frame Rot #2 `80a1d53`
wrong-revision rejection diagnostic RED/GREEN; #3 `6467470` clarify both
OBS/Qt dependency roots (review suggestion to discard Qt is incorrect).
Sight #2 `82fc11a`: older macOS-compatible locale-independent OCR parsing
with underflow/overflow checks; MSVC visibility declaration, fail-closed
engine diagnostics and native OCR regression. Real clean Linux native
OBS32/ORT build 5/5 tests, local disposable ORT linker symlink; native
Windows/macOS reruns still needed. URLSource private #1 `0a90f62`:
fast-forward existing PR to verified shared candidate, include path,
explicit Windows missing-module exception filename and public reviewed
JSON literal-operator compatibility fix, case-normalized safe MIME,
bounded EOF loop, retain last valid frame on HTTP failures, cache admission
<=16 MiB within existing 64 MiB budget. Actual image/HTTP/fixture tests
passed; no public repo push. Starter #1 already clean, no review changes.
Unscene #3 was already merged externally at check; Windows inspector
issue from prior run remains historical evidence, no further merge done.
All seven modified PR branches pushed and reply/resolution verified,
latest eight PRs have zero failed check conclusions at last snapshot;
several new checks queued/in progress. No merges performed. Other
non-PR candidate qualification errors remain: Timeline OBS33 Qt menu
timeout, HyperDSP engine artifact DNS failure retry; track their own
branches and evidence rather than declare them resolved.

## 2026-12-06 — Shared Synapse dependency installation pilot

Owner wants every ecosystem plugin to bundle the common Synapse runtime
offline and reuse one compatible installed module. Added managed Linux
ensure-shared and install-bundle commands, reusing verified archive,
payload ownership, install lock, atomic exchange and backup machinery.
Owned descriptor declares numeric release and ABI generation; bundled
release is minimum, matching newer versions reused, older compatible
versions upgraded, same-release divergent payloads and ABI/layout/owned
file conflicts rejected. Bundle audits/preflights both modules, locks
both in order, publishes dependency first. Per-directory atomicity only;
primary failure after shared step retains shared copy and reports receipt.
No global discovery, dependency ledger, uninstall, production package,
runtime ABI proof or cross-platform installer migration yet.
RED both new command tests failed as absent; GREEN 8/8 actual package
installer tests (compiled ELF modules and Rust pack/inspect), 2/2
installation-upgrade verifier tests. Existing CI already runs both gates.
Next: qualify real Synapse package, managed ownership/adoption of existing
Renderloom identity, packaging wrappers, dependency ledger and native
platform parity. No live installation, hosted pilot, push or caller change.

## 2026-12-07 — OBS suite UX audit, duplicate search-root preflight

FP-02 partial: existing managed installer now rejects flat same-module
binaries in the selected root and checks repeatable explicit additional
OBS plugin search roots for flat/legacy/modern conflicts, including both
modules in a bundle. Reports exact path, preserves all conflicting files,
deduplicates aliases of selected root, checks before applying. RED: existing
installer accepted flat duplicate; cross-root option absent. GREEN:
10/10 installer tests and 2/2 upgrade verifier tests, using real package
engine and compiled ELF fixtures. No live profile mutation, caller
migration, automatic root discovery, installed-version detection, hosted
qualification or publication. Pluginarium has its own guarded lifecycle;
do not duplicate it. Broader audit continuation: workspace
.meristem/obs-suite-ux-audit-2026-12-07.md.

## 2026-12-07 — Baseline/candidate registry canary

Added read-only runtime_canary.py on the existing runtime_smoke and
runtime_collect receipts, not another loader. The paired manifest binds
distinct package hashes and matching host/runtime/engine identities,
registry-only mode and explicit expectations. Require complete internally
consistent registry snapshots and output flags. Missing registrations
or changed flags reject, additions are reported and permitted. No
automatic application or baseline promotion. CLI and ordinary CI test.

RED missing comparator; GREEN synthetic boundary cases including added
IDs, removal, changed flags, changed log, host identity mismatch.
Actual compiled negative-control packages both initialize and shut down
against OBS 32.2.0 while candidate omits registry_output; gate correctly
rejects the lost output despite both runtime receipts passing.
Optional real comparator suite 2/2, collector 1/1, diagnostics 2/2;
ordinary runtime-smoke 7 passed/3 explicit-SDK skips, runtime-resources
2 passed/1 explicit-SDK skip. No claim of full repo regression.

Actual trusted Framerot comparison: archived hosted test package from
run 46441299600 (archive 834376f24b5a4b291a32f1a8a2b5cb64b1f431481eba08a2ddb39764dfb0b263)
versus rebuilt checkout 906ffac58d70196f4a42f40b72a7ddf21fd2632f, local
test archive b9fd3173ff6c96f48ae9e614d2fdfe22080ea070c61094b7f7c4f4152e97343b.
Both independently inspected and actually initialized with native
/usr/lib/x86_64-linux-gnu/libobs.so.30, exact OBS 32.2.0.
Both register source/filter framerot_filter, flags 32769; gate passed
with no removed/added IDs or changed flags. This qualification manifest
was constructed from the explicit local run identities; production
policy should supply independently reviewed expected identities.
Evidence retained /tmp/obs-ci-framerot-canary.aqJWqQ (receipts, logs,
manifest, canary.json); disposable staged candidate/archive removed.
No actual frontend, shader/audio behavior, Pluginarium integration,
hosted CI qualification, installation or push.

## 2026-12-08 — Renderloom-derived shared qualification helpers

Added opt-in standard_linux.extract_archive_for_runtime, composing
existing Rust inspect-module, runtime_smoke.extract_verified and
verify_install_upgrade snapshot/require_exact rather than a second
archive implementation. Exact staged-file bytes, fresh destination,
cleanup on failure; returns binary/data, caller owns runtime assertions.
Enclosed Linux layouts only, no change to existing hooks/default gates.
RED missing helper; GREEN native caller suite 20/20, real ELF archive
checks for changed module/license/asset, missing/extra file and repeated
destination. Installer 10/10, upgrade verifier 2/2, runtime-smoke
7 passed/3 explicit-SDK skips. Real Renderloom package built against
the separate OBS 32.2.0 SDK, extracted by shared helper, all four
cadence/exact-chain/alpha/HDR runtime cases passed.
Promoted three OBS-only controls to fixtures/obs-sanitizer-probe with
standalone CMake/CTest runner: ASan/UBSan/LSan strict 0/3, leaks
3312 startup and 3424 draw/video; TSan 2/3, video Gallium mutex race.
This is independent dependency evidence, not sanitizer clearance.
No suppressions or automatic CI activation. Reused existing local CLI
binaries, scratch cleaned. No full engine suite, hosted CI, publication,
or Renderloom pin migration yet; publish shared engine before updating
caller pin. Existing caller continues using its known-working hook.

## 2026-12-08 — Shared engine regression qualification

Qualified fa28104 on Linux: pinned Rust 1.93.1 fmt/test/clippy/build
passed offline, workflow audit passed, all 21 Python test modules
passed across the main and corrected runs. Initial invocation omitted
RUSTUP_TOOLCHAIN for Python subprocesses and pinned formatter PATH;
engine-bundle/qualification/format tests passed with those restored.
SDK dependency observation intentionally excludes /dev/shm, so its
fixture tests failed with a RAM-backed TMPDIR and passed 7/7 using
default /tmp. No code changes or weakened assertions to resolve
environment setup. Explicit OBS_CI_REGISTRY_SDK against existing
32.2.0 SDK enabled native smoke 10/10, resources 3/3 and canary 2/2;
explicit OBS_CI_TEST_TSAN=1 enabled sanitizer runner 7/7, including
real race negative control. These are harness qualification, not
clearance of OBS dependency reports. Disposable scratch removed.
Remote main and shared-native-test-environment still at 7129887;
local branch clean before this note. Public repo, no publication or
cross-platform hosted run in this pass. Renderloom retains working
remote pin until the new shared commit is published.

## 2026-12-09 — PR #5 review follow-up

Original hosted Linux, Windows and both macOS contract jobs passed.
Addressed four inline findings: preserve archived regular-file modes
(executable helper regression failed before fix and ran after fix);
narrow extraction cleanup to Exception (interrupts propagate without
forced cleanup); share guarded solid-effect rendering between OBS
draw and video diagnostics, with explicit failure rather than silent
no-op. Video fixture also requires observed successful rendering.
Three ordinary OBS controls passed; four injected missing-effect or
missing-parameter cases exited 6 with the expected diagnostics.
All 21 Python suites passed again with optional real SDK and TSan
checks enabled. Strict dependency controls still report 3312/3424
byte leaks and the video pthread_mutex_destroy race; no suppressions.
No changes to Renderloom pin or production installation.

## 2026-12-10 — Exact CTest inventory preflight

HyperDSP hosted run 48607473738 passed all 119 Linux tests but its
post-test exact inventory gate rejected four unlisted cases. Added opt-in
shared native_ctest preflight after CMake configure, before compilation or
execution, and exact full-inventory run/verify modes; missing and unexpected
names are reported separately. Existing subset and selected-case semantics
remain unchanged. Real configured HyperDSP Release tree: original committed
inventory rejected exactly impulse-instrument, native-capture-contract,
song-import-obs and song-midi-import; corrected local inventory plus 11 Linux
extras accepted all 119 without executing tests. RED before implementation;
8/8 native CTest, 20/20 native caller, 36/36 workflow and 1/1 run report tests
passed. No hosted pilot or consumer pin migration; HyperDSP corrections were
committed independently in f1842aa. No publication in this pass.

Follow-up: both shared CMake caller drivers now call optional test_inventory
contract after configuration and before plugin compilation. Legacy callers
without the hook are unchanged. Real configured fixture rejects stale names;
22/22 caller, 8/8 CTest and 36/36 workflow tests passed. HyperDSP is the
intended first adopter; no broader caller migration or release publication.

## 2026-12-11 — Shared runtime pin preflight

Planning now checks present schema-1 starter runtime manifests and exact
consumer digests before allocating native jobs; runtime-pins-required=true
also rejects a missing manifest. No canonical source fetch or new build
dependency, and no existing caller pin changed. RED missing gate, GREEN
37/37 workflow contracts and 5/5 workflow audit tests; exact extracted
workflow step checked 26 live consumer pins across four repositories.
Static policy audit parsed all eight workflows; existing release-draft
write-permission review finding retained. This verifies digest consistency,
not canonical source authentication or inventory completeness. Hosted
qualification and publication remain outstanding.

## 2026-12-15 — Caller convergence pilot and Sight inventory repair

Sound hosted run 49474767856 reached the actual settings-picker test and
rejected the intentional family-specific YAMNet folder. RED against the
installed module; corrected Settings fresh/reset checks include directory
existence (caller commit 1a6a9b4). Local isolated branch
ci/shared-engine-52104c0 at 63996a0 changes only the workflow pin to
52104c0f51e8c20f41475a10368cd5f61aed5fcc. Old and new matrix selectors
both select Linux x86_64 / OBS 32.2.0; caller checkout and five runtime
digests pass. Full unmodified caller verifier executed from a detached
pilot worktree using an isolated SDK metadata overlay of locally installed
OBS 32.2.0, not the hosted SDK download/build. All 35 model-free test
groups, exact staged payload, source archive, and candidate engine's
binary/source handoff steps passed. Local receipt: /tmp/sound-ci-full.wQWzBu/full.log.

Sight hosted run 49474757213 failed both Linux legs at the exact registry
smoke test and all six non-Linux legs at the native installed asset
inventory. Both omissions are the shipped GPU Detail filter/effect.
Local RED reproduced via actual libobs registry smoke and a native
staging fixture; GREEN 6/6 CI contract tests and 3/3 OBS render tests
(manual text, GPU concealment, GPU detail). Staging regression requires
the asset and rejects missing, modified and additional unreviewed files.
Caller commit 7820d99; evidence /tmp/sight-ci-contract.n12FSK. Fixture does not execute Windows
or macOS binaries; entire 73-case Linux hosted-equivalent suite not rerun.
No production pin changed, no push, no new hosted job or release.
Recent Soma, Pluginarium and Renderloom jobs were blocked by GitHub
billing before execution; native requalification remains outstanding.
