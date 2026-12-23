(function (root) {
  'use strict';

  const pending = new Map();
  let sequence = 0;
  const bridge = root.MedListNativeTehseen;

  if (bridge && typeof bridge.postMessage === 'function') {
    bridge.onmessage = function (event) {
      let response;
      try { response = JSON.parse(event.data); } catch (_) { return; }
      const request = pending.get(response.id);
      if (!request) return;
      clearTimeout(request.timer);
      pending.delete(response.id);
      if (response.error) {
        request.reject(new Error(String(response.error)));
      } else if (typeof response.html === 'string' &&
                 response.html.length > 0 &&
                 response.html.length <= 12 * 1024 * 1024 &&
                 Number.isInteger(Number(response.count)) &&
                 Number(response.count) > 0) {
        request.resolve({ html: response.html, count: Number(response.count) });
      } else {
        request.reject(new Error('Tehseen returned an empty or invalid offer list.'));
      }
    };
  }

  function parseTehseenUrl(raw) {
    let url;
    try { url = new URL(raw); } catch (_) { return null; }
    const values = url.searchParams.getAll('open');
    if (url.protocol !== 'https:' ||
        !['tehseentraders.com', 'www.tehseentraders.com'].includes(url.hostname.toLowerCase()) ||
        url.pathname !== '/offer-upload/index.php' ||
        url.username || url.password ||
        (url.port && url.port !== '443') ||
        url.hash ||
        values.length !== 1 ||
        [...url.searchParams.keys()].length !== 1 ||
        !/^u-[A-Za-z0-9_-]{8,200}$/.test(values[0])) return null;
    return { url, token: values[0] };
  }

  function isTehseenUrl(raw) {
    return Boolean(parseTehseenUrl(raw));
  }

  function matchSuppliersFromLink(supplierNames, raw) {
    const parsed = parseTehseenUrl(raw);
    if (!parsed || !Array.isArray(supplierNames)) return [];
    const normalize = value => String(value || '').normalize('NFKC').toLocaleLowerCase()
      .replace(/&amp;/g, '&').replace(/[^a-z0-9]+/g, '');
    const segments = parsed.token.split('-').map(normalize);
    return [...new Set(supplierNames.filter(name => {
      const key = normalize(name);
      if (!key) return false;
      return segments.some(segment => {
        if (segment === key) return true;
        const suffix = segment.slice(key.length);
        return segment.startsWith(key) && suffix.length > 0 && suffix[0] >= '0' && suffix[0] <= '9';
      });
    }))];
  }

  function capture(raw) {
    const parsed = parseTehseenUrl(raw);
    if (!parsed) return Promise.reject(new Error('Paste a valid secure Tehseen Traders offer link.'));
    if (!bridge || typeof bridge.postMessage !== 'function') {
      return Promise.reject(new Error(
        'Tehseen link import needs the updated Med List Android app. Open Med List in the Android app and try again.'
      ));
    }

    return new Promise((resolve, reject) => {
      const id = 'tehseen-' + Date.now() + '-' + (++sequence);
      const timer = setTimeout(() => {
        pending.delete(id);
        reject(new Error('Tehseen did not return the medicine list. Check the link and retry.'));
      }, 52000);
      pending.set(id, { resolve, reject, timer });
      try {
        bridge.postMessage(JSON.stringify({
          action: 'capture',
          id: id,
          url: parsed.url.href
        }));
      } catch (_) {
        clearTimeout(timer);
        pending.delete(id);
        reject(new Error('Med List could not start the Tehseen capture. Close and reopen the app, then retry.'));
      }
    });
  }

  root.MedListTehseenImport = { isTehseenUrl, capture, matchSuppliersFromLink };
})(window);
