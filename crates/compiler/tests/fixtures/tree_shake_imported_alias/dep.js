export var target = {}, unrelated = {};
export var alias = target;
const intermediate = alias;
const renamed = intermediate;
export { renamed as chain };
export var copy = { item: target };

export var directTarget = {};
export { directTarget as alias2 };

export var reverseTarget = {};
export var reverseAlias = reverseTarget;
