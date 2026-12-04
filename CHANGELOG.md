# Changelog

This project is shared CI infrastructure, not a plugin release. The entries
below describe the accumulated changes since shared main `d6f3a2e`.
See [qualification status](docs/QUALIFICATION.md) for verified scopes and
limitations. Existing caller pins do not change automatically.

## December 4, 2026 — CI hardening and qualification

### Build and artifact contracts

- Centralized OBS version, layout and runner metadata in a versioned catalog,
  with generated legacy projections and explicit versioned engine capabilities.
- Added opt-in Linux-first scheduling, exact verified Linux engine bundle
  caching and named native CTest/JUnit gates for pinned Windows/macOS callers.
- Locked Python tooling and transitive wheel hashes, with inline/checked-in
  lock consistency checks.
- Bounded Rust archive inspection and metadata resources; stream compressed
  tar/gzip hashes through the same bounded inspection pass.

### SDK and ABI diagnostics

- Added SDK fingerprint comparisons and changed-field diagnostics without
  weakening the existing exact-environment cache policy.
- Added bounded CMake/Ninja dependency observation, package attribution,
  syscall trace roles and absent search-candidate evidence. These do not
  substitute for a compiled-SDK cache fingerprint.
- Added versioned ELF import/search-path inspection, explicit provider export
  comparison and numeric version ceilings.
- Added PE import/debug CRT inspection and Mach-O thin/universal slice,
  deployment and load-command inspection. Static metadata does not certify ABI.

### Runtime and deployment evidence

- Added typed registry deltas, explicit source/filter lifecycle probes,
  repeated libobs allocation-count observations, deterministic audio samples
  and offscreen video pixels, and explicit bundled resource/locale lookup.
- Added bounded worker logs/deadlines, phase/failure diagnostics and a
  manifest-driven runtime collector bound to exact package, runtime,
  engine and probe-plan identities.
- Exercised real historical and current Streaming Media Source packages,
  including isolated upgrade/rollback, decoder creation, local FFmpeg
  playback, wrapper audio/video, rejection controls and media controls.
- Retained reproducible fixtures without changing the production caller's
  URL validation or publishing a release.

### Hosted qualification

- Verified corrected Streaming Media Source license payload in an isolated
  native Linux OBS32 hosted run and downloaded package.
- Verified a separate pinned caller-driver Linux OBS32 hosted run including
  locked engine compilation, capability checks, engine transport, native
  tests and the independent package collector; reproduced the hosted
  report and loaded/tested the actual downloaded package.
- OBS33, Windows/macOS fixes at this caller revision, broader caller
  adoption, new cache paths and full runtime/ABI certification remain
  outstanding. No automatic release or default caller migration.
