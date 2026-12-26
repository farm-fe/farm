let called = 0;
const o = { set prop(v) { called = v; } };
o.prop = 99;
const unused = () => { o.prop = 'DEFERRED_SETTER_SENTINEL'; };
const plain = {};
plain.prop = 'PLAIN_WRITE_SENTINEL';
console.log(called);
