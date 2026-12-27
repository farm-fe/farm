---
"@farmfe/core": patch
---

`import { default as x }`, `export { default }` and `export { default as x }` from a CommonJS file now give its `module.exports`, like `import x` does, instead of `undefined`.
