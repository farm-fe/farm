---
"@farmfe/core": patch
---

Preserve observable writes during tree shaking when an imported object aliases a used binding or a top-level object literal defines a setter. Keep ordinary unused writes removable.
