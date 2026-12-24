const fs = require('fs');
const assert = require('assert');

const java = fs.readFileSync('android/app/src/main/java/com/medlist/nativeapp/MainActivity.java', 'utf8');
const shareUpload = fs.readFileSync('android/app/src/main/java/com/medlist/nativeapp/ShareUpload.java', 'utf8');
const gradleConfig = fs.readFileSync('android/app/build.gradle', 'utf8');
const page = fs.readFileSync('templates/index.html', 'utf8');
const workflow = fs.readFileSync('.github/workflows/android.yml', 'utf8');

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
    for (const match of rest.matchAll(/\+\s*"((?:\\\\.|[^"\\\\])*)"/g)) {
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


// Exercise the actual URL guards used by the page before the native bridge.
function getPageFunction(name, nextName) {
    const start = page.indexOf('function ' + name + '(');
    const end = page.indexOf('function ' + nextName + '(', start);
    assert(start >= 0 && end > start, 'Could not isolate ' + name);
    return new Function(page.slice(start, end) + '\nreturn ' + name + ';')();
}
const isSafeGenericSupplierUrl = getPageFunction('isSafeGenericSupplierUrl', 'captureGenericSupplierOffer');
assert.strictEqual(isSafeGenericSupplierUrl('https://supplier.example/offer'), true);
assert.strictEqual(isSafeGenericSupplierUrl('https://supplier.example/offer#items'), true);
assert.strictEqual(isSafeGenericSupplierUrl('http://supplier.example/offer'), false);
assert.strictEqual(isSafeGenericSupplierUrl('https://localhost/offer'), false);
assert.strictEqual(isSafeGenericSupplierUrl('https://127.0.0.1/offer'), false);
assert.strictEqual(isSafeGenericSupplierUrl('https://user:pass@supplier.example/offer'), false);
assert.strictEqual(isSafeGenericSupplierUrl('https://supplier.example:8443/offer'), false);
const isAnasOfferUrl = getPageFunction('isAnasOfferUrl', 'isSafeGenericSupplierUrl');
assert.strictEqual(isAnasOfferUrl('https://anassystem.com/dotnetclients/s/4v61x4fEKBJX9q4f'), true);
assert.strictEqual(isAnasOfferUrl('https://anas-system.com/clients/view/1688/0123456789abcdef0123456789abcdef?expires=1987654321'), true);

// The trusted MedList page can request a generic capture, but supplier pages
// receive only a data-returning bridge inside the isolated WebView.
assert.match(java, /addWebMessageListener\(web, "MedListNativeGeneric"/);
assert.match(java, /captureGenericSupplier\(message\.getData\(\), reply\)/);
assert.match(java, /addWebMessageListener\(capture, "MedListGenericCapture"/);
assert.match(java, /addDocumentStartJavaScript\(capture, captureScript, Collections\.singleton\("\*"\)\)/);
assert.match(java, /isSafeGenericSupplierPage/);
assert.match(java, /originHost\.equals\(pageHost\)/);
assert.match(java, /frameCount:document\.querySelectorAll\('iframe,frame'\)\.length/);
assert.match(java, /captured supplier document/);
assert.match(java, /12 \* 1024 \* 1024/);
assert.match(java, /documents\.size\(\) >= 64/);
assert.match(java, /totalHtmlChars/);
assert.match(java, /handler\.postDelayed\(\(\) -> \{/);
assert.match(java, /document\.querySelectorAll\('table tr'\)/);
assert.match(java, /document\.querySelectorAll\('iframe,frame'\)/);
assert.doesNotMatch(java, /if\(window===window\.top\)Array\.from\(document\.querySelectorAll\('iframe,frame'\)\)/);
assert.match(java, /f\.contentDocument/);
assert.match(java, /var scanChildren=function/);
assert.match(java, /scanChildren\(d,childKey,visited\)/);
assert.match(java, /new WeakSet\(\)/);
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

// Compile and exercise the exact nested diagnostics template literal.
const diagnosticsStart = page.indexOf('${diagnostics && Number(diagnostics.tables_seen || 0) > 0 ?');
const diagnosticsEnd = page.indexOf('<div class="stats">', diagnosticsStart);
assert(diagnosticsStart >= 0 && diagnosticsEnd > diagnosticsStart, 'Missing import diagnostics template');
const diagnosticsTemplate = page.slice(diagnosticsStart, diagnosticsEnd).trim();
const renderDiagnostics = new Function('diagnostics', 'return `' + diagnosticsTemplate + '`;');
const diagnosticsHtml = renderDiagnostics({
    tables_seen: 2, documents_captured: 3, rows_extracted: 4,
    generic_rows_detected: 4, generic_rows_rejected: 1, duplicate_tables: 1,
    repeated_row_signatures: 0,
    generic_rejection_reasons: {no_medicine_name_column: 1, row_not_medicine: 0}
});
assert.match(diagnosticsHtml, /1 rows without a medicine-name column/);

// Ordinary commits run checks only. One consolidated test APK is opt-in, while
// main retains its own production APK release path.
assert.match(workflow, /build-test-apk:/);
assert.match(workflow, /github\.event_name == 'workflow_dispatch'/);
assert.match(workflow, /build-main-apk:/);
assert.match(workflow, /cancel-in-progress: true/);
assert.match(workflow, /supplier-import-test-latest/);
assert.match(shareUpload, /BuildConfig\.APPLICATION_ID\.endsWith\("\.test"\)/);
assert.match(shareUpload, /PRODUCTION_ORIGIN = "https:\/\/medlist-new\.vercel\.app"/);
assert.match(gradleConfig, /buildConfig true/);
console.log('Generic supplier capture contract tests passed.');
