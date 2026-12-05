# Qualification and adoption status

Updated December 4, 2026. This is the current evidence index; [ACTIVE_WORK.md](../ACTIVE_WORK.md)
is an append-only development history. A supported matrix row or implemented
capability is not a qualified caller, and a qualified test artifact is not a release.

## What has actually passed on GitHub

| Caller / scope | Run | Result |
| --- | --- | --- |
| Streaming Media Source, historical native matrix | [45566510651](https://github.com/myrqyry/streaming-media-source/actions/runs/45566510651) | All eight OBS 32.2.0 / 33.0.3 platform packages, downloaded and independently statically audited; historical caller revision 875f6b1, workflow pin 1979379. |
| Streaming Media Source, later icon-license change | [46664104351](https://github.com/myrqyry/streaming-media-source/actions/runs/46664104351) | Linux and Windows package inventory failures; macOS passed but omitted new notices. Caller fix b14e2a2 is verified locally across all layout contracts; native Windows/macOS reruns remain outstanding. |
| Streaming Media Source, isolated native OBS32 Linux | [47264390198](https://github.com/myrqyry/streaming-media-source/actions/runs/47264390198) | Native build, 12 CTests, five-file package, downloaded artifact audit and isolated real runtime probes passed. |
| Streaming Media Source, isolated pinned caller driver OBS32 Linux | [47265995172](https://github.com/myrqyry/streaming-media-source/actions/runs/47265995172) | Plan, locked shared-engine build, required capabilities, engine transport/restore, 12 CTests, artifact handoff, independent hosted collector and subsequent local audit/runtime probes passed. |

The two recent Linux pilots used Ubuntu 24.04 and immutable shared
workflow revision `82f5fd2fd93769d415d9450017ffea1ada2a7486`.
The native caller revision was `177dfac91e78e01082bc5c305be5fbfe254e4f71`;
the pinned caller revision was `9859a518b85342c0a1e973df8aaa20e6c2f42aed`.
The latter is a deliberately narrow adapter, not a migration of the production
caller workflow. It retains the caller's native SDK recipe and verifier.
The pilot did not enable caches, source packaging, native non-Linux CTest
receipts, Linux-first scheduling or production release publishing.

### Exact evidence for the shared-engine pilot

| Evidence | Identity |
| --- | --- |
| Engine artifact | 15808134985 |
| Engine SHA-256 | `0043518f8f2cc4914defea32e493687c4486bef962215d107113d1f114096377` |
| Package artifact | 15808916483 |
| Package SHA-256 | `dbe6a6912cbacc218395ad79d84f2d8e6af481d12f037097c1080060642ae3de` |
| Qualification artifact | 15809495987 |

The downloaded engine receipt matched its pinned revision, host target,
lockfile digest, Rust 1.93.1, size and SHA-256. The trusted same-run engine
was executed locally to check capabilities and independently audit the
downloaded archive. The hosted collector's entire parsed JSON report was
reproduced with the same singleton-flattened input and planned matrix.
A named-directory download gives additional artifact-name metadata; the
actual hosted flattened report correctly leaves artifact name/attempt
unknown. Neither receipt is a cryptographic signature or an independent
attestation of the runner's integrity. Artifact links are subject to expiry.

## Real runtime evidence (local Linux OBS 32.2.0)

These checks used the actual downloaded caller binaries and explicit
matching system libobs, OpenGL and obs-ffmpeg libraries in private
profiles with bounded Xvfb workers. They are separate from hosted static
qualification, which reports runtime_verified=false.

- All three input IDs registered and four packaged license files resolved
  byte-for-byte; isolated deployment matched all five payload hashes.
- Streaming Audio and Streaming Media idle sources created their actual
  FFmpeg child, exposed real procedures, released both weak references
  and shut down normally.
- Deterministic cached MP4 through the combined Streaming Media input:
  119 matching rendered luma frames, 188/188 accepted stereo RMS blocks,
  192512 captured stereo frames (AAC padding included), 4000 ms duration
  and EOF. Incorrect host and declared size rejected; cache removed.
- Eight-second marked clip: pause clock/audio delta zero after settling,
  resume, seek 933 to 5400 ms with reversed luma, restart at 200 ms with
  original luma, stop and cleanup. Missing-content negative control in
  local development rejected even when the playback clock advanced.
- Direct local FFmpeg fixture separately checks observed I420 samples,
  exact 96000 PCM stereo frames, playback completion and destruction.
  Frame polling observed 59/60 frames, not exhaustive frame delivery.
- Compiled fixture modules exercise explicit source/filter settings and
  lifecycle, repeated allocation-count observations, deterministic
  post-filter audio and offscreen video, locale fallback, expected
  missing resources, worker diagnostics and receipt collection.

These tests use a synthetic extractor, not actual provider networking.
They do not certify physical audio/video output, full A/V synchronization,
dedicated Streaming Audio provider playback, packaged async image rendering,
hardware acceleration, fault recovery, leak freedom or general ABI
compatibility. The initial broad network trace timeout was not reproducible
on later attempts; its cause is unresolved. FFmpeg initialization can probe
hardware. A private profile and subprocess are not a security sandbox.

## Capability and qualification boundaries

| Area | Implemented / verified locally | Outstanding |
| --- | --- | --- |
| Archive safety | Bounded Rust read/metadata/member budgets, streaming tar/gzip hash, strict paths and manifest comparison | Parser-library preallocation gaps; older Python handoff is not the same Rust budget |
| Catalog / capabilities | Shared catalog and generated projections; pinned capability checks, Linux hosted pilot | Remaining layout projections and broader callers |
| Engine transport | Exact same-run bundle verification and retry selection; real Linux hosted pilot | Other platforms at this pin, hosted cache save/restore and partial-rerun scenarios |
| SDK preparation | Pinned source/recipe fingerprints and installed-tree receipts; full local OBS32 build and observation | Reverify after environment drift; new hosted cache scenarios, dependency-scoped cache identity, OBS33 |
| SDK dependency diagnostics | CMake/Ninja observation, package ownership, syscall trace roles/negative candidates | These are diagnostic observations, not a safe replacement for full conservative environment fingerprint |
| Native metadata | ELF versions/providers/ceilings, PE ordinary imports/debug CRT policy, thin/universal Mach-O metadata | Loader behavior, transitive ABI, delay imports, signing/notarization and target runtime |
| Native tests | Named CTest inventory and JUnit verification; local single/multi-config tests | New opt-in Windows/macOS hosted gate |
| Runtime harness | Explicit Linux registry, lifecycle/repetition, audio, video, resources and bounded diagnostics; consistent receipt collector | Other OBS versions/OSes, frontend integration, continuous stress, exhaustive rendering |
| Deployment | Managed Linux isolated install/upgrade/rollback; older actual OBS32/33 package transition tested | Other native installers and live frontend upgrade behavior |
| Supply chain | Hash-locked Python wheels, pinned actions/engine/SDK bytes and static workflow policy | All-runner validation of new locks; signed provenance/SBOM policy and complete license compliance |

See the [README](../README.md) for CLI arguments, receipt schemas, resource
limits, SDK/cache recovery and specialist reproduction commands. See
[CHANGELOG.md](../CHANGELOG.md) for the accumulated change set. Preserve
historical qualification evidence instead of implying that every old
success applies to a new caller revision.

## Adoption and remaining work

Use the exact known-good pin above for the demonstrated Linux path,
with a caller-owned adapter reviewed against its own build requirements.
Do not blindly apply the Streaming Media pilot adapter to other modules.
Keep existing production workflow pins and support matrices until equivalent
native/functional tests pass. The current default workflow still supports
the full eight-row matrix; opt-in restrictions and cache choices are separate.

Before broad adoption: verify the corrected native OBS33, Windows and macOS
package layouts; exercise native CTest gates and real runtime on those
targets; separately qualify cache behavior with an exact fresh environment;
then review each caller. The earlier local SDK receipt became invalid
when the package database changed; explicit runtime-library hashes and
local SDK tests do not requalify it. Do not bypass this failure. Hosted
runner spending/eligibility is not inferred from a green historical run.

No release, automatic migration, production caller pin change or installation
into a user's live OBS profile is implied by this documentation.

### Native graphics environment candidate

Unscene exposed missing SDK graphics/data provisioning and a debug-symbol
path collision. Shared native adapter now owns the renderer build target,
exact Release output, Qt/SDK runtime paths and slash-terminated effect data,
plus standard CMake staging with required notice bytes. Local regression
fixtures and workflow/CTest tests pass; Windows/macOS hosted evidence is
required before broad adoption.

Run [47468234932](https://github.com/myrqyry/unscene/actions/runs/47468234932)
qualified all four shared engine producers and both Linux plus all four
macOS caller legs at pin `4664574`. Both Windows legs passed 21/22 tests,
including the real canvas graphics test; only the enlarged-font inspector
layout remained red. The next standard Linux caller adapter preserves
Unscene's flat legacy archive and source manifest contract; its new
revision requires separate hosted qualification.

### Consumer adoption evidence (December 4, 2026)

- Starter [47472424690](https://github.com/myrqyry/obs-plugin/actions/runs/47472424690): all three OBS32 native legs passed at `b3f5169`.
- Frame Rot [47472431488](https://github.com/myrqyry/framerot/actions/runs/47472431488): all eight matrix legs passed at `b3f5169`.
- HyperShader [47473297228](https://github.com/myrqyry/hypershader/actions/runs/47473297228): all eight matrix legs passed at `d97fd3f`; local Linux OBS32 also rendered 51/51 effects.
- Sight [47472427774](https://github.com/myrqyry/live-latent-lab.sight/actions/runs/47472427774): Linux legs passed; six native legs failed source compilation (MSVC GNU visibility attribute and macOS floating-point from_chars availability), not the shared test gate.
- Timeline `a032bd7` and Aftermarket `25fb9b6` pin `47121f8`; local clean OBS32 qualification passed 141 Qt functions and 57 CTests respectively, archive and inspection included. Hosted runs [47474411845](https://github.com/myrqyry/timeline/actions/runs/47474411845) and [47474494196](https://github.com/myrqyry/aftermarket/actions/runs/47474494196) started. Aftermarket retains the cached SDK path and restart-helper byte/mode validation; local run used an explicit previously built SDK, not hosted cache evidence.

These results are per-revision evidence, not certification of unrelated local feature branches, release assets, or production installations.

- EmuLens [47473332536](https://github.com/myrqyry/emulens/actions/runs/47473332536): all eight matrix legs passed at `d97fd3f`; local Linux OBS32 had 55 executed tests and the previously declared optional Python-only skip.

- HyperDSP `55337be` at `47121f8`: clean local OBS32 build, exact 68/68 CTest inventory, actual extracted module speech and LADSPA probes, 11 presets and 392 payload hashes verified. [Hosted run 47474677471](https://github.com/myrqyry/hyperdsp/actions/runs/47474677471) started.

- URLSource private development candidate `344803b`, Retro Effects `35aa9c6`, and Streaming Media Source `d7e6562` pin `d7d358f`. Local clean OBS32 verified 3/3 real policy/state/snapshot gates, 25/25 codec/glyph tests, and 12/12 streaming tests respectively, with 3/38/5 regular-file inspected archives. Streaming's final pin selection additionally downloaded and checked the actual OBS32/33 WebSocket headers. Hosted runs [URLSource](https://github.com/myrqyry/obs-urlsource-dev/actions/runs/47476282381), [Retro Effects](https://github.com/myrqyry/obs-retro-effects/actions/runs/47476364747), [Streaming Media](https://github.com/myrqyry/streaming-media-source/actions/runs/47476415439) launched. The URLSource public repository already uses verified engine transport; private source remains private.
