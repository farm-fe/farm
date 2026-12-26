import { target, alias, chain, unrelated, copy, directTarget, alias2 as local, reverseTarget, reverseAlias } from './dep.js';

alias.x = 42;
chain.y = 43;
local.z = 44;
reverseTarget.x = 45;
unrelated.x = 'UNRELATED_WRITE_SENTINEL';
copy.x = 'COPY_WRITE_SENTINEL';

console.log(target.x, target.y, directTarget.z, reverseAlias.x);
