const fs = require('fs');
const assert = require('assert');

const java = fs.readFileSync('android/app/src/main/java/com/medlist/nativeapp/MainActivity.java', 'utf8');
const page = fs.readFileSync('templates/index.html', 'utf8');

function extractJavaStringExpression(variableName, endMarker) {
    const start = java.indexOf('String ' + variableName + ' =');
    assert.notStrictEqual(start, -1, 'Missing JavaScript string ' + variableName);
    const end = java.indexOf(endMarker, start);
    assert.notStrictEqual(end, -1, 'Missing end marker for ' + variableName);
    const block = java.slice(start, end);
    const first = block.match(new RegExp('String ' + variableName + ' = "((?:\\\\.|[^"\\\\])*)"'));
    assert(first, 'Could not read first Java string for ' + variableName);
    const pieces = [JSON.parse('"' + first[1] + '"')];
    const rest = block.slice(first.index + first[0].length);
    for (const match of rest.matchAll(/\\+\\s*"((?:\\\\.|[^"\\\\])*)"/g)) {
        pieces.push(JSON.parse('"' + match[1] + '"'));
    }
    return pieces.join('');
}

// Parse the exact scripts embedded in the Java WebView bridges. This catches
// malformed regex literals/escaping before the Android app is built.
new Function(extractJavaStringExpression('captureScript',
    'WebViewCompat.addDocumentStartJavaScript(capture, captureScript'));
new Function(extractJavaStringExpression('frameScript',
    'WebViewCompat.addDocumentStartJavaScript(capture, frameScript'));


// The trusted MedList page can request a generic capture, but supplier pages
// receive only a data-returning bridge inside the isolated WebView.
assert.match(java, /addWebMessageListener\(web, "MedListNativeGeneric"/);
assert.match(java, /captureGenericSupplier\(message\.getData\(\), reply\)/);
assert.match(java, /addWebMessageListener\(capture, "MedListGenericCapture"/);
assert.match(java, /addDocumentStartJavaScript\(capture, captureScript, Collections\.singleton\("\*"\)\)/);
assert.match(java, /isSafeGenericSupplierPage/);
assert.match(java, /originHost\.equals\(pageHost\)/);
assert.match(java, /frameCount:document\.querySelectorAll\('iframe,frame'\)\.length/);
assert.match(java, /captured supplier frame/);
assert.match(java, /12 \* 1024 \* 1024/);
assert.match(java, /handler\.postDelayed\(\(\) -> \{/);
assert.match(java, /document\.querySelectorAll\('table tr'\)/);
assert.match(java, /document\.querySelectorAll\('iframe,frame'\)/);
assert.match(java, /f\.contentDocument/);
assert.match(java, /location\.protocol==='about:'/);
assert.match(java, /document\.documentElement\.outerHTML/);
assert.match(java, /new MutationObserver\(schedule\)/);
assert.match(java, /setTimeout\(send,2500\)/);

// The UI preserves the specialized Tehseen and Anas paths and routes other
// public HTTPS supplier links through the generic Android capture bridge.
assert.match(page, /captureTehseenOffer\(url\)/);
assert.match(page, /isAnasOfferUrl\(url\)/);
assert.match(page, /captureGenericSupplierOffer\(url\)/);
assert.match(page, /window\.MedListNativeGeneric/);
assert.match(page, /isSafeGenericSupplierUrl/);
assert.match(page, /SUPPLIER_/);
console.log('Generic supplier capture contract tests passed.');
