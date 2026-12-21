---
"@farmfe/core": patch
---

A `.cjs` or `.cts` file that never mentions `module` or `exports` is now treated as CommonJS. A default import of such a file gets its empty `module.exports` object instead of throwing `ReferenceError: ..._cjs_default is not defined`.
