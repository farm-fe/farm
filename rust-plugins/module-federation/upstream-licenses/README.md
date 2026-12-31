# Upstream license files

Some crates linked into the Module Federation native binaries are published on crates.io without a license file. `scripts/generate-third-party-notices.mjs` reproduces these files, fetched verbatim from each crate's declared repository, in `BUNDLED-THIRD-PARTY-NOTICES.md`.

| File | Source | Crates |
|---|---|---|
| swc-LICENSE | https://github.com/swc-project/swc/blob/main/LICENSE | swc_* crates, better_scoped_tls, preset_env_base |
| swc-sourcemap-LICENSE | https://github.com/swc-project/swc-sourcemap/blob/main/LICENSE | swc_sourcemap (fork of getsentry/rust-sourcemap) |
| ddbase-LICENSE | https://github.com/dudykr/ddbase/blob/main/LICENSE | bytes-str, par-core |
| nugine-simd-LICENSE | https://github.com/Nugine/simd/blob/main/LICENSE | base64-simd, vsimd |
| browserslist-rs-LICENSE | https://github.com/browserslist/browserslist-rs/blob/main/LICENSE | browserslist-data |
| inflector-LICENSE.md | https://github.com/whatisinternet/inflector/blob/master/LICENSE.md | Inflector |
