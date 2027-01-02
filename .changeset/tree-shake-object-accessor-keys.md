---
"@farmfe/core": patch
---

Tree shaking no longer removes an object literal whose getter, setter or method has a computed key with side effects, such as `const unused = { get [f()]() {} }`.
