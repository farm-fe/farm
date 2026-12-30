---
"@farmfe/core": patch
---

`import * as ns` from a module with `export *` from a CommonJS or external module no longer throws `defineExportStar is not a function` when modules are concatenated.
