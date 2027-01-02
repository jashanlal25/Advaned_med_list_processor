const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const activityPath = path.join(__dirname, '..', 'app', 'src', 'main', 'java',
  'com', 'medlist', 'nativeapp', 'MainActivity.java');
const source = fs.readFileSync(activityPath, 'utf8');

// Native supplier archives carry an explicit supplier title in a small meta tag.
// Test the raw-text path used by Files-ready detection; DOMParser must not be needed.
const indexPath = path.join(__dirname, '..', '..', 'templates', 'index.html');
const indexSource = fs.readFileSync(indexPath, 'utf8');
const vendorStart = indexSource.indexOf('function extractVendorNameFromText(');
const vendorEnd = indexSource.indexOf('function detectBatchVendor(', vendorStart);
assert.ok(vendorStart >= 0 && vendorEnd > vendorStart, 'vendor detector must exist');
const vendorFunction = indexSource.slice(vendorStart, vendorEnd);
const vendorContext = { DOMParser: class { parseFromString() { throw new Error('native archive should not be DOM-parsed'); } } };
vm.runInNewContext(vendorFunction + String.fromCharCode(10) + 'globalThis.__extractVendor = extractVendorNameFromText;', vendorContext);
assert.equal(
  vendorContext.__extractVendor('<meta name="medlist-archive-version" content="3"><meta name="medlist-supplier-title" content="DOSANI MEDICOSE — Offer List">', true, 'ANAS_SUPPLIER_anassystem.com_1798880320375.HTM'),
  'DOSANI MEDICOSE',
  'native capture must extract DOSANI from the compact archive metadata without parsing the full file'
);
assert.equal(
  vendorContext.__extractVendor('<meta name="medlist-archive-version" content="3"><meta name="medlist-supplier-title" content="Med List Supplier Capture">', true, 'ANAS_SUPPLIER_anassystem.com_1798880320375.HTM'),
  '',
  'generic wrapper titles and hosting domains must not be mislabeled as the vendor'
);
assert.equal(
  vendorContext.__extractVendor('<script>var OFFLINE_META={offerId:"000141",shopTitle:"DOSANI MEDICOSE",shopAddr:"OFFICE NO 8"};</script>', true, 'ANAS_SUPPLIER_anassystem.com_1798880320375.HTM'),
  'DOSANI MEDICOSE',
  'Anas OFFLINE_META.shopTitle must be recognized as the actual supplier name'
);
assert.equal(
  vendorContext.__extractVendor('<meta name="medlist-archive-version" content="3"><script>var OFFLINE_META={offerId:"000141",shopTitle:"DOSANI MEDICOSE",shopAddr:"OFFICE NO 8"};</script>', true, 'ANAS_SUPPLIER_anassystem.com_1798880320375.HTM'),
  'DOSANI MEDICOSE',
  'native Anas archive must inspect OFFLINE_META before filename fallback'
);
console.log('Native supplier archive vendor detection tests passed.');
assert.ok(source.includes("normalized.contains(\"medicos\")"), "vendor fallback must inspect captured iframe titles");
assert.ok(indexSource.includes(".result-card .markdown-box"));
assert.ok(indexSource.includes("grid-template-columns: repeat(2, minmax(0, 1fr))"));
assert.ok(indexSource.includes("overflow-x: clip"));
assert.ok(indexSource.includes(".result-card .stat-item"));


// The Python offer parser accepts basic Tehseen rows with four cells.
// Keep native capture aligned with that contract so valid rows are not discarded.
assert.match(source, /c\.length\s*>=\s*4/);
assert.match(source, /c\[1\]\.textContent/);
assert.doesNotMatch(source, /c\.length\s*>=\s*6/);

// Opaque-origin Anas share pages may report null://null in JS; only a main-frame
// snapshot may be rebound to the WebView's already validated HTTPS supplier URL.
assert.match(source, /opaque_main_frame_url_rebound_to_validated_supplier_target/);
assert.match(source, /String nativeMainUrl = view\.getUrl\(\)/);
assert.match(source, /nativeMainUrl = target/);
assert.match(source, /String\(location\.href\|\|''\)/);
assert.match(source, /kind:'script-error'/);
assert.match(source, /sameSupplierSite\(nativeMainUri\.getHost\(\), supplierRoot\)/);

// The isolated WebView must reject an off-site main-frame redirect and cap output size.
assert.match(source, /if \(isTrustedTehseenPage\(request\.getUrl\(\)\.toString\(\)\)\) return false/);
assert.match(source, /!isTrustedTehseenPage\(url\)/);
assert.match(source, /html\.length\(\)\s*>\s*12\s*\*\s*1024\s*\*\s*1024/);
console.log('Tehseen Android capture contract tests passed.');

// The isolated page must use the real device viewport; 1x1 can change responsive DOM layout.
assert.match(source, /new ViewGroup\.LayoutParams\(ViewGroup\.LayoutParams\.MATCH_PARENT, ViewGroup\.LayoutParams\.MATCH_PARENT\)/);
assert.doesNotMatch(source, /addView\(capture, new ViewGroup\.LayoutParams\(1, 1\)\)/);

assert.match(source, /stage=dom-row-detection/);
assert.match(source, /tr\.item=/);
assert.match(source, /tableIds=/);


// The failed capture now reports the script, frame, resource and native request
// paths needed to distinguish a blank page shell from a blocked data request.
assert.match(source, /safeTehseenResourceLabel/);
assert.match(source, /shouldInterceptRequest/);
assert.match(source, /onReceivedHttpError/);
assert.match(source, /onConsoleMessage/);
assert.match(source, /getEntriesByType\('resource'\)/);
assert.match(source, /scriptSrcs/);
assert.match(source, /frameCount/);
assert.match(source, /androidNetwork=/);


// Tehseen's offer table is inside a same-origin iframe, not the outer shell.
assert.match(source, /frame\.contentDocument/);
assert.match(source, /d\.querySelectorAll\('tr\.item'\)/);
assert.match(source, /frameError/);


// Sandboxed Tehseen iframe is captured from within its own document at document start.
assert.match(source, /addWebMessageListener\(capture, "TehseenFrameCapture"/);
assert.match(source, /addDocumentStartJavaScript\(capture, frameScript, Collections\.singleton\("\*"\)\)/);
assert.match(source, /window===window\.top/);
assert.match(source, /window\['TehseenFrameCapture'\]\.postMessage/);
assert.match(source, /!mainFrame/);
assert.match(source, /frameUri\.getPath\(\)/);


// Do not send the first partial render; wait for the frame to finish loading
// and for its DOM to remain quiet before serializing the full offer table.
assert.match(source, /loaded=document\.readyState==='complete'/);
assert.match(source, /setTimeout\(send,2500\)/);
assert.match(source, /new MutationObserver\(schedule\)/);
assert.doesNotMatch(source, /new MutationObserver\(send\)/);


// The legacy live website posts every unknown supplier host to its old
// /fetch-vendor-link endpoint. The APK must intercept that request natively,
// so a production website deployment is not required for generic extraction.
assert.match(source, /addWebMessageListener\(web, "MedListNativeFetch"/);
assert.match(source, /genericFetchBridge/);
assert.match(source, /window\.fetch=function\(input,init\)/);
assert.match(source, /fetch-vendor-link/);
assert.match(source, /bridge\.postMessage\(JSON\.stringify\(\{action:'capture'/);
assert.match(source, /X-MedList-Row-Count/);
assert.match(source, /SUPPLIER_'\+safe/);
assert.ok(source.includes("h==='tehseentraders.com'"));
assert.ok(source.includes("host==='anas-system.com'||host==='anassystem.com'"));
// Guard the actual JavaScript string bug that previously disabled the whole interceptor.
assert.ok(source.includes("u.pathname.endsWith('/fetch-vendor-link')"));
assert.doesNotMatch(source, /u\.pathname\.replace/);
assert.doesNotMatch(source, /var legacyAnas=/);
assert.ok(source.includes("routeForHost(host)"));
assert.ok(source.includes("host==='anas-system.com'||host==='anassystem.com'"));
assert.match(source, /X-MedList-Capture-Route/);
// Match Med Offers' generic link capture behavior: wait for the native message bridge,
// scroll through lazy-loaded content, inventory iframe/srcdoc sources and accept only
// sandboxed opaque-origin frames that the supplier page explicitly declared.
assert.match(source, /attempts<200/);
assert.match(source, /Android native supplier capture bridge is unavailable/);
assert.match(source, /X-MedList-Capture-Route/);
assert.match(source, /driveScroll/);
assert.match(source, /scrollStable>=3/);
assert.match(source, /iframeSources:iframeSources/);
assert.match(source, /var compactTables=function\(d\)/);
assert.match(source, /srcdocLength/);
assert.match(source, /knownFrameHosts/);
assert.match(source, /declaredOpaqueFrame/);
assert.match(source, /data\.optJSONArray\("iframeSources"\)/);
assert.match(source, /snapshots>=32/);
// Match Med Offers' special frame fallback: inspect alam-offer-frame/qty_frame,
// separately load declared frame URLs when inaccessible or too sparse, and keep
// navigation restricted to declared iframe hosts.
assert.match(source, /alam-offer-frame/);
assert.match(source, /qty_frame/);
assert.match(source, /var fallback=special&&\(!accessible\|\|frameRows<=2\)/);
assert.match(source, /fallbackFrameUrls/);
assert.match(source, /visitedFallbackFrameUrls/);
assert.match(source, /fallbackFramesOpened/);
assert.match(source, /capture\.loadUrl\(fallbackUrl\)/);
assert.match(source, /knownFrameHosts\.contains\(normalizeCaptureHost\(uri\.getHost\(\)\)\)/);
assert.match(source, /lastChange=0;send\(\)/);
assert.ok(source.includes("var detectedMedicineRows=rows.filter(isMedicineRow).length"));
assert.ok(source.includes("var medicineRows=compactedMedicineRows"));
assert.ok(source.includes("compactedMedicineRows+=valid.length"));
assert.ok(source.includes("var cellValue=function(c)"));
assert.ok(source.includes("['class','data-name','data-code','data-disc','data-disc-suffix','data-tp','data-bonus','data-tax']"));
assert.ok(source.includes("cls=c.getAttribute('class')"));
assert.ok(source.includes("class='+quote+escapeHtml(cls)+quote"));

assert.ok(source.includes("c.querySelectorAll('input,textarea,select')"));
assert.ok(source.includes("var v=el.value"));
assert.ok(source.includes("var vendorName=findVendorName();"));
assert.ok(source.includes("vendorName:vendorName"));
assert.ok(source.includes("lastVendorName=''"));
assert.ok(source.includes("var vendorName=findVendorName();if(!bodyHtml||(bodyHtml===lastSent&&vendorName===lastVendorName))return;"));
assert.ok(source.includes("lastSent=bodyHtml;lastVendorName=vendorName;snapshots++;"));

assert.ok(source.includes("var offlineAt=src.indexOf('OFFLINE_META')"));
assert.ok(source.includes("metaText.indexOf('shopTitle')"));
assert.ok(source.includes("doc.put(\"vendorName\", data.optString(\"vendorName\", \"\"))"));
assert.ok(source.includes("captured.optString(\"vendorName\", \"\").trim()"));
assert.ok(source.includes("normalized.contains(\"medicos\")"));
assert.ok(source.includes("captured.optString(\"title\", \"\").trim()"));

assert.ok(source.includes("data-shop-title],[data-vendor-name],[data-supplier-name],[data-company-name]"));
assert.ok(source.includes("'vendorName','supplierName','companyName','businessName','storeName','dealerName'"));
const mobileTemplateSource = fs.readFileSync(path.join(__dirname, '..', '..', 'templates', 'index.html'), 'utf8');
assert.match(mobileTemplateSource, /batch-file-row/);
assert.match(mobileTemplateSource, /grid-template-areas: "icon info size" "actions actions actions"/);
assert.match(mobileTemplateSource, /batch-file-actions/);
assert.match(mobileTemplateSource, /box-sizing: border-box !important/);
assert.match(mobileTemplateSource, /body \{ width: auto; padding-left: 12px; padding-right: 12px; \}/);
const chatbotWidgetSource = fs.readFileSync(path.join(__dirname, '..', '..', 'templates', 'chatbot_widget.html'), 'utf8');
assert.match(chatbotWidgetSource, /position: fixed !important; top: auto !important; left: auto !important; right: 12px !important/);


assert.ok(source.includes("return n>=0&&"));
assert.ok(source.includes("i>n&&"));
assert.ok(source.includes("pkr"));
assert.ok(source.includes("medicineRows>0"));

// Large supplier pages (such as DOSANI's 535-item offer) must not be silently
// dropped because a single WebMessage exceeds the old 5 MiB/10 MiB limits.
assert.ok(source.includes("maxDocumentChars=9437184,chunkChars=131072"));
assert.ok(source.includes("kind:'document-start'"));
assert.ok(source.includes("kind:'document-chunk'"));
assert.ok(source.includes("kind:'document-end'"));
assert.ok(source.includes("postChunks('html',html);postChunks('bodyHtml',bodyHtml)"));
assert.ok(source.includes("bodyHtml=compactTables(document)"));
assert.ok(source.includes("var valid=tr.filter(isMedicineRow)"));
assert.ok(source.includes("lastSent=bodyHtml"));
assert.doesNotMatch(source, /var html=root\.outerHTML/);
assert.doesNotMatch(source, /bodyHtml=body\.innerHTML/);
assert.match(indexSource, /slice\(0, 256 \* 1024\)\.text\(\)/);
assert.ok(source.includes("message.getData().length() > 512 * 1024"));
assert.ok(source.includes("pendingDocumentMetadata"));
assert.ok(source.includes("pendingDocumentHtml"));
assert.ok(source.includes("pendingDocumentBody"));
assert.ok(source.includes("pendingHtmlNextChunk"));
assert.ok(source.includes("pendingBodyNextChunk"));
assert.ok(source.includes("chunkIndex != expectedChunk"));
assert.ok(source.includes("incomplete_document_chunk_stream"));
assert.ok(source.includes("window.__medListCaptureForce)window.__medListCaptureForce()"));
assert.doesNotMatch(source, /html\.length>5242880/);
assert.doesNotMatch(source, /html\.length\(\)\s*>\s*5\s*\*\s*1024\s*\*\s*1024/);
assert.match(source, /html\.length\(\) > 9 \* 1024 \* 1024/);
 // The supplier archive must not embed outerHTML as Base64 and then append bodyHtml
 // again: that duplicated the page and inflated files beyond Vercel's 4 MB limit.
assert.match(source, /String bodyHtml = doc\.optString\("bodyHtml", ""\)/);
assert.match(source, /bodyHtml\.getBytes\(StandardCharsets\.UTF_8\)/);
assert.doesNotMatch(source, /application\/x-medlist-source/);
assert.doesNotMatch(source, /Base64\.encodeToString\(raw, android\.util\.Base64\.NO_WRAP\)/);
assert.match(source, /bodyHtml\.length\(\) > 9 \* 1024 \* 1024/);


assert.match(source, /sendGenericCaptureProgress/);
assert.match(source, /sendGenericCaptureError/);
assert.match(source, /response\.put\("state", "completed"\)/);
assert.match(source, /response\.put\("route", "GENERIC"\)/);
assert.ok(source.includes("'X-MedList-Capture-Route':route"));
assert.ok(source.includes("routeForHost(p.host)"));
assert.match(source, /capture running/);
assert.match(source, /capture failed/);

function decodeJavaString(value) {
  let out = '';
  for (let i = 0; i < value.length; i += 1) {
    const ch = value[i];
    if (ch !== '\\') { out += ch; continue; }
    const next = value[++i];
    if (next === undefined) throw new Error('Dangling Java escape in generic bridge');
    const simple = {b:'\\b', t:'\\t', n:'\\n', f:'\\f', r:'\\r', '"':'"', "'":"'", '\\':'\\'};
    if (Object.prototype.hasOwnProperty.call(simple, next)) out += simple[next];
    else if (next === 'u') {
      while (value[i + 1] === 'u') i += 1;
      const hex = value.slice(i + 1, i + 5);
      if (!/^[0-9a-fA-F]{4}$/.test(hex)) throw new Error('Invalid Java unicode escape');
      out += String.fromCharCode(parseInt(hex, 16));
      i += 4;
    } else if (/[0-7]/.test(next)) {
      let octal = next;
      while (octal.length < 3 && /[0-7]/.test(value[i + 1] || '')) octal += value[++i];
      out += String.fromCharCode(parseInt(octal, 8));
    } else out += next;
  }
  return out;
}
const bridgeStart = source.indexOf('String genericFetchBridge =');
const bridgeEnd = source.indexOf('WebViewCompat.addDocumentStartJavaScript(web, genericFetchBridge', bridgeStart);
assert.ok(bridgeStart >= 0 && bridgeEnd > bridgeStart, 'generic fetch bridge block must exist');
const bridgeBlock = source.slice(bridgeStart, bridgeEnd);
const javaLiterals = [...bridgeBlock.matchAll(/(?:String genericFetchBridge\s*=\s*|\+\s*)"((?:\\.|[^"\\])*)"/g)];
assert.ok(javaLiterals.length > 5, 'generic fetch bridge fragments must be found');
const bridgeScript = javaLiterals.map(match => decodeJavaString(match[1])).join('');
assert.doesNotThrow(() => new vm.Script(bridgeScript), 'Java-decoded generic fetch bridge must be valid JavaScript');


(async () => {
  const nativeRequests = [];
  const legacyRequests = [];
  const nativeBridge = { postMessage: raw => nativeRequests.push(JSON.parse(raw)) };
  const webWindow = {
    MedListNativeFetch: nativeBridge,
    fetch: (input, init) => { legacyRequests.push({input, init}); return Promise.resolve('legacy-route'); }
  };
  const statusNode = {textContent:'', style:{}};
  const statusObservers = [];
  const TestMutationObserver = class { constructor(callback) { statusObservers.push(callback); } observe() {} };
  webWindow.MutationObserver = TestMutationObserver;
  const sandbox = {
    window: webWindow,
    document: {
      documentElement: {},
      getElementById: id => id === 'vendorLinkStatus' ? statusNode : null,
      addEventListener: () => {}
    },
    MutationObserver: TestMutationObserver,
    location: {href:'https://medlist-new.vercel.app/', origin:'https://medlist-new.vercel.app'},
    URL, Response, Map, Promise, Date, JSON,
    setTimeout: () => 1
  };
  vm.runInNewContext(bridgeScript, sandbox);
  const ssdResponsePromise = webWindow.fetch('/fetch-vendor-link', {
    method:'POST', headers:{'Content-Type':'application/json'},
    body:JSON.stringify({url:'https://med-list-online.vercel.app/list/ssd-medicos-a13fe9be4b044ff26347de47'})
  });
  await new Promise(resolve => setImmediate(resolve));
  const ssdRequest = nativeRequests[0];
  assert.equal(ssdRequest.url, 'https://med-list-online.vercel.app/list/ssd-medicos-a13fe9be4b044ff26347de47');
  nativeBridge.onmessage({data:JSON.stringify({id:ssdRequest.id,state:'started',route:'GENERIC'})});
  assert.match(statusNode.textContent, /Route: GENERIC/);
  statusNode.textContent = 'Captured 17 ANAS medicine rows and saved the offer in Files ready. You can now press Process.';
  statusObservers.forEach(observer => observer());
  assert.match(statusNode.textContent, /Route: GENERIC/);
  nativeBridge.onmessage({data:JSON.stringify({id:ssdRequest.id,state:'completed',route:'GENERIC',count:17,html:'<html>captured</html>'})});
  const ssdResponse = await ssdResponsePromise;
  assert.equal(ssdResponse.headers.get('X-MedList-Capture-Route'), 'GENERIC');
  assert.equal(ssdResponse.headers.get('X-MedList-Row-Count'), '17');

  const anasUrls = [
    'https://anas-system.com/clients/device-files/415657ee-5343-48cd-b5fc-2ac7a6e45dfd',
    'https://anas-system.com/clients/view/1688/0123456789abcdef0123456789abcdef?expires=1987654321',
    'https://anassystem.com/dotnetclients/s/Yu6Jin_MLR8Te3h6'
  ];
  for (const url of anasUrls) {
    webWindow.fetch('/fetch-vendor-link', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({url})
    });
  }
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(nativeRequests.map(x => x.url), [
    'https://med-list-online.vercel.app/list/ssd-medicos-a13fe9be4b044ff26347de47',
    ...anasUrls
  ], 'all three Anas URL formats must use native capture');
  assert.equal(legacyRequests.length, 0, 'Anas URLs must not call the stale production website endpoint');
  nativeBridge.onmessage({data:JSON.stringify({id:nativeRequests[1].id,state:'completed',route:'GENERIC',count:23,html:'<html>anas</html>'})});
  const anasResponse = await Promise.resolve();
  assert.match(statusNode.textContent, /Route: ANAS/);
  console.log('Native fetch bridge routes all Anas formats to Android capture and labels them ANAS.');
})().catch(error => { console.error(error); process.exitCode = 1; });


assert.match(source, /handler\.postDelayed\(timeout, 75000\)/);
assert.match(source, /document\.documentElement&&document\.body/);
assert.ok(source.includes("allFramesLoaded&&Date.now()-lastChange>1500"));
assert.ok(!source.includes("if(top&&scrollDone&&!topDone&&document.readyState==='complete'"));
assert.ok(source.includes("Date.now()-lastChange>5000"));
assert.ok(!source.includes("Date.now()-started>20000"));
assert.ok(source.includes("supplier_document_ready_timeout"));
assert.ok(source.includes("handler.postDelayed(() ->"));
assert.ok(source.includes("}, 75000);"));
assert.ok(source.includes("if(Date.now()-lastChange>700)send();"));
assert.ok(!source.includes("resourceCount!==lastResourceCount"));
assert.ok(!source.includes("Date.now()-started>8000"));
assert.ok(source.includes("handler.postDelayed(finish[0], 2500)"));
assert.ok(!source.includes("Date.now()-lastChange>4500"));
assert.ok(!source.includes("handler.postDelayed(finish[0], 6500)"));
assert.doesNotMatch(source, /document\.readyState==='complete'\)\{if\(top&&!scrollDone/);

// Decode the actual capture JavaScript and syntax-check it, inserting the dynamic
// session token expression that Java concatenates into the script at runtime.
const captureStart = source.indexOf('String captureScript =');
const captureEnd = source.indexOf('WebViewCompat.addWebMessageListener(capture', captureStart);
assert.ok(captureStart >= 0 && captureEnd > captureStart, 'native capture script must exist');
const captureBlock = source.slice(captureStart, captureEnd);
const captureParts = [...captureBlock.matchAll(/(?:String captureScript\s*=\s*|\+\s*)"((?:\\.|[^"\\])*)"/g)];
assert.ok(captureParts.length > 20, 'capture script string fragments must be found');
const captureScript = captureParts.map(m => decodeJavaString(m[1])).join('').replace('var session=;', "var session='ci-session';").replace('var fastAnasCapture=;', 'var fastAnasCapture=false;');
assert.doesNotThrow(() => new vm.Script(captureScript), 'Java-decoded native capture script must be valid JavaScript');

console.log('Legacy website generic supplier bridge contract tests passed.');
