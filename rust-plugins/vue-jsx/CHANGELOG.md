# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.0.1](https://github.com/farm-fe/farm/releases/tag/farmfe_plugin_vue_jsx-v0.0.1) - 2026-12-11

### Added

- *(ci)* enable guarded incremental CI and independent release execution ([#2330](https://github.com/farm-fe/farm/pull/2330))
- unify Farm V2 release candidate, docs and fixes ([#2329](https://github.com/farm-fe/farm/pull/2329))
- *(rust-plugin)* support rust plugin vue jsx ([#2314](https://github.com/farm-fe/farm/pull/2314))

### Fixed

- *(release)* prepare npm trusted publishing ([#2351](https://github.com/farm-fe/farm/pull/2351))
- *(core)* SWC plugin runtime deadlock during emotion example build ([#2313](https://github.com/farm-fe/farm/pull/2313))

### Other

- release packages ([#2373](https://github.com/farm-fe/farm/pull/2373))
# @farmfe/plugin-vue-jsx

## 0.0.2

### Patch Changes

- 06321bb: Preserve CommonJS evaluation order when requiring asynchronous graph modules, and isolate injected CSS style identities and cache entries by runtime namespace. Keep lazy-compilation CSS refresh scoped to the same namespace while invalidating the original module IDs. These fixes support the separate, private Module Federation plugin without changing the public plugin interfaces.

  Rebuild native compiler consumers against the corrected Rust SDK 2.2.1 crates. Keep the Rust Core ABI and the Module Federation packages unchanged and private.

## 0.0.1

### Minor Changes

- 8c8f849: Add `@farmfe/plugin-vue-jsx` — a Farm Rust plugin to transform Vue JSX/TSX at build time, ported from `swc-plugin-vue-jsx`. Converts Vue-specific JSX syntax (directives like `v-model`, `v-show`, `v-html`, `v-text`, `v-slots`, custom directives) into Vue 3 runtime calls with zero JS overhead.

  Supports TypeScript props/emits type resolution (`resolveType`), PatchFlags optimization injection (`optimize`), `transformOn` conversion, custom element patterns, object slots, and custom pragmas.

### Patch Changes

- c02ab98: Preserve Vue SFC state for template updates, keep scoped style identities stable,
  and register exported Vue JSX components for development hot updates.
