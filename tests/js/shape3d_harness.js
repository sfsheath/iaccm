// Runs src/iaccm/browse/shape3d.js against a fake DOM and canvas and prints how many faces it
// drew. Usage: node shape3d_harness.js <shape3d.js> '<polygon json>' '<handles json>'
const fs = require('fs');
const [src, p, h] = process.argv.slice(2);
let drawn = 0;
const ctx = { setTransform(){}, clearRect(){ drawn = 0; }, beginPath(){}, moveTo(){}, lineTo(){},
  closePath(){}, fill(){ drawn++; }, stroke(){} };
const cv = { dataset: { p, h, size: 'big' }, clientWidth: 300, clientHeight: 300, width: 300,
  height: 300, getContext: () => ctx, addEventListener(){}, setPointerCapture(){} };
global.window = { devicePixelRatio: 1 };
global.document = { readyState: 'complete', querySelectorAll: (s) => (s === 'canvas.m3d' ? [cv] : []) };
global.IntersectionObserver = class { observe(){} };
global.requestAnimationFrame = () => {};
global.performance = { now: () => 0 };
eval(fs.readFileSync(src, 'utf8'));
console.log(drawn);
