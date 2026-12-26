import { alias, b } from './dep.js';
alias.unused = b.nested.value;
console.log('write');
