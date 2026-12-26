import { b, c } from './dep.js';
b.nested = c.nested;
console.log('init-b');
