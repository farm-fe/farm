---
"@farmfe/core": patch
---

`import { default as x }`, `export { default }` and `export { default as x }` from a CommonJS file now give the same value as `import x`, instead of `undefined`. That is `module.exports`, or its `default` property when the file sets `__esModule`.
