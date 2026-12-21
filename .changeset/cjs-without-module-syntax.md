---
"@farmfe/core": patch
---

A `.cjs` or `.cts` file without any module syntax (no `import` or `export`, no `require`, no `module` or `exports` reference) used to fall back to an ES module and is now treated as CommonJS. A default import of such a file gets its empty `module.exports` object instead of throwing `ReferenceError: ..._cjs_default is not defined`.
