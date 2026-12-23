const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const activityPath = path.join(__dirname, '..', 'app', 'src', 'main', 'java',
  'com', 'medlist', 'nativeapp', 'MainActivity.java');
const source = fs.readFileSync(activityPath, 'utf8');

// The Python offer parser accepts basic Tehseen rows with four cells.
// Keep native capture aligned with that contract so valid rows are not discarded.
assert.match(source, /c\.length\s*>=\s*4/);
assert.match(source, /c\[1\]\.textContent/);
assert.doesNotMatch(source, /c\.length\s*>=\s*6/);

// The isolated WebView must reject an off-site main-frame redirect and cap output size.
assert.match(source, /if \\(isTrustedTehseenPage\\(request\\.getUrl\\(\\)\\.toString\\(\\)\\)\\) return false/);
assert.match(source, /!isTrustedTehseenPage\(url\)/);
assert.match(source, /html\.length\s*>\s*12\s*\*\s*1024\s*\*\s*1024/);
console.log('Tehseen Android capture contract tests passed.');
