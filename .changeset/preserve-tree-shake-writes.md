---
"@farmfe/core": patch
---

Preserve writes through direct identifier aliases of imported objects and the cross-module initializations those writes depend on during tree shaking. Keep assignments and increment or decrement operations that invoke setters on directly declared top-level object literals.
