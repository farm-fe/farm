# Changelog
All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [2.1.0](https://github.com/farm-fe/farm/compare/create-farm-v2.0.1...create-farm-v2.1.0) - 2026-12-11

### Added

- *(ci)* enable guarded incremental CI and independent release execution ([#2330](https://github.com/farm-fe/farm/pull/2330))
- unify Farm V2 release candidate, docs and fixes ([#2329](https://github.com/farm-fe/farm/pull/2329))
- migrate all Rust and JavaScript plugins to current repo ([#2282](https://github.com/farm-fe/farm/pull/2282))

### Fixed

- *(create-farm)* use the native Vue plugin in new Vue projects ([#2395](https://github.com/farm-fe/farm/pull/2395))
- *(create-farm)* use Farm client types without weakening Vue components ([#2361](https://github.com/farm-fe/farm/pull/2361))
- *(core)* SWC plugin runtime deadlock during emotion example build ([#2313](https://github.com/farm-fe/farm/pull/2313))
- deno create & add dry-run flag ([#2247](https://github.com/farm-fe/farm/pull/2247))

### Other

- Add empty changeset for lint/type-check fixes ([#2306](https://github.com/farm-fe/farm/pull/2306))
- sync v2 docs from code and rename docs/ to website/ ([#2283](https://github.com/farm-fe/farm/pull/2283))

## [2.0.1](https://github.com/farm-fe/farm/compare/create-farm-v2.0.0...create-farm-v2.0.1) - 2025-09-21

### Other

- upgrade all templates of create-farm to v2 beta ([#2242](https://github.com/farm-fe/farm/pull/2242))

## [0.1.5](https://github.com/farm-fe/farm/compare/create-farm-v0.1.4...create-farm-v0.1.5) - 2025-01-09

### Other

- delete react template warning code (#2041)

## [0.1.4](https://github.com/farm-fe/farm/compare/create-farm-v0.1.3...create-farm-v0.1.4) - 2024-12-09

### Fixed

- normalize @types/node version (#1990)
- *(create-farm)* fix terminal color display (#1986)

## [0.1.3](https://github.com/farm-fe/farm/compare/create-farm-v0.1.2...create-farm-v0.1.3) - 2024-10-31

### Added

- *(cli)* support re-prompt project name ([#1732](https://github.com/farm-fe/farm/pull/1732))

### Other

- simplify string formatting for readability ([#1828](https://github.com/farm-fe/farm/pull/1828))
- *(create-farm)* update README for vanilla template ([#1724](https://github.com/farm-fe/farm/pull/1724))
- *(create-farm)* rewrite `create-farm` ([#1700](https://github.com/farm-fe/farm/pull/1700))

## [0.1.2](https://github.com/farm-fe/farm/compare/create-farm-v0.1.1...create-farm-v0.1.2) - 2024-07-19

### Fixed
- nestjs external error with latest version and bump version ([#1608](https://github.com/farm-fe/farm/pull/1608))

## [0.1.1](https://github.com/farm-fe/farm/compare/create-farm-v0.1.0...create-farm-v0.1.1) - 2024-07-11

### Added
- migration of `create-farm-node` to `create-farm` ([#1377](https://github.com/farm-fe/farm/pull/1377))

### Fixed
- Correct Description, CSS, and resolve "Cannot find module" on npm run build ([#1571](https://github.com/farm-fe/farm/pull/1571))
- external hosting & imporve NestJs template && add nativeTopLevel… ([#1527](https://github.com/farm-fe/farm/pull/1527))
- *(template)* replace 'class' with 'className' in image tag to resol… ([#1500](https://github.com/farm-fe/farm/pull/1500))

### Other
- *(create-farm)* rewrite `create-farm` with `clap` ([#1493](https://github.com/farm-fe/farm/pull/1493))
- use script auto update create-farm-rs template deps ([#1454](https://github.com/farm-fe/farm/pull/1454))
- optimize package_manager options ([#1354](https://github.com/farm-fe/farm/pull/1354))
