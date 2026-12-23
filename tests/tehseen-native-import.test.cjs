const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '..', 'static', 'tehseen-native-import.js'), 'utf8');
const skrUrl = 'https://tehseentraders.com/offer-upload/index.php?open=u-dcee47f26c576138-skrmedicos-cash-22';
const pakUrl = 'https://tehseentraders.com/offer-upload/index.php?open=u-a22c551ddd9dd101-pakmedicinehouse000001c1';

function makeContext(withBridge = true) {
  const window = {};
  let posted = null;
  if (withBridge) {
    window.MedListNativeTehseen = {
      postMessage(message) { posted = JSON.parse(message); }
    };
  }
  vm.runInNewContext(source, {
    window,
    URL,
    Map,
    Promise,
    Error,
    Date,
    Number,
    JSON,
    setTimeout,
    clearTimeout
  });
  return { api: window.MedListTehseenImport, window, getPosted: () => posted };
}

async function run() {
  const context = makeContext();
  assert.equal(context.api.isTehseenUrl(skrUrl), true);
  assert.equal(context.api.isTehseenUrl(pakUrl), true);
  assert.equal(context.api.isTehseenUrl('http://tehseentraders.com/offer-upload/index.php?open=u-dcee47f26c576138-skrmedicos-cash-22'), false);
  assert.equal(context.api.isTehseenUrl('https://tehseentraders.com.evil.test/offer-upload/index.php?open=u-abcdefgh'), false);
  assert.equal(context.api.isTehseenUrl('https://tehseentraders.com/offer-upload/index.php?open=u-abcdefgh&next=x'), false);
  assert.deepEqual(
    Array.from(context.api.matchSuppliersFromLink(['S.K.R Medicos', 'Pak Medicine House', 'Other Supplier'], skrUrl)),
    ['S.K.R Medicos']
  );
  assert.deepEqual(
    Array.from(context.api.matchSuppliersFromLink(['S.K.R Medicos', 'Pak Medicine House', 'Other Supplier'], pakUrl)),
    ['Pak Medicine House']
  );
  assert.deepEqual(
    Array.from(context.api.matchSuppliersFromLink(['Pak Medicine'], pakUrl)),
    []
  );

  const nonNumericSuffixUrl = 'https://tehseentraders.com/offer-upload/index.php?open=u-x-pakmedicinehousex000001c1';
  assert.deepEqual(
    Array.from(context.api.matchSuppliersFromLink(['Pak Medicine House'], nonNumericSuffixUrl)),
    [],
    'A supplier prefix must only match when its suffix starts with a digit.'
  );
  assert.deepEqual(
    Array.from(context.api.matchSuppliersFromLink(['S. K. R. Medicos'], skrUrl)),
    ['S. K. R. Medicos'],
    'Supplier names with punctuation and spacing should normalize consistently.'
  );

  const captured = context.api.capture(pakUrl);
  const request = context.getPosted();
  assert.equal(request.action, 'capture');
  assert.equal(request.url, pakUrl);
  context.window.MedListNativeTehseen.onmessage({
    data: JSON.stringify({ id: request.id, count: 17, html: '<html><tbody id="myTable"></tbody></html>' })
  });
  const result = await captured;
  assert.equal(result.count, 17);
  assert.match(result.html, /myTable/);

  await assert.rejects(makeContext(false).api.capture(skrUrl), /updated Med List Android app/);
  console.log('Tehseen native import JS tests passed.');
}

run().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
