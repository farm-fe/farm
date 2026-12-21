import o from "./side-effect.cjs";
console.log(typeof o, Object.keys(o).length);
console.log(globalThis.loaded);
