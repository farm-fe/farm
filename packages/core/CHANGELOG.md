# @farmfe/core

## 2.0.3

### Patch Changes

- 58ba151: `import { default as x }`, `export { default }` and `export { default as x }` from a CommonJS file now give the same value as `import x`, instead of `undefined`. That is `module.exports`, or its `default` property when the file sets `__esModule`.
- 58ba151: A syntax error past column 65535 of a line, for example in a minified file, is now reported as a build error instead of aborting the process.
- 86d783b: `import * as ns` from a module with `export *` from a CommonJS or external module no longer throws `defineExportStar is not a function` when modules are concatenated.
- 1902e61: Reduce repeated CSS resource lookups within each stylesheet while keeping URL query strings distinct.
- 58ba151: Dependencies linked with a relative symbolic link, as pnpm can do on Windows, are now resolved instead of failing with `Can not resolve`.

## 2.0.2

### Patch Changes

- 06321bb: Preserve CommonJS evaluation order when requiring asynchronous graph modules, and isolate injected CSS style identities and cache entries by runtime namespace. Keep lazy-compilation CSS refresh scoped to the same namespace while invalidating the original module IDs. These fixes support the separate, private Module Federation plugin without changing the public plugin interfaces.

  Rebuild native compiler consumers against the corrected Rust SDK 2.2.1 crates. Keep the Rust Core ABI and the Module Federation packages unchanged and private.

## 2.0.1

### Patch Changes

- bd74d57: Preserve empty and whitespace-only CSS URLs without resolving a nonexistent dependency or panicking during source replacement.
- 1d63e29: Stop HTML fallback middleware after sending a response, preserving missing-resource fallthrough. Adapted from ErKeLost's contribution in #2179.
- 540b2cc: A top-level `module`, `exports`, `farmRequire` or `farmDynamicRequire` binding in an ES module is renamed again, so it no longer collides with the parameters of the module wrapper (`SyntaxError: Identifier 'module' has already been declared`).
- 540b2cc: Allow an object `server.proxy[*].target`, as http-proxy accepts (for example with `pfx` and `passphrase` for a client certificate). The config schema only accepted a string.
- 540b2cc: Tree shaking no longer removes `x++` / `--x` updates and `delete` statements on top-level variables that are read later.

## 2.0.0

### Minor Changes

- ec5e740: Add reusable Farm Docs packages and Rust plugins for documentation planning, Markdown/MDX, static rendering, snippets, SEO and native styling. Migrate the official website to its independent Farm configuration with multilingual and versioned content.

  Add the Core output ownership, cache completion and runtime/HMR support needed by documentation builds and development updates. Preserve readable compiler errors in the CLI and expose the corresponding public types.

  Preserve license comments and their original source positions when combining ordinary or already hoisted module source maps.

### Patch Changes

- 629aba4: Fix SWC plugin transforms hanging during example builds on macOS and Windows
  CI runners (reproducible at `FARM_THREAD_NUMS=2`).

  The hang was traced to wasmer's `Engine::compile` / `Engine::validate` paths
  contending on an internal `std::sync::Mutex` when multiple Farm rayon worker
  threads ran wasm plugin transforms in parallel. We now serialize the
  `transform_plugin_executor.transform()` call via a process-wide mutex while
  keeping every other build phase fully parallel.

  In addition, the plugin host's `block_on` now always runs on a dedicated,
  process-wide multi-threaded tokio runtime (constructed once instead of
  per-call) and uses `tokio::task::block_in_place` when invoked from inside an
  ambient tokio runtime, avoiding worker-thread starvation.

- 9021edf: improve cache perf, support js cache api
- 5861c49: Revalidate import.meta.glob membership when reusing persistent caches and rebuild glob importers when matching files are added or removed during development. Deliver those changes over the dev server WebSocket in compilation order and retain failed updates for retry.
- 7266d47: Fix: cjs require doesn't be handled correctly when targetEnv is library
- 23b6fc9: Fix unexpected process exit when hmr failed with syntax error
- e560875: Fix issues:

  1. Move all custom config from `config.custom` to the corresponding config field. For example, move `config.custom.external` to `config.external`.
  2. Fix visualizer plugin not working issue.
  3. `?url` does not be removed in plugin static asset

- 874f034: feat: add env manual control thread max nums
- 4ef38cd: Feat(core): Support output.format=umd
- 61aae5b: Fix HMR panic on windows when there are syntax errors
- 5861c49: Invalidate cached modules when watched dependencies change and rerun freeze hooks for expired modules even when their own source content is unchanged. Include watched content fingerprints in generated resource and development CSS caches so freeze-hook output is regenerated after candidate changes.
- 5861c49: Fix wildcard package export matching and generate safe, distinct filenames for virtual chunks.

  Preserve module identity and cached exports when entries import each other or mix inline and separate runtime chunks. Keep public default and named reexports intact under minification, initialize runtime safely without plugins and in workers, and terminate tree shaking for self/cyclic dynamic imports while retaining their entry resource mappings.

  Preserve built-in runtime module ids during compiler updates and avoid adding the runtime suffix twice, so glob/watch updates can rebuild runtime modules.

  Keep HMR roots internal even when their absolute project paths match external package patterns.

- ba8bf31: Fixed the issue of nested public and output config
- c4e6901: Fix: incorrect html fallback and hmr port doesn't work as expected
- 6fafa25: Fix(v2) #2262. HMR does not work with Qiankun framework
- 38b9673: Fix(v2-beta): tailwindcss next bugs
- 8464298: Advance the internal native plugin ABI identifier after the shared resource and
  source observation context layout changes. Rebuild Rust plugins against the same
  V2 core before loading them; older native libraries are rejected by the loader.
- 2f9ef0e: Update all SWC related crates to latest versions (swc_core v59.0.1)
- b60d0e8: Accept the existing Rust library bundling strategies in JavaScript configuration
  without changing the native single-bundle default.
- 4ef38cd: Feat(core): support css.transformToScript
- Updated dependencies [5cf6af9]
- Updated dependencies [ec5e740]
- Updated dependencies [47d569d]
- Updated dependencies [61aae5b]
- Updated dependencies [5861c49]
- Updated dependencies [6fafa25]
  - @farmfe/runtime@2.0.0
  - @farmfe/runtime-plugin-hmr@4.0.0
  - @farmfe/runtime-plugin-import-meta@2.0.0
  - @farmfe/utils@2.0.0
  - @farmfe/plugin-replace-dirname@2.0.0

### Earlier 2.0.0 preparation

### Patch Changes

- Persist explicit module updates even when source bytes are unchanged, invalidate their generated resource caches, and restore plugin metadata across process restarts. Preserve unloaded sibling modules and newer in-memory entries when refreshing immutable package caches. Bump the persistent cache format so previous cache entries are rebuilt after upgrading.
- Normalize HMR handshake origins independently of public paths, including IPv6 hosts, so browser connections to loopback addresses receive updates without allowing untrusted origins.
- Correct Node engines to match the installed dependency ranges: core and CLI require Node 18 or Node 20+, while Rust plugin build tools require Node 22.20 or Node 24.12+. Runtime and native build-tool compatibility are separate. Node 16 and 19 are excluded from core/CLI support; Node 18/20 and early Node 22 are excluded from the build tools.
- Wait for asynchronous ESM dependencies in hybrid modules that also use CommonJS. This fixes WASM packages such as json_typegen_wasm in development and production. Invalidate the previous persistent cache so upgraded builds regenerate affected modules.
- Publish the dependencies referenced by core's public TypeScript declarations so independent consumers can type-check with strict NodeNext resolution and skipLibCheck disabled.
- 629aba4: Fix SWC plugin transforms hanging during example builds on macOS and Windows
  CI runners (reproducible at `FARM_THREAD_NUMS=2`).

  The hang was traced to wasmer's `Engine::compile` / `Engine::validate` paths
  contending on an internal `std::sync::Mutex` when multiple Farm rayon worker
  threads ran wasm plugin transforms in parallel. We now serialize the
  `transform_plugin_executor.transform()` call via a process-wide mutex while
  keeping every other build phase fully parallel.

  In addition, the plugin host's `block_on` now always runs on a dedicated,
  process-wide multi-threaded tokio runtime (constructed once instead of
  per-call) and uses `tokio::task::block_in_place` when invoked from inside an
  ambient tokio runtime, avoiding worker-thread starvation.

- Wait for active compilation to finish before HMR queries the native module graph, so file changes during compilation preserve their updates without blocking the Node event loop on a native graph lock.
- 9021edf: improve cache perf, support js cache api
- Fix persistent-cache map lookups by making archived string keys use the same hash as their original values. Prepare farmfe_utils 2.1.1 and pin SDK consumers to the repaired implementation; serialized string bytes remain unchanged. Declare the required rkyv bytes support in utils so standalone consumers can compile it without relying on another crate's features.
- 7266d47: Fix: cjs require doesn't be handled correctly when targetEnv is library
- 23b6fc9: Fix unexpected process exit when hmr failed with syntax error
- e560875: Fix issues:

  1. Move all custom config from `config.custom` to the corresponding config field. For example, move `config.custom.external` to `config.external`.
  2. Fix visualizer plugin not working issue.
  3. `?url` does not be removed in plugin static asset

- 874f034: feat: add env manual control thread max nums
- Resolve named re-exports using the source export name when preserving imports across resource boundaries. This fixes missing bindings for aliases such as `export { default as Model }`, which could cause a production ReferenceError when consuming ECharts.

  Keep named re-export metadata aligned with mangled source export names so concatenation can resolve the same bindings as the rewritten module declarations.

  Represent rewritten star re-exports with explicit source names, preserving bindings when multiple barrels assign different short names to the same export.

  Remove stale re-export metadata after tree shaking removes a binding from an intermediate barrel, propagating that removal through parent barrels instead of emitting an unbound export getter.

- 4ef38cd: Feat(core): Support output.format=umd
- Generate Rust plugins with exact core 3.0.0 and macro 2.0.0 dependencies and the compiler's nightly-2026-04-10 toolchain. Remove the obsolete bundled Cargo.lock so each new project resolves its pinned SDK instead of inheriting core 0.7.0.
- Preserve Node's CommonJS external require values in ESM output so dependencies extending exported constructors, such as EventEmitter, can start correctly.
- Include Accept-Encoding in preview response Vary headers when gzip negotiation is enabled, preserving configured Vary fields and wildcard values so HTTP caches distinguish compressed and identity responses.

  Honor explicit gzip refusals and invalid quality values instead of sending gzip to clients that reject it.

- Accept four-octet IPv4 preview hosts such as 127.0.0.1 and 0.0.0.0 consistently with the dev server, and reject the previously accepted two-octet form.
- 61aae5b: Fix HMR panic on windows when there are syntax errors
- Keep Worker-specific CommonJS conversion on a separate module graph so dependencies shared with browser chunks retain their original AST and resolution edges.

  Restore dynamic entry registration when a module is reused from persistent cache so cached builds continue to emit Worker scripts.

  Cache and restore every file emitted by a module, replacing repeated output names instead of retaining only the last file. This preserves SDK declaration dependencies on warm builds.

  Invalidate the previous persistent-cache format once after upgrading so incomplete single-file metadata is rebuilt; existing cache directories are preserved.

  Release graph and resource locks before synchronous update callbacks and update_finished hooks, allowing Worker plugins and queued updates to access generated resources without deadlocking.

  Include generated CSS in the development CSS-to-script cache key so watched inputs that change frozen stylesheet output do not reuse stale style injection code.

  Keep development resource requests waiting through asynchronous regeneration, queued updates and updates started by completion listeners, preventing premature synchronous access to native resource locks.

  Notify update completion only after all update_finished hooks finish, so resource readers and subsequent updates cannot race with plugin finalization.

  Preserve source export names in development: whole-graph export mangling is limited to production because changed-source imports must continue to resolve unchanged modules during HMR. Other minification settings are unaffected.

  Restore the documented DSV object-row contract, load CSV/TSV files without an additional loader, and report malformed rows as compilation errors instead of panicking. Consumers of earlier beta field-array output must replace numeric row indices with header keys; field values remain strings.

  Complete the default Tailwind 4.1.12 color palette so utilities resolve every standard color family and the 950 shades, including emerald colors used by the Commerce Lab fixture.

- Treat an advertised resource cache whose payload cannot be read as a cache miss and regenerate the resource instead of panicking during compilation or HMR.
- Validate disk-cache shard archives before deserialization and rebuild damaged or interrupted caches instead of crashing. Publish cache shards and manifests with atomic replacement so stopping the dev server during background cache writes preserves the previous complete file.
- Release the cache resource-lock map shard before waiting for a resource mutex, avoiding a lock-order cycle when a cache reader needs another resource while a contender waits.
- Update existing query modules when their source file changes, including when another consumer such as Tailwind also watches the file. Avoid creating an extra bare module during update grouping, which could trigger a full page reload on the next edit.
- Return Rust plugin library and ABI compatibility errors through the Node API instead of panicking and aborting the process. Reject incompatible ABI values before looking up the plugin constructor.
- Use platform locks for compiler context shared with dynamically loaded Rust plugins, so a plugin releasing a graph or resource lock wakes waiting host threads. The Rust plugin ABI is now 0.5.2; rebuild plugins against the matching core and toolchain.

  Clarify that plugin compatibility requires the exact ABI rather than an npm version or ABI prefix, and direct plugin authors to the matching checkout's pinned Rust toolchain.

- ba8bf31: Fixed the issue of nested public and output config
- c4e6901: Fix: incorrect html fallback and hmr port doesn't work as expected
- Invalidate generated resource caches when dependency export mappings change. Adding an export can rename existing production exports; unchanged importers must be regenerated rather than call a different function through an old mangled name.
- 6fafa25: Fix(v2) #2262. HMR does not work with Qiankun framework
- Preserve ESM static import conditions when a module also uses a locally bound `createRequire`. Include external default and named re-exports in concatenated module namespaces using getters so live bindings remain observable.
- 38b9673: Fix(v2-beta): tailwindcss next bugs
- 2f9ef0e: Update all SWC related crates to latest versions (swc_core v59.0.1)
- 4ef38cd: Feat(core): support css.transformToScript
- Updated dependencies
- Updated dependencies [5cf6af9]
- Updated dependencies [47d569d]
- Updated dependencies [61aae5b]
- Updated dependencies [6fafa25]
  - @farmfe/plugin-replace-dirname@2.0.0
  - @farmfe/utils@2.0.0
  - @farmfe/runtime-plugin-hmr@4.0.0
  - @farmfe/runtime@2.0.0
  - @farmfe/runtime-plugin-import-meta@2.0.0

## 2.0.0-beta.11

### Patch Changes

- ba8bf31: Fixed the issue of nested public and output config
- 2f9ef0e: Update all SWC related crates to latest versions (swc_core v59.0.1)
- Updated dependencies [5cf6af9]
  - @farmfe/plugin-replace-dirname@2.0.0-beta.1

## 2.0.0-beta.10

### Patch Changes

- 6fafa25: Fix(v2) #2262. HMR does not work with Qiankun framework
- Updated dependencies [6fafa25]
  - @farmfe/runtime-plugin-hmr@4.0.0-beta.2

## 2.0.0-beta.9

### Patch Changes

- c4e6901: Fix: incorrect html fallback and hmr port doesn't work as expected

## 2.0.0-beta.8

### Patch Changes

- 7266d47: Fix: cjs require doesn't be handled correctly when targetEnv is library
- Updated dependencies [47d569d]
  - @farmfe/utils@2.0.0-beta.1
  - @farmfe/plugin-replace-dirname@2.0.0-beta.0

## 2.0.0-beta.7

### Patch Changes

- 4ef38cd: Feat(core): Support output.format=umd
- 4ef38cd: Feat(core): support css.transformToScript

## 2.0.0-beta.6

### Patch Changes

- 874f034: feat: add env manual control thread max nums

## 2.0.0-beta.5

### Patch Changes

- 9021edf: improve cache perf, support js cache api
- e560875: Fix issues:

  1. Move all custom config from `config.custom` to the corresponding config field. For example, move `config.custom.external` to `config.external`.
  2. Fix visualizer plugin not working issue.
  3. `?url` does not be removed in plugin static asset

## 2.0.0-beta.4

### Patch Changes

- 38b9673: Fix(v2-beta): tailwindcss next bugs

## 2.0.0-beta.3

### Patch Changes

- 61aae5b: Fix HMR panic on windows when there are syntax errors
- Updated dependencies [61aae5b]
  - @farmfe/runtime-plugin-hmr@4.0.0-beta.1

## 2.0.0-beta.2

### Patch Changes

- 23b6fc9: Fix unexpected process exit when hmr failed with syntax error

## 2.0.0-beta.1

### Patch Changes

- update napi config

## 2.0.0-beta.0

### Major Changes

- f5ce9ea: Release Farm v2.0.0

### Patch Changes

- 5a9ff6b: Improve vite compatibility and support latest vite-plugin v6 and vite tailwind plugin v4. fix #2184 #2215
- Updated dependencies [f5ce9ea]
  - @farmfe/runtime-plugin-import-meta@2.0.0-beta.0
  - @farmfe/runtime-plugin-hmr@4.0.0-beta.0
  - @farmfe/runtime@2.0.0-beta.0
  - @farmfe/utils@2.0.0-beta.0
  - @farmfe/plugin-replace-dirname@1.0.0-beta.0

## 2.0.0-nightly-20250827162746

### Patch Changes

- 63908eb: add module metadata cache & cache api
- Updated dependencies [9a227ad]
  - @farmfe/runtime@1.0.0-nightly-20250827162746
  - @farmfe/runtime-plugin-hmr@4.0.0-nightly-20250827162746
  - @farmfe/runtime-plugin-import-meta@1.0.0-nightly-20250827162746
  - @farmfe/utils@1.0.0-nightly-20250827162746
  - @farmfe/plugin-replace-dirname@1.0.0-nightly-20250827162746

## 2.0.0-nightly-20250729025629

### Patch Changes

- b730530: delete map file when conifg is 'inline' or 'all-inline'

## 2.0.0-nightly-20250411141103

### Patch Changes

- Updated dependencies [b82ed8d]
  - @farmfe/runtime@1.0.0-nightly-20250411141103
  - @farmfe/runtime-plugin-hmr@4.0.0-nightly-20250411100807
  - @farmfe/runtime-plugin-import-meta@1.0.0-nightly-20250411100807

## 2.0.0-nightly-20250411100807

### Patch Changes

- 60f40f0: bump nightly version
- Updated dependencies [60f40f0]
  - @farmfe/runtime@1.0.0-nightly-20250411100807
  - @farmfe/runtime-plugin-hmr@4.0.0-nightly-20250411100807
  - @farmfe/runtime-plugin-import-meta@1.0.0-nightly-20250411100807
  - @farmfe/plugin-replace-dirname@1.0.0-nightly-20250411100807

## 2.0.0-nightly-20250410022118

### Major Changes

- 21ac2ac: export loadenv api
- b8f7fc5: build cjs script
- ad09476: bump version

### Patch Changes

- Updated dependencies [ce93432]
  - @farmfe/runtime-plugin-hmr@4.0.0-nightly-20250410022118

## 2.0.0-nightly-20241029121500

### Major Changes

- b327dd1: collect htmlFallbackMiddleware

## 1.7.11

### Patch Changes

- cebded5f: fix #2211 exports should panic only when strict_exports is true
- cebded5f: fix #2210 compatible with invalid css syntax by ignoring recovered errors"

## 1.7.10

### Patch Changes

- 606bf87a: fix: remove hmr origin validate

## 1.7.9

### Patch Changes

- 6aa67812: Support `output.asciiOnly`

## 1.7.8

### Patch Changes

- 27d30d79: When targetEnv is set to browser, the default mainFields are used during resolution.

## 1.7.7

### Patch Changes

- d0f572df: Fix incorrect publicPath when isolating farm runtime
- f19be2ef: resolve extension compatible with . or direct file suffix

## 1.7.6

### Patch Changes

- 83342ef0: Added origin validation to HMR server

  BREAKING CHANGE: The HMR server now rejects all connections with unrecognized `Origin` headers. Clients need to update their configured ports and hosts if they want external apps to be able to connect to the HMR server.

- c7bcfa0f: Fix #2188 lazy compilation should respect publicPath

## 1.7.5

### Patch Changes

- 722a1d53: Fix tree shake issue when writing variables defined in external package

## 1.7.4

### Patch Changes

- 2fceb540: resolver by resolve kind

## 1.7.3

### Patch Changes

- 6a6ad094: fix cjs node export sort

## 1.7.2

### Patch Changes

- e0a9e48f: fix treeshake assign expr reference

## 1.7.1

### Patch Changes

- 98a2b01b: Fix panic when call `compiler.update` for a full new module multiple times

## 1.7.0

### Minor Changes

- 25f3d3f6: Support calling `compiler.update` to compile a full new module dynamically

## 1.6.7

### Patch Changes

- ec87a7fe: Fix resource pot id conflict in a large project due to the short hash id. The hash id is changed from 4 length to 32
- ec87a7fe: Fix #2103 module system introp between esm and cjs

## 1.6.6

### Patch Changes

- 0163299e: Fix persistent cache panic when using addFileWatchFile with query #2067

## 1.6.5

### Patch Changes

- 2423ee65: Fix query strings in external imports are duplicated

## 1.6.4

### Patch Changes

- 35bdd7f5: fix module with query cannot update when watch file update
- 84ab2c75: fix import meta glob path

## 1.6.3

### Patch Changes

- 0ad977b6: import meta glob search package

## 1.6.2

### Patch Changes

- 43e0ea06: do not clean up then watch graph monitoring module

## 1.6.1

### Patch Changes

- 9e9e94e2: fix namespace fallback when use literal computed

## 1.6.0

### Minor Changes

- 6b849123: js plugin supports process module hook

### Patch Changes

- b235a919: feat: support invalidateModule

## 1.5.0

### Minor Changes

- e63b163a: Support object style `script.importNotUsedAsValues` and reset the default value to `remove`

### Patch Changes

- e63b163a: Fix vue lazy compilation transform error when persistent cache enabled
- e63b163a: Fix mixed hmr ws protocol when proxy online host to localhost
- e63b163a: Fix module_group_graph panic which is caused by inconsistent module.module_groups when persistent cache is enabled
- 80b13ce6: new import meta url runtime & merge electron preload output files
- Updated dependencies [e63b163a]
  - @farmfe/runtime-plugin-hmr@3.5.10

## 1.4.7

### Patch Changes

- c6df3d2b: Fix server.hmr.protocol does not work
- Updated dependencies [c6df3d2b]
  - @farmfe/runtime-plugin-hmr@3.5.9

## 1.4.6

### Patch Changes

- Updated dependencies [249e9a2b]
  - @farmfe/runtime-plugin-import-meta@0.2.3
  - @farmfe/runtime-plugin-hmr@3.5.8
  - @farmfe/runtime@0.12.10

## 1.4.5

### Patch Changes

- 376fd9d4: fix cjs 2 esm entry omit default reexport

## 1.4.4

### Patch Changes

- 94451ae6: fix: disable inline scripts
- b05a2c84: fix bundle export cjs entry file

## 1.4.3

### Patch Changes

- c4ff67a2: Fix external alias #1957
- c4ff67a2: Fix `import * as xx` tree shaking issue

## 1.4.2

### Patch Changes

- 3085d644: judgement node environment with check input value

## 1.4.1

### Patch Changes

- Updated dependencies [829d0945]
  - @farmfe/runtime@0.12.9

## 1.4.0

### Minor Changes

- 7d86847c: Support tree shake `import * as ns from './xxx'`. `./xxx` can be tree-shaken if following rules are met:

  - `ns` is used as member prop, example: `ns.a`
  - `ns` is used as member literal computed, example: `ns['a']`

  For example:

  ```ts
  // b.ts
  export const a = 1;
  export const b = 2;

  // a.ts
  import * as ns from "./b";

  console.log(ns.a);
  console.log(ns["a"]);
  ```

  After tree shaking, the result will be:

  ```ts
  // b.ts
  export const a = 1; // a is preserved and b is removed.

  // a.ts
  import * as ns from "./b";
  console.log(ns.a);
  console.log(ns["a"]);
  ```

  But if `ns` is met rules above, then all the fields will be preserved, example:

  ```ts
  // b.ts
  export const a = 1;
  export const b = 2;

  // a.ts
  import * as ns from "./b";

  console.log(ns);
  ```

  After tree shaking, the result will be:

  ```ts
  // b.ts
  export const a = 1; // both a and b are preserved
  export const b = 2;
  // a.ts
  import * as ns from "./b";
  console.log(ns.a);
  console.log(ns["a"]);
  ```

## 1.3.34

### Patch Changes

- 8853c4aa: fix bundle global variable preserve

## 1.3.33

### Patch Changes

- 3b95eef4: Fix(runtime): invalid async module cache
- Updated dependencies [3b95eef4]
  - @farmfe/runtime@0.12.8

## 1.3.32

### Patch Changes

- 3ae860bd: fix plugin circle call between Runtime & LazyCompilation, fix runtime & lazyCompilation conflict

## 1.3.31

### Patch Changes

- b3a7caf: fix css url resolving issue
- Updated dependencies [669e2b8]
  - @farmfe/runtime-plugin-hmr@4.0.0-nightly-20241029095811

## 2.0.0-nightly-20241024090954

### Major Changes

- f460eb1: bump core version fix spa reload not 404

## 2.0.0-nightly-20241024075304

### Patch Changes

- Updated dependencies [9a1b2b9]
  - @farmfe/plugin-replace-dirname@1.0.0-nightly-20241024075304

## 2.0.0-nightly-20241023101523

### Major Changes

- d7c5ffb: support node 16

## 2.0.0-nightly-20241023020505

### Patch Changes

- 3651244: add assets mode for asset path generate
- Updated dependencies [cab79e8]
  - @farmfe/runtime@1.0.0-nightly-20241023020505
  - @farmfe/runtime-plugin-hmr@4.0.0-nightly-20241023020505
  - @farmfe/runtime-plugin-import-meta@1.0.0-nightly-20241023020505

## 2.0.0-nightly-20241022143924

### Major Changes

- 83838bd: remove lightCyan color utils

## 2.0.0-nightly-20241022124925

### Patch Changes

- Updated dependencies [6a1038c]
  - @farmfe/utils@1.0.0-nightly-20241022124925

## 2.0.0-nightly-20241022041556

### Major Changes

- 24347c9: update deps

## 2.0.0-nightly-20241022014521

### Major Changes

- a82a5b2: bump nightly version

## 1.3.29

### Patch Changes

- 663dfeed: Revert change of replacing invalid css

## 1.3.28

### Patch Changes

- e1f5c696: fix namespace import MemberProp name failed
- a2a32f51: Fix invalid css syntax #1748 #1557
- 04a124fe: Fix css dynamic loading runtime error #1551
- 7d84234e: fix resolve env config node env error
- Updated dependencies [04a124fe]
  - @farmfe/runtime@0.12.7

## 1.3.27

### Patch Changes

- Bump version
- Updated dependencies
  - @farmfe/runtime@0.12.6

## 1.3.26

### Patch Changes

- 3b6eb912: fix #1755 and support useAbsolutePath for plugin-react
- ed676f02: Fix #1755
- Updated dependencies [3b6eb912]
  - @farmfe/runtime-plugin-hmr@3.5.7

## 1.3.25

### Patch Changes

- 97408595: Fix persistent cache panic when working with lazy compilation

## 1.3.24

### Patch Changes

- 772381b0: Fix concurrent lazy compilation failed
- 732c046d: Ignore non-utf8 error when getting file contents
- Updated dependencies [772381b0]
  - @farmfe/runtime@0.12.5

## 1.3.23

### Patch Changes

- e17551ad: support css module name coversion
- 4542c3d8: Temporarily disable the esbuild attribute in the vite plugin

## 1.3.22

### Patch Changes

- 5f0c02d2: bump runtime version
- Updated dependencies [5f0c02d2]
  - @farmfe/runtime@0.12.4

## 1.3.21

### Patch Changes

- 1b1a7c17: compatible `import default from "module"`

## 1.3.20

### Patch Changes

- ca00a930: fix hmr update no in time

## 1.3.19

### Patch Changes

- 2095f173: support resolve dedupe

## 1.3.18

### Patch Changes

- e4e8b92b: fix html runtime inject failed when build multiple page & in output.filename, can choose either name or hash to use

## 1.3.17

### Patch Changes

- 83b89e72: Refactor stats implementation

## 1.3.16

### Patch Changes

- b5d2a4c3: module system analyze & improve preset_env module path match
- 2e7f4f90: plugin_static_assets emit resource_map remove query
- b7fb695a: revert preset-env match & add enforce exclude

## 1.3.15

### Patch Changes

- Updated dependencies [ae6e0ca9]
  - @farmfe/runtime@0.12.3

## 1.3.14

### Patch Changes

- 535d0b2c: Fix globalThis is not defined in legacy browsers
- 8e67cdab: fix: Setting ws in proxy causes an infinite loop
- 73cfd570: fix: Add flag in config/schema to disable spa mode

## 1.3.13

### Patch Changes

- ed5c5278: fix bundle import namespace name uniq
- ef19162f: Optimize dynamic resources map size and fix minify.moduleDecls cyclic dependencies issues
- Updated dependencies [ef19162f]
  - @farmfe/runtime-plugin-hmr@3.5.6
  - @farmfe/runtime@0.12.2

## 1.3.12

### Patch Changes

- 7417d0f3: - Fix dynamic import not work in webview context like vscode extension, we have specify the full lazy compilation path like `http://127.0.0.1:9000/__lazyCompile` instead of `/__layzeCompile`
  - Support `compilation.output.clean` to control remove `output.path` or not, default to true
- 49448561: import.meta.url and require compatible esm and cjs
- eff069c4: chore: Improve binary performance

## 1.3.11

### Patch Changes

- 01e3100b: Fix do not full reload when boundary module not found for multi-page-app
- Updated dependencies [01e3100b]
  - @farmfe/runtime-plugin-hmr@3.5.5

## 1.3.10

### Patch Changes

- fcd4dc3f: - Mark farm compatible with node 16
  - Support targetEnv `library-node` and `library-browser`
  - fix watcher does not watch file change beyond the project root
  - remove script bundle port conflict log when lazy compile is disabled

## 1.3.9

### Patch Changes

- 0483fd9a: Support compiler.traceModuleGraph

## 1.3.8

### Patch Changes

- 5c603a65: fix moduleDecls minify bug #1644

## 1.3.7

### Patch Changes

- 5a2936a3: Fix multiple page application hmr error
- Updated dependencies [5a2936a3]
  - @farmfe/runtime-plugin-hmr@3.5.4

## 1.3.6

### Patch Changes

- b258c415: Support single bundle library

## 1.3.5

### Patch Changes

- 6a64fe20: Support update_finished for js plugins
- 6a64fe20: Fix:

  - Public path undefined error when normalizing hmr path
  - Resource order in html, `<link>` should present last

- b1362e88: Normalize root path for vite plugins compatibility

## 1.3.4

### Patch Changes

- 87e6ad70: Fix import/export minify #1625
- 735117ac: Fix config reload

## 1.3.3

### Patch Changes

- 54ddee1c: fix: proxy req.url request hmrPath error
- 166406d0: fix: http2 not support http-proxy :path options
- c6a8c813: Fix css @import starting with ~
- 045e712b: fix: https options error

## 1.3.2

### Patch Changes

- bf8bd9fe: Fix define \_\_esModule
- Updated dependencies [bf8bd9fe]
  - @farmfe/runtime@0.12.1

## 1.3.1

### Patch Changes

- afe48ab7: fix: proxy ws error
- a3788445: Add protocol option in config schema

## 1.3.0

### Minor Changes

- 966e2507: Optimize production size

### Patch Changes

- 7b0c4ffe: Allow objectKeys for proxy getter
- ce30b785: fix: When clearScreen is false, clear fails
- b18ca7fe: 1. disable external hosting when use require 2. improve NestJs template 3. add nativeTopLevelAwait option
- 385e5b25: feat: normalize usage of rust plugins and js plugins
- 11081589: disable swc remove import
- 89c40302: Support disable overlay
- Updated dependencies [2cc62c49]
- Updated dependencies [966e2507]
- Updated dependencies [2cc62c49]
- Updated dependencies [89c40302]
- Updated dependencies [de2c4821]
  - @farmfe/runtime-plugin-import-meta@0.2.2
  - @farmfe/runtime@0.12.0
  - @farmfe/runtime-plugin-hmr@3.5.3

## 1.2.8

### Patch Changes

- 83d05d59: fix: put http-proxy into production dependency

## 1.2.7

### Patch Changes

- 3cf0cdd9: use http-proxy as koa proxy middleware

## 1.2.6

### Patch Changes

- a264f6c4: support mts/cts ext and fix traceDependencies use directory
- 0915328e: support new URL with import.meta.url

## 1.2.5

### Patch Changes

- 49523be7: bump dotenv version
- 53f5115e: fix: publicDir find html resource middleware error
- Updated dependencies [49523be7]
  - @farmfe/runtime-plugin-import-meta@0.2.1

## 1.2.4

### Patch Changes

- 8e3f1934: Enable parser.decorators by default when script.decorators is enabled
- 4470ff51: Fix bugs:
  - Tree shake side effect detection from package.json fail
  - Sourcemap resolution when build for production
- 8e3f1934: Make options in `ScriptParseConfig` optional

## 1.2.3

### Patch Changes

- ca28145c: \* fix #1450 resolving css @import dependencies error
  - fix #1449 vite plugin adapter wrong css plugin content
  - fix #902 this.resolve panic when use vite-plugin-adapter

## 1.2.2

### Patch Changes

- 68482a02: fix #1432
- 223af33f: resolver priority exports field when string type
- 97a42515: Fix #1418

## 1.2.1

### Patch Changes

- 8bf8c951: chore: Modify `main_fields` priority
- d52a2ef4: Fix #1424
- 58b256e2: runtime bundle
- Updated dependencies [58b256e2]
  - @farmfe/runtime@0.11.2

## 1.2.0

### Minor Changes

- 122ab6d0: optimize @farmfe/core api usage

### Patch Changes

- eb2eee75: Fix bugs:
  - fix #1402
  - fix #1405

## 1.1.15

### Patch Changes

- c72238ee: Farm-browserslist-generator adapts to different node versions

## 1.1.14

### Patch Changes

- 4df945c3: fix: #1384

## 1.1.13

### Patch Changes

- 34336080: chore(refactor): optimize tree shake implemetation to improve performance
- d9cb6902: fix: encode the lazy compile path
- c2c6717c: fix failed fetch resource

## 1.1.12

### Patch Changes

- 0f3c1a8f: fix: can't match resources with url parameters carried under devServer

## 1.1.11

### Patch Changes

- 91f897b2: fix: format error message and fix output.targetEnv schema validate
- f0f42b27: - core types should be included in the compilation process
  - logger used should be obtained from the parameter

## 1.1.10

### Patch Changes

- 0c3f6883: make `server.proxy.headers` work again

## 1.1.9

### Patch Changes

- 3059e616: check config stage

## 1.1.8

### Patch Changes

- 1ae36c95: support exclude/include option for html

## 1.1.7

### Patch Changes

- 943fd627: fix: load env file error
- 8d5bf9cd: fix minify not work for files that endsWith .min.js
- 19b5d89b: 1. external injectlogic 2. better tip

## 1.1.6

### Patch Changes

- bf98b34a: fix publish cannot find type

## 1.1.5

### Patch Changes

- 25ed2330: Bugfixes:
  - #1300
  - #1288
  - #1271
- df7ac2a0: support record external

## 1.1.4

### Patch Changes

- be4415a7: fix circle module require

## 1.1.3

### Patch Changes

- 9754d371: merge configuration policies
- 61294219: minify module filter use absolute path
- 28e1a373: fix(vite plugin): some vite plugins do not provide `alias` configuration errors

## 1.1.2

### Patch Changes

- 492353f8: fix: lazy compilation concurrency issue
- 5b75ec27: feat: support isolate runtime resource
- 8a79de4d: fix: format watch mode error message
- Updated dependencies [492353f8]
  - @farmfe/runtime-plugin-hmr@3.5.2
  - @farmfe/runtime@0.11.1

## 1.1.1

### Patch Changes

- 67716076: \* added `persistentCache.globalBuiltinCacheKeyStrategy` to control internal persistent cache key, #1208
  - fix define string #1112
  - fix css @import without .css suffix #1230
  - fix json transform #1231

## 1.1.0

### Minor Changes

- 71b6bab7: feat: disable polyfill when entry is not html
- ef1b39bc: Top level await supported
- 86d17342: Bump swc core version to v0.90

### Patch Changes

- 3581ee5e: Support lazy compilation when targeting node
- 4e8ebbcc: support cli root path options
- Updated dependencies [ef1b39bc]
  - @farmfe/runtime@0.11.0
  - @farmfe/runtime-plugin-hmr@3.5.1
  - @farmfe/runtime-plugin-import-meta@0.2.0

## 1.0.22

### Patch Changes

- b29c6147: Fix loadConfig error message

## 1.0.21

### Patch Changes

- 1509e1ed: fix: format error message
- e7154081: fix: the problem of hmr file not existing
- 2d773109: Fix css @import url(./xxx) panic
- d8104673: feat: Support parsing config file parsing `_ _ dirname` , ` _ _ filename`

## 1.0.20

### Patch Changes

- 995cb6aa: Fix #1180

## 1.0.19

### Patch Changes

- ca10db6d: fix lazy compilation error when mixed import and dynamic import in the same module
- f932167d: when both treeShakeing and lazyCompilation are enabled, disabling lazyCompilation is a better option
- 8d08883e: fix: public resources have not been added publicPath prefix

## 1.0.18

### Patch Changes

- b67eb986: fix: resolve config mode error

## 1.0.17

### Patch Changes

- d330af58: unlink temp bundled config file

## 1.0.16

### Patch Changes

- e1071eca: fix sass files watch and static assets transform
- 6cbc9fa8: resolve config file with set NODE_ENV
- 2ada5819: Add parsing in alias to node_modules

## 1.0.15

### Patch Changes

- b2103287: Less strict html parsing

## 1.0.14

### Patch Changes

- 9ae86438: Fix persistent cache conflicts

## 1.0.13

### Patch Changes

- af14caa7: Fix static assets plugin compatibility issue
- ce5b0d18: fix: Make publicPath and publicDir configuration work properly.

## 1.0.12

### Patch Changes

- 6435db41: - remove unused reverse read variable
  - disable treeShaking and lazyCompilation same time in development mode
- b1a5b8dd: feat: Optimize persistentCache when rendering modules

## 1.0.11

### Patch Changes

- 1ec7dd74: throwError retain origin error stack
- 6c03e7e0: fix: publicDir resources are not copied correctly into the package file

## 1.0.10

### Patch Changes

- cf14295b: Fix vite config adapter error

## 1.0.9

### Patch Changes

- 6425c763: Fix vite plugin adapter

## 1.0.8

### Patch Changes

- cb7df71f: Support alias resolve and url rebase for import.meta.glob, sass and less plugins

## 1.0.7

### Patch Changes

- 1d1ae1f2: fix: Multiple server startups result in WebSocket connection interruptions.
- 7ae9cb8d: fix: problems with the load filter not working

## 1.0.6

### Patch Changes

- 48a36cca: feat: support postcss-import for @farmfe/js-plugin-postcss

## 1.0.5

### Patch Changes

- Update dep runtime plugin hmr

## 1.0.4

### Patch Changes

- a749b5af: Fix Vite project migrations issues
- 5b9cb22c: add import meta hot condition

## 1.0.3

### Patch Changes

- f0cfdce1: minify modules instead of resource pots
- f58fd07e: variable assign need to retain

## 1.0.2

### Patch Changes

- 6f5f7ac8: treeshake class decl assign

## 1.0.1

### Patch Changes

- 633f5524: Fix #1029

## 1.0.0

### Major Changes

- 8f8366de: Release 1.0.0-beta

## 1.0.0-beta.0

### Major Changes

- 8f8366de: Release 1.0.0-beta

## 0.16.11

### Patch Changes

- Updated dependencies [8f8366de]
  - @farmfe/runtime-plugin-import-meta@0.2.0
  - @farmfe/runtime-plugin-hmr@3.5.0
  - @farmfe/runtime@0.10.0
  - @farmfe/utils@0.1.0

## 0.16.10

### Patch Changes

- 9be34a86: fix #997

## 0.16.9

### Patch Changes

- b3617142: fix #982 #983

## 0.16.8

### Patch Changes

- de0b3ecc: Fix default minify to false in prod when using vite plugins

## 0.16.7

### Patch Changes

- 6438b969: Fix static name conflicts in dev. fix #966
- 6438b969: Fix vite plugin css order. fix #967
- 72c9a59c: eliminate more useless code

## 0.16.6

### Patch Changes

- 96d87c7c: fix: cli options merge with config
- 659244ed: Support create-farm-plugin and farm-plugin-tools
- Updated dependencies [659244ed]
  - @farmfe/runtime-plugin-import-meta@0.1.2
  - @farmfe/runtime-plugin-hmr@3.4.2
  - @farmfe/runtime@0.9.3
  - @farmfe/utils@0.0.1

## 0.16.5

### Patch Changes

- 03d70a0d: make default resolve executed before normal plugins. fix #952.
- 3d187053: make config.define part of cache key. fix #953
- Updated dependencies [ea128f69]
  - @farmfe/runtime-plugin-hmr@3.4.1

## 0.16.4

### Patch Changes

- 501b1342: Fix resolve browser alias #941

## 0.16.3

### Patch Changes

- 947fe245: fix: change config filer resolve error

## 0.16.2

### Patch Changes

- f462bbad: support env prefix with "VITE\_"

## 0.16.1

### Patch Changes

- 43bd8333: Support `/src/index.ts`(without .) for html script tag
- Updated dependencies [297e32bf]
  - @farmfe/runtime-plugin-import-meta@0.1.1

## 0.16.0

### Minor Changes

- 7fc2a650: Support preserving comments for Js/Ts/Jsx/Tsx modules

### Patch Changes

- 992c0a5c: add filter for augmentResourceHash & renderResourcePot hook
- 116ffa94: Fix bugs && Support object result of transformIndexHtml Hook

## 0.15.10

### Patch Changes

- c4dcc75e: Support plugin vite-tsconfig-paths

## 0.15.9

### Patch Changes

- 5c6d896d: fix #857 #460

## 0.15.8

### Patch Changes

- 91c5f0da: fix restart server exit(0) bump template version

## 0.15.7

### Patch Changes

- 0ab4edf9: Fix failed to load external cjs require when output esm
- Updated dependencies [0ab4edf9]
- Updated dependencies [0ab4edf9]
  - @farmfe/runtime@0.9.2

## 0.15.6

### Patch Changes

- 3abd5112: Change file watcher to chokidar to be compatible with Vite
- 1504a51b: fix restart server exit(0) bump template version
- 3abd5112: Support vite plugin svelte. #825

## 0.15.5

### Patch Changes

- 286d9fce: Fix transformIndexHtml does not work as expected

## 0.15.4

### Patch Changes

- 736e6620: fix #878
- Updated dependencies [736e6620]
  - @farmfe/runtime@0.9.1

## 0.15.3

### Patch Changes

- 18616c7d: Fix dev server random 503

## 0.15.2

### Patch Changes

- 09992927: Fix dev server random 503

## 0.15.1

### Patch Changes

- 295ec500: make vite plugins execute later than farm plugins

## 0.15.0

### Minor Changes

- 24571102: Bump version

### Patch Changes

- e4c9f81e: Break change: reset config and configResolved hooks hook functionality and structure
- e91a088a: resolve condition orderly
- 78c19574: support renderResourcePot/finalizeResources/augmentResourceHash/renderStart js hook
- 8846d063: Normalize js plugin hooks name
- Updated dependencies [65c742c4]
- Updated dependencies [24571102]
  - @farmfe/runtime@0.9.0
  - @farmfe/runtime-plugin-hmr@3.4.0
  - @farmfe/runtime-plugin-import-meta@0.1.0

## 0.14.18

### Patch Changes

- b181bb1c: support linux-x64-musl

## 0.14.17

### Patch Changes

- 329d37ef: fix enforceTargetMinSize panic

## 0.14.16

### Patch Changes

- 88a93d0a: Fix duplicate `/` in css url()

## 0.14.15

### Patch Changes

- 19c600d2: Fix win ia32 artifact not found
- 478c685f: update brand color update logger logic

## 0.14.14

### Patch Changes

- 0b022e7a: bug: PublicPath parsing error while setting server.open
- 418247f3: Optimize cache

## 0.14.13

### Patch Changes

- cfc5cfa2: Fix #814

## 0.14.12

### Patch Changes

- d533fa88: server: public path in open server error

## 0.14.11

### Patch Changes

- 0a83fff6: bump version Config hook undo
- 2bcf360e: fix #770
- Updated dependencies [2bcf360e]
  - @farmfe/runtime@0.8.4

## 0.14.10

### Patch Changes

- 9c6bb8bb: fix #787 #794 #795
- a6f7b165: bump version for publishing addtional cpu arch package

## 0.14.9

### Patch Changes

- 22752363: add clean command

## 0.14.8

### Patch Changes

- c6243c91: Fix immutable modules cache not found

## 0.14.7

### Patch Changes

- c231d824: Optimize persistent cache

## 0.14.6

### Patch Changes

- e38729de: fix import config cache
- 1c862451: fix #774 again

## 0.14.5

### Patch Changes

- 50db539e: support create https server & support restart
- 75c7018a: Fix #774

## 0.14.4

### Patch Changes

- dbecdf58: fix #769 and optimize cache
- b3a60e93: fix #768
- Updated dependencies [dbecdf58]
  - @farmfe/runtime-plugin-import-meta@0.0.4
  - @farmfe/runtime-plugin-hmr@3.3.1
  - @farmfe/runtime@0.8.3

## 0.14.3

### Patch Changes

- 18563f43: fix #761 static assets for internally supported html/js/ts/css modules
- 18563f43: Fix #760

## 0.14.2

### Patch Changes

- cf0dc914: Fix cjs export not found
- c1a4fcc8: fix #747
- Updated dependencies [c1a4fcc8]
  - @farmfe/runtime@0.8.2

## 0.14.1

### Patch Changes

- 6e88a1e3: bump version
- fc91c7df: Fix runtime resource panic
- Updated dependencies [6e88a1e3]
  - @farmfe/runtime-plugin-import-meta@0.0.3
  - @farmfe/runtime@0.8.1

## 0.14.0

### Minor Changes

- 72bfe2af: Support persistent cache and incremental building
- 0a20271a: Refactor render pot renders and optimize sourcemap generation

### Patch Changes

- c12156ff: fix #741
- Updated dependencies [72bfe2af]
- Updated dependencies [c12156ff]
- Updated dependencies [0a20271a]
  - @farmfe/runtime-plugin-hmr@3.3.0
  - @farmfe/runtime-plugin-import-meta@0.0.2
  - @farmfe/runtime@0.8.0

## 0.13.22

### Patch Changes

- 45761df: fix css resource pot load sourcemap

## 0.13.21

### Patch Changes

- 19447d7: support `export * from` for script entries and fix package.json browser resolve priority
- Updated dependencies [19447d7]
  - @farmfe/runtime@0.7.4

## 0.13.20

### Patch Changes

- bump version for #704

## 0.13.19

### Patch Changes

- a569977: Fix #693
- a569977: Optimize js plugin filters

## 0.13.18

### Patch Changes

- 219d91f: fix #691 #689 server error

## 0.13.17

### Patch Changes

- 35d294e: server host options default true
- 822c281: Fix #685
- Updated dependencies [35d294e]
  - @farmfe/runtime-plugin-hmr@3.2.5

## 0.13.16

### Patch Changes

- ddc3b40: fix enforceResources panic when lazy compile

## 0.13.15

### Patch Changes

- cc124a0: remove unless package rewrite logger and server banner

## 0.13.14

### Patch Changes

- 7e17e0b: Fix multiple exports issue when targetEnv is node

## 0.13.13

### Patch Changes

- 032bd4a: Fix bugs:
  1. `server.proxy` does not work as expected
  2. `plugin-css` should treat `xxx.png` as relative path
  3. `assets` like `/logo.png` under publicDir should be resolved to `publicDir/logo.png`

## 0.13.12

### Patch Changes

- 228ca7e: Support Vite-style `import.meta.glob`

## 0.13.11

### Patch Changes

- ac56943: Fix issues #652

## 0.13.10

### Patch Changes

- 0f93f94: Fix panic when scoped changed using vite plugin. #646

## 0.13.9

### Patch Changes

- 62e6630: Fix lazy compilation error when working with virtual module
- Updated dependencies [62e6630]
  - @farmfe/runtime@0.7.3

## 0.13.8

### Patch Changes

- 6a73829: fix: resolve exports filed resolve error

## 0.13.7

### Patch Changes

- preserve import.meta when targetEnv is Node

## 0.13.6

### Patch Changes

- 7daeb2a: Fix configure validation error and sass import resolve error

## 0.13.5

### Patch Changes

- db461dc: Fix tree-shake self-executed module issue && vite plugin adapter issue

## 0.13.4

### Patch Changes

- 0ee1751: Fix css modules sourcemap gen fail

## 0.13.3

### Patch Changes

- 6dd919e: Fix HMR Update fail when there are deep dependencies changed

## 0.13.2

### Patch Changes

- 509bac0: Fix that vite plugin is not compatible with Farm's lazy compilation
- Updated dependencies [509bac0]
- Updated dependencies [509bac0]
  - @farmfe/runtime@0.7.2
  - @farmfe/runtime-plugin-hmr@3.2.4

## 0.13.1

### Patch Changes

- Fix bugs that dev server should only try read local file system resources for images and fonts
- Updated dependencies
  - @farmfe/runtime@0.7.1

## 0.13.0

### Minor Changes

- f7b1b9d: Support vite plugins out of box
- 5be3aab: Implement RFC-003 New Partial Bundling Algorithm

## 0.12.11

### Patch Changes

- bcff2e8: format the normalizePublicPath function

## 0.12.10

### Patch Changes

- b44fde7: Support js plugin hook context methods for unplugin

## 0.12.9

### Patch Changes

- c12536a: fix: strictPort error

## 0.12.8

### Patch Changes

- 750ed61: preview command publicPath error

## 0.12.7

### Patch Changes

- baec8bf: feat: add restart-server fn with update create-farm

## 0.12.6

### Patch Changes

- 407e3e2: Support more js plugin hooks

## 0.12.5

### Patch Changes

- 2d8635b: fix static assets loading issue when public path is empty

## 0.12.4

### Patch Changes

- b5f6e88: Fix that publicPath does not work for css and static assets

## 0.12.3

### Patch Changes

- be60085: update template version add host config ,Http server and websocket services share a set of ports

## 0.12.2

### Patch Changes

- 9381aa4: fix: host different cause websocket port error

## 0.12.1

### Patch Changes

- 5b1993f: Fix publicPath dev and support writeToDisk For dev server

## 0.12.0

### Minor Changes

- ad00276: Support sourcemap chain

## 0.11.1

### Patch Changes

- c8ef101: enable port auto-increment to prevent port conflict

## 0.11.0

### Minor Changes

- 56f235c: Upgrade swc crates and support emotion

## 0.10.7

### Patch Changes

- 75f58c1: Fix that extra watch file panic

## 0.10.6

### Patch Changes

- d6c3230: support add extra watch file

## 0.10.5

### Patch Changes

- b70ce32: Enlarge default watch debounce on windows
- Updated dependencies [b70ce32]
  - @farmfe/runtime-plugin-hmr@3.2.2

## 0.10.4

### Patch Changes

- 6aa7563: Optimize File Watcher - remove chokidar and introduce rust notify

## 0.10.3

### Patch Changes

- 8162eab: Remove hmr http request and use websocket/eval instead
- Updated dependencies [8162eab]
  - @farmfe/runtime-plugin-hmr@3.2.1

## 0.10.2

### Patch Changes

- 4fc704d: Fix that HMR middleware slow

## 0.10.1

### Patch Changes

- eb9f382: Fix script entry source map inject

## 0.10.0

### Minor Changes

- d604b5e: Support React SSR

### Patch Changes

- Updated dependencies [d604b5e]
  - @farmfe/runtime@0.7.0
  - @farmfe/runtime-plugin-hmr@3.2.0

## 0.9.10

### Patch Changes

- a40b07d: make resources order injected to html execution order

## 0.9.9

### Patch Changes

- 3073e19: Isolate runtime from globalThis for script entries
- Updated dependencies [3073e19]
  - @farmfe/runtime@0.6.2

## 0.9.8

### Patch Changes

- 596fc2a: Fix HMR patch_module_group_graph panic
- Updated dependencies [596fc2a]
  - @farmfe/runtime-plugin-hmr@3.2.0

## 0.9.7

### Patch Changes

- de18942: Fix that build env set to development

## 0.9.6

### Patch Changes

- c36c767: Do not resolve external dependencies when build farm.config.ts

## 0.9.5

### Patch Changes

- b92441b: Fix css hmr panic

## 0.9.4

### Patch Changes

- eb11635: Fix that css HMR will always reload the whole page

## 0.9.3

### Patch Changes

- 0e93bf0: Wait file write to finish by default

## 0.9.2

### Patch Changes

- 4656135: Fix hmr remove issue

## 0.9.1

### Patch Changes

- 7f0c8d7: Support `server.spa` option

## 0.9.0

### Minor Changes

- 55c0d0e: - Support configuring `html.base` to share html for multi-page application.
  - Support configuring `presetEnv.include`, `presetEnv.exclude`, `presetEnv.options` and `presetEnv.
  - Fix bug when editing html file, reload the page when html file change

### Patch Changes

- Updated dependencies [55c0d0e]
  - @farmfe/runtime-plugin-hmr@3.1.4

## 0.8.10

### Patch Changes

- ad90ff5: Support output.entryFilename and fix sass bugs

## 0.8.9

### Patch Changes

- f16ff29: Fix publicDir error when build

## 0.8.8

### Patch Changes

- 8f02078: Pretty syntax error for html, css and js/ts/jsx/tsx

## 0.8.7

### Patch Changes

- d8eeda9: Fix lazy compilation client and swc plugin deadlock

## 0.8.6

### Patch Changes

- 8a32a53: Support resolve @import and url() dependencies for css

## 0.8.5

### Patch Changes

- 4d719e4: Bugfix

## 0.8.4

### Patch Changes

- 3bb5808: Fix bugs:
  1. recognize immutable modules from config
  2. change all property on context to Box
  3. external, resolve, lazy compile and deadlock bugfix

## 0.8.3

### Patch Changes

- e0ff7f1: Fix module system detect and sort alias by length
- Updated dependencies [e0ff7f1]
  - @farmfe/runtime@0.6.1

## 0.8.2

### Patch Changes

- 1148f68: - Support lazy compilation for vue and support moduleTypes filter for js plugin transform hook
  - Bundle @farmfe/js-plugin-vue with Farm
- Updated dependencies [1148f68]
  - @farmfe/runtime-plugin-hmr@3.1.3

## 0.8.1

### Patch Changes

- 6f97c87: - Add missing dependencies execa
  - Add ./ to config.input when the values of config.input is not absolute path and do not start with ./
  - Alias resolve take precedent over all other resolve strategies
  - Do not resolve html dependencies starts with `http` and `/`

## 0.8.0

### Minor Changes

- e780747: Support swc plugin

## 0.7.6

### Patch Changes

- a281ce6: optimize core script code

## 0.7.5

### Patch Changes

- 086d1a3: Fix bugs when transforming css

## 0.7.4

### Patch Changes

- 1c42307: Fix that css module should be execution order

## 0.7.3

### Patch Changes

- d9fe509: add polyfill config

## 0.7.2

### Patch Changes

- 659bc72: css modules support path hash & css sourcemap
- e0521e5: support css prefixer
- 926c9cb: Fix css modules HMR & update ci yaml

## 0.7.1

### Patch Changes

- 079bb21: Fix that zod parse js plugin executor lead to napi error

## 0.7.0

### Minor Changes

- a04008f: Support script, css and html minification

### Patch Changes

- 7ff4d97: support css modules
- Updated dependencies [a04008f]
  - @farmfe/runtime@0.6.0
  - @farmfe/runtime-plugin-hmr@3.1.2

## 0.6.4

### Patch Changes

- 6fa3454: Do not resolve browser when targetEnv is node

## 0.6.3

### Patch Changes

- Support resolve .. and absolute dir

## 0.6.2

### Patch Changes

- Updated dependencies
  - @farmfe/runtime@0.5.0
  - @farmfe/runtime-plugin-hmr@3.1.2

## 0.6.1

### Patch Changes

- c45470e: Fix that tree shake does not ignore non-script modules when in production mode

## 0.6.0

### Minor Changes

- 9838407: Support tree shake

### Patch Changes

- cc94e33: support entry key as resource name

## 0.5.4

### Patch Changes

- 6371e96: fix ModuleType serialization
- c4d9c95: support .json file compile

## 0.5.3

### Patch Changes

- 3dfc64f: 1. Fix hmr does not update lazy compiled module 2. Support sourcemap for Vue SFC
- Updated dependencies [3dfc64f]
  - @farmfe/runtime-plugin-hmr@3.1.2
  - @farmfe/runtime@0.4.2

## 0.5.2

### Patch Changes

- 2ed0047: Fix that HMR does not remove css style
- Updated dependencies [2ed0047]
  - @farmfe/runtime-plugin-hmr@3.1.1
  - @farmfe/runtime@0.4.1

## 0.5.1

### Patch Changes

- Fix rustPluginResolver error on windows

## 0.5.0

### Minor Changes

- 9987627: Queue async update and wait for compiling to finish when refresh
- bd8c762: Change query from HashMap to Vec<(String, String)> to make it's order stable
- a5364b5: Extract plugin react into a single plugin

### Patch Changes

- Updated dependencies [a5364b5]
  - @farmfe/runtime-plugin-hmr@3.1.0
  - @farmfe/runtime@0.4.0

## 0.4.7

### Patch Changes

- f137492: Make query part of ModuleId

## 0.4.6

### Patch Changes

- Fix update log

## 0.4.5

### Patch Changes

- Auto external node native module when reading farm.config.ts
- Updated dependencies
  - @farmfe/runtime@0.3.4

## 0.4.4

### Patch Changes

- Fix that file watcher does not work properly when add or remove dependencies

## 0.4.3

### Patch Changes

- 61f5fbe: Support sourcemap for source files

## 0.4.2

### Patch Changes

- limit the watched files to optimize cold start speed and fix lazy compilation issue"
- Updated dependencies
  - @farmfe/runtime-plugin-hmr@3.0.5
  - @farmfe/runtime@0.3.3

## 0.4.1

### Patch Changes

- Fix swc helper inject issue and optimize CLI
- Updated dependencies
  - @farmfe/runtime-plugin-hmr@3.0.4

## 0.4.0

### Minor Changes

- 4ee1260: Support resolve `browser` field in package.json
- 835e06b: Support resolve, load and transform hook for js plugins
- 9d07b4d: Support static assets and define

### Patch Changes

- Updated dependencies [98d662f]
  - @farmfe/runtime-plugin-hmr@3.0.3

## 0.3.3

### Patch Changes

- Optimize disk usage

## 0.3.2

### Patch Changes

- write resources to disk to optimize resources loading time
- Updated dependencies
  - @farmfe/runtime-plugin-hmr@3.0.2
  - @farmfe/runtime@0.3.2

## 0.3.1

### Patch Changes

- Fix lazy compilation and partial bundling bugs
- Updated dependencies
  - @farmfe/runtime-plugin-hmr@3.0.1
  - @farmfe/runtime@0.3.1

## 0.3.0

### Minor Changes

- f915a35: Support lazy compilation and partial bundling

  - remove resource pot graph to optimize the compilation speed
  - implement partial bundling algorithm
  - optimize @farmfe/cli, remove @farmfe/core from its dependencies
  - optimize plugin react to skip duplicate module building based on process.env.NODE_ENV

### Patch Changes

- Updated dependencies [f915a35]
  - @farmfe/runtime@0.3.0
  - @farmfe/runtime-plugin-hmr@3.0.0

## 0.2.0

### Minor Changes

- e826221: Support css HMR and dynamic resource compiling and loading for dynamic import

### Patch Changes

- Updated dependencies [e826221]
  - @farmfe/runtime@0.2.0
  - @farmfe/runtime-plugin-hmr@2.0.0

## 0.1.5

### Patch Changes

- Fix GLIBC_2.32 not found on linux

## 0.1.4

### Patch Changes

- Fix windows config resolve error

## 0.1.3

### Patch Changes

- Fix that binary dependencies do not exist

## 0.1.2

### Patch Changes

- Bump version

## 0.1.1

### Patch Changes

- Publish native optional dependencies

## 0.1.0

### Minor Changes

- 036aab6: Support react HMR

### Patch Changes

- Updated dependencies [036aab6]
  - @farmfe/runtime-plugin-hmr@1.0.0
  - @farmfe/runtime@0.1.0
