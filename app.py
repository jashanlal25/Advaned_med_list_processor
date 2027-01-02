from flask import Flask, render_template, request, send_file, jsonify, redirect, session, Response
from werkzeug.utils import secure_filename
import os
import io
import re
import sys
import json
import secrets

# Add list_to_htm to path for importing update_htm functions
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'list_to_htm'))
sys.path.insert(0, os.path.dirname(__file__))

# --- Lazy heavy-import loading (share-target startup optimization) -------------
# BeautifulSoup (~1.3s) and search_medicines/PyPDF2 (~0.7s) are only needed by
# processing routes, never by /share-target (which only validates an extension,
# base64-encodes bytes and renders a template). Each name below is a thin
# callable that performs the real import on first use, then rebinds the module
# global to the imported symbol — so /share-target never pays the import cost
# while every other route behaves exactly as before.
import importlib as _importlib

def _lazy(module_name, name):
    def _call(*args, **kwargs):
        fn = getattr(_importlib.import_module(module_name), name)
        globals()[name] = fn
        return fn(*args, **kwargs)
    return _call

for _n in ('parse_discount_value', 'generate_item_row', 'generate_section_header',
           'generate_js_vars_full', 'generate_js_vars_simple', 'generate_js_vars_createrows',
           'generate_js_if_blocks', 'generate_js_if_blocks_pdf', 'generate_js_if_blocks_whatsapp',
           'update_htm', 'generate_html_new_format'):
    globals()[_n] = _lazy('update_htm', _n)
del _n

BeautifulSoup = _lazy('bs4', 'BeautifulSoup')

def _get_searcher():
    """Lazily import MedicineSearcher; returns None (with a printed error) if
    the import fails, mirroring the previous module-level try/except."""
    try:
        from search_medicines import MedicineSearcher
    except ImportError as e:
        print(f"Error importing search_medicines: {e}")
        return None
    return MedicineSearcher

# Optional timing instrumentation for the share-target request path.
# Enable with SHARE_TIMING=1. Logs stage timings only — never file contents.
SHARE_TIMING = bool(os.environ.get('SHARE_TIMING'))

def _tlog(label, t0):
    if SHARE_TIMING:
        import sys as _s
        print(f'[share-timing] {label}: {time.perf_counter() - t0:.4f}s',
              file=_s.stderr)

def decompress_if_needed(data):
    """Auto-detect and decompress gzip data, return original bytes if not compressed."""
    try:
        return gzip_module.decompress(data)
    except (OSError, Exception):
        return data

app = Flask(__name__, static_folder=os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static'), static_url_path='/static')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size
app.secret_key = os.environ.get('SECRET_KEY') or secrets.token_hex(32)

# The neutral trial alias is an order-PDF endpoint, not another app entry point.
PDF_PUBLIC_HOST = 'q7m4x9p2.vercel.app'
PDF_PUBLIC_ORIGIN = 'https://' + PDF_PUBLIC_HOST

@app.before_request
def restrict_neutral_pdf_host():
    hostname = request.host.split(':', 1)[0].lower().rstrip('.')
    if hostname == PDF_PUBLIC_HOST:
        if request.path != '/order/pdf' or request.method != 'POST':
            return Response('Not Found', status=404, mimetype='text/plain',
                            headers={'Cache-Control': 'no-store'})


from chatbot_bp import chatbot_bp
app.register_blueprint(chatbot_bp)

# The Android download blueprint is a separate module for local tests and
# maintainability. Vercel's Python bundler has intermittently omitted that
# root-level module despite includeFiles, which prevented app.py from loading.
# Keep a self-contained fallback route so the whole application remains
# available even if the optional blueprint module is absent in the function bundle.
try:
    from android_download import android_download
except ModuleNotFoundError as _android_import_error:
    if _android_import_error.name != 'android_download':
        raise

    @app.route('/download/android', methods=['GET', 'HEAD'])
    def download_android_fallback():
        import io as _io
        from http.client import HTTPException as _HTTPException
        from urllib.error import URLError as _URLError
        from urllib.request import Request as _Request, urlopen as _urlopen
        from flask import make_response as _make_response

        apk_filename = 'MedList-Main.apk'
        apk_url = ('https://github.com/jashanlal25/Advaned_med_list_processor/'
                   'releases/download/main-latest/' + apk_filename)
        max_apk_bytes = 32 * 1024 * 1024
        upstream_request = _Request(apk_url, headers={
            'User-Agent': 'MedList-APK-Download',
            'Accept': 'application/octet-stream',
        })
        try:
            with _urlopen(upstream_request, timeout=20) as upstream:
                if upstream.status != 200:
                    raise ValueError('Unexpected upstream status')
                data = upstream.read(max_apk_bytes + 1)
                expected = upstream.headers.get('Content-Length')
                if (len(data) > max_apk_bytes or not data.startswith(b'PK\\x03\\x04')
                        or (expected is not None and len(data) != int(expected))):
                    raise ValueError('Invalid or incomplete APK response')
        except (_URLError, OSError, ValueError, _HTTPException) as error:
            app.logger.warning('APK download failed (%s)', type(error).__name__)
            response = _make_response(
                'Android download is temporarily unavailable. Please try again.', 502)
            response.headers['Cache-Control'] = 'no-store'
            response.headers['Retry-After'] = '30'
            return response

        response = send_file(_io.BytesIO(data),
                             mimetype='application/vnd.android.package-archive',
                             as_attachment=True, download_name=apk_filename,
                             conditional=False, etag=False)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

else:
    app.register_blueprint(android_download)

from order_pdf import order_pdf
app.register_blueprint(order_pdf)

@app.route('/html_file_logos/<path:filename>')
def html_file_logo(filename):
    """Serve bundled MedList logo assets used by the shared web/APK header."""
    from flask import send_from_directory
    return send_from_directory(os.path.join(app.root_path, 'html_file_logos'), filename)


@app.after_request
def add_pwa_headers(response):
    """Make the PWA manifest / service worker installable.

    - Serve the manifest with a standard manifest media type.
    - Let the service worker at /static/service-worker.js control the whole
      app scope ('/'), otherwise its default scope would be limited to /static/.
    """
    path = request.path
    if path == '/static/manifest.json':
        response.headers['Content-Type'] = 'application/manifest+json; charset=utf-8'
        response.headers['Cache-Control'] = 'no-store'
    elif path == '/static/service-worker.js':
        response.headers['Service-Worker-Allowed'] = '/'
        response.headers['Cache-Control'] = 'no-cache, max-age=0, must-revalidate'
    return response

# UUID-keyed result store. Keys are unguessable tokens returned to the originating
# client — no shared fixed keys that one user could use to read another's data.
RESULT_TTL = 300  # seconds
processed_results = {}  # {token: {'data': ..., 'expires_at': float}}


def _store_result(data: dict) -> str:
    import time as _t
    token = secrets.token_urlsafe(32)
    now = _t.time()
    expired = [k for k, v in processed_results.items() if v['expires_at'] < now]
    for k in expired:
        del processed_results[k]
    processed_results[token] = {'data': data, 'expires_at': now + RESULT_TTL}
    return token


def _get_result(token: str):
    import time as _t
    entry = processed_results.get(token)
    if not entry:
        return None
    if _t.time() > entry['expires_at']:
        del processed_results[token]
        return None
    return entry['data']

def _fmt_tp(text):
    """Strip text to a clean numeric TP string like '2188.75'. Returns '' if non-numeric."""
    if not text:
        return ""
    cleaned = ''.join(ch for ch in text if ch.isdigit() or ch == '.')
    if not cleaned:
        return ""
    try:
        return f"{float(cleaned):.2f}"
    except ValueError:
        return ""

def process_htm_content(html_content, decrease_value=1, stock_format=False, new_format=False, discount_end_mark='keep'):
    """Process HTM content and extract medicine names with discount rates.

    Each result also carries the extra fields needed by the new-format generator:
    code, tp, bonus, tax. Tax defaults to '0.00' when the input does not carry it.
    """
    soup = BeautifulSoup(html_content, "html.parser")
    results = []
    # Native supplier archives contain page/frame documents assembled by the
    # rendered-WebView extractor. Parse those rows generically instead of
    # assuming they are Tehseen's legacy fixed-column layout or Anas new format.
    native_supplier_archive = bool(soup.find("article", class_="medlist-document"))

    if new_format and not native_supplier_archive:
        from encoded_rows import decode_item_rows
        decode_item_rows(soup)
        # New format: <tr class="item-row"> with data-disc/data-bonus attributes .main
        items = soup.find_all("tr", class_="item-row")
        for item in items:
            columns = item.find_all("td")
            if len(columns) < 2:
                continue

            # Name is in td.cell-name (td[1])
            name_td = item.find("td", class_="cell-name")
            medicine_name = (name_td.text.strip() if name_td else columns[1].text.strip()).title()

            # Prefer an explicit data-disc value (including zero); use bonus only when discount is absent
            disc_attr = item.get("data-disc", "").strip()
            disc_suffix_attr = item.get("data-disc-suffix", "").strip()
            bonus_attr = item.get("data-bonus", "").strip()
            tp_attr = item.get("data-tp", "").strip()
            tax_attr = item.get("data-tax", "").strip()

            try:
                disc_num = float(disc_attr) if disc_attr else 0.0
            except ValueError:
                disc_num = 0.0

            # Detect original ending mark from data-disc-suffix
            original_end_mark = ''
            if disc_suffix_attr and len(disc_suffix_attr) == 1 and disc_suffix_attr in '.,;:':
                original_end_mark = disc_suffix_attr

            # NET-priced offers keep their original discount, including 0.00%.
            net_offer = bool(re.search(r'\d\s*NET\b', bonus_attr, re.IGNORECASE))
            if disc_attr:
                if not net_offer:
                    disc_num -= decrease_value

                # Apply ending mark based on user selection
                if discount_end_mark == 'keep':
                    # Keep the original mark (or no mark if there wasn't one)
                    ending = original_end_mark
                elif discount_end_mark == '':
                    # Strip all marks
                    ending = ''
                else:
                    # Apply the selected mark
                    ending = discount_end_mark

                discount_rate = f"{disc_num:.2f}%{ending}"
            elif bonus_attr:
                discount_rate = bonus_attr
            else:
                discount_rate = "0.00%"

            # Code: prefer first <td> text, fall back to data-id stripped of trailing digits
            code = columns[0].text.strip() if columns else ""

            results.append({
                'name': medicine_name,
                'discount': discount_rate,
                'code': code,
                'tp': _fmt_tp(tp_attr),
                'bonus': bonus_attr,
                'tax': _fmt_tp(tax_attr) or "0.00",
            })

    elif not native_supplier_archive:
        # Default / stock format: <tr class="item">
        items = soup.find_all("tr", class_="item")
        # Column layouts differ:
        #   Stock format:  [SR#, Code, Name, Disc%, T.P, Box, Pcs, Cost, Amount]
        #   Default offer: [Code, Name, Order(qty), Disc%, Bonus, T.P (colspan=2)]
        if stock_format:
            name_index, code_index, disc_index = 2, 1, 3
            tp_index, bonus_index, tax_index = 4, None, None
        else:
            name_index, code_index, disc_index = 1, 0, 3
            bonus_index = 4
            # Auto-detect TP and Tax columns by checking first item row column count:
            #   5 cols → basic old (no TP, no Tax)
            #   6 cols → old with TP, no Tax
            #   7 cols → old with TP + Tax
            first_item = items[0] if items else None
            first_cols = len(first_item.find_all("td")) if first_item else 6
            if first_cols >= 7:
                tp_index, tax_index = 5, 6
            elif first_cols >= 6:
                tp_index, tax_index = 5, None
            else:
                tp_index, tax_index = None, None

        for item in items:
            columns = item.find_all("td")
            if len(columns) >= 4:
                # Extract medicine name and apply title case
                medicine_name = columns[name_index].text.strip().title()
                discount_rate = columns[disc_index].text.strip()
                code = columns[code_index].text.strip() if code_index < len(columns) else ""
                bonus_text = (columns[bonus_index].text.strip()
                              if bonus_index is not None and bonus_index < len(columns)
                              else "")
                tp_text = (columns[tp_index].text.strip()
                           if tp_index is not None and tp_index < len(columns)
                           else "")
                tax_text = (columns[tax_index].text.strip()
                            if tax_index is not None and tax_index < len(columns)
                            else "0.00")

                # A NET amount in the bonus column exempts this item from discount reduction.
                net_offer = bool(re.search(r'\d\s*NET\b', bonus_text, re.IGNORECASE))

                # Extract numeric part and any additional separators
                original_discount = discount_rate
                percent_pos = original_discount.find('%')

                if percent_pos != -1:
                    # Has a percentage - extract numeric part and detect ending mark
                    num_part = original_discount[:percent_pos+1]  # Include the %
                    after_percent = original_discount[percent_pos+1:].strip()

                    # Detect original ending mark
                    original_end_mark = ''
                    if after_percent and len(after_percent) == 1 and after_percent in '.,;:':
                        original_end_mark = after_percent

                    try:
                        rate_value = float(num_part.strip('%'))
                        if not net_offer:
                            rate_value -= decrease_value

                        # Apply ending mark based on user selection
                        if discount_end_mark == 'keep':
                            # Keep the original mark (or no mark if there wasn't one)
                            ending = original_end_mark
                        elif discount_end_mark == '':
                            # Strip all marks
                            ending = ''
                        else:
                            # Apply the selected mark
                            ending = discount_end_mark

                        discount_rate = f"{rate_value:.2f}%{ending}"
                    except ValueError:
                        # If conversion fails, keep the original
                        discount_rate = original_discount
                else:
                    # No percentage found, treat as special case (like TP, NET, etc.)
                    # Non-percentage values (NET, TP, plain amounts) are never discounted.
                    discount_rate = original_discount

                results.append({
                    'name': medicine_name,
                    'discount': discount_rate,
                    'code': code,
                    'tp': _fmt_tp(tp_text),
                    'bonus': bonus_text,
                    'tax': _fmt_tp(tax_text) or "0.00",
                })

    # Generic supplier fallback: preserve the established Anas/Tehseen parsers
    # above and only add rows from unfamiliar table layouts.
    try:
        from medicine_html_extractor import extract_generic_medicine_rows
        generic_rows, _generic_diagnostics = extract_generic_medicine_rows(
            html_content, include_known_row_classes=native_supplier_archive
        )
        known_keys = {
            (str(item.get('name', '')).strip().casefold(),
             str(item.get('code', '')).strip().casefold())
            for item in results
        }
        for row in generic_rows:
            key = (str(row.get('name', '')).strip().casefold(),
                   str(row.get('code', '')).strip().casefold())
            if key in known_keys:
                continue
            original_discount = str(row.get('discount') or '0.00%').strip()
            discount_rate = original_discount
            match = re.match(r'^\s*(-?\d+(?:\.\d+)?)\s*%', original_discount)
            if match and not re.search(r'\d\s*NET\b', row.get('bonus', ''), re.IGNORECASE):
                try:
                    value = float(match.group(1)) - decrease_value
                    after_percent = original_discount[match.end():].strip()
                    original_mark = after_percent if len(after_percent) == 1 and after_percent in '.,;:' else ''
                    ending = original_mark if discount_end_mark == 'keep' else discount_end_mark
                    discount_rate = f"{value:.2f}%{ending}"
                except ValueError:
                    pass
            results.append({
                'name': str(row.get('name', '')).upper(),
                'discount': discount_rate,
                'code': row.get('code', ''),
                'tp': _fmt_tp(row.get('tp', '')),
                'bonus': row.get('bonus', ''),
                'tax': _fmt_tp(row.get('tax', '')) or '0.00',
                'raw_data': row.get('raw_data', ''),
            })
            known_keys.add(key)
    except Exception as error:
        app.logger.warning("Generic supplier extraction skipped: %s", type(error).__name__)

    return results

def generate_text_output(results, separator=',', extended=False):
    """Generate text file content from results.

    extended=False -> 'Name----- Disc%,'  (legacy, byte-compatible with old behaviour)
    extended=True  -> 'Name----- Disc%|tp|bonus|tax'  (no trailing separator)
    """
    lines = []
    for item in results:
        discount = item['discount']
        if extended:
            tp = item.get('tp', '') or ''
            bonus = item.get('bonus', '') or ''
            tax = item.get('tax', '') or '0.00'
            disc_field = f"{discount}{separator}" if separator and not discount.endswith(separator) else discount
            output_line = f"{item['name']}----- {disc_field}|{tp}|{bonus}|{tax}"
        else:
            if separator and not discount.endswith(separator):
                output_line = f"{item['name']}----- {discount}{separator}"
            else:
                output_line = f"{item['name']}----- {discount}"
        lines.append(output_line)
    return '\n'.join(lines)

@app.route('/')
def index():
    return render_template('index.html', current_page='home')

@app.route('/deduplicate')
def deduplicate():
    return render_template('deduplicate.html', current_page='deduplicate')

@app.route('/make_html')
def make_html():
    return render_template('make_html.html', current_page='make_html')

@app.route('/share', methods=['POST', 'GET'])
def share():
    # Handle share target from PWA
    if request.method == 'POST':
        return share_target()
    return redirect('/?shared=true')


# Supplier offer links are deliberately restricted to known vendor hosts and URL shapes.
# The vendor HTML is downloaded as data only; no supplier JavaScript is executed.
def _download_vendor_offer(url):
    from http.client import HTTPSConnection, HTTPException
    from urllib.parse import urlsplit, parse_qs

    try:
        parsed = urlsplit((url or '').strip())
        host = (parsed.hostname or '').lower().rstrip('.')
        if (parsed.scheme != 'https' or parsed.username or parsed.password
                or parsed.fragment or (parsed.port not in (None, 443))):
            raise ValueError('Use a secure HTTPS offer link from Tehseen Traders or Anas System.')

        path = parsed.path or '/'
        query = parsed.query
        if host in ('tehseentraders.com', 'www.tehseentraders.com'):
            values = parse_qs(query, keep_blank_values=True)
            token = values.get('open', [''])[0]
            if (path != '/offer-upload/index.php' or len(values) != 1
                    or len(values.get('open', [])) != 1
                    or not re.fullmatch(r'u-[A-Za-z0-9_-]{8,200}', token)):
                raise ValueError('This is not a valid Tehseen Traders offer link.')
            provider, table_id, row_class = 'tehseen', 'myTable', 'item'
        elif host == 'anassystem.com':
            token = path.rsplit('/', 1)[-1]
            if (not re.fullmatch(r'/dotnetclients/s/[A-Za-z0-9_-]{8,128}', path)
                    or query):
                raise ValueError('This is not a valid Anas System offer link.')
            provider, table_id, row_class = 'anas', 'itemsBody', 'item-row'
        elif host == 'anas-system.com':
            signed_view = (
                re.fullmatch(r'/clients/view/[0-9]{1,20}/[A-Fa-f0-9]{32}', path)
                and re.fullmatch(r'expires=[0-9]{1,12}', query)
            )
            device_file = (
                re.fullmatch(
                    r'/clients/device-files/[A-Fa-f0-9]{8}-[A-Fa-f0-9]{4}-'
                    r'[A-Fa-f0-9]{4}-[A-Fa-f0-9]{4}-[A-Fa-f0-9]{12}', path
                )
                and not query
            )
            if not (signed_view or device_file):
                raise ValueError('This is not a valid Anas System offer link.')
            token = path.rsplit('/', 1)[-1]
            provider, table_id, row_class = 'anas', 'itemsBody', 'item-row'
        else:
            raise ValueError('Only Tehseen Traders and Anas System offer links are supported.')

        limit = 8 * 1024 * 1024
        connection = HTTPSConnection(host, timeout=20)
        try:
            request_path = path + (('?' + query) if query else '')
            connection.request('GET', request_path, headers={
                'User-Agent': 'Mozilla/5.0 (compatible; MedList Offer Import)',
                'Accept': 'text/html',
            })
            with connection.getresponse() as response:
                if response.status in (301, 302, 303, 307, 308):
                    raise ValueError('The supplier redirected this link. Ask for a fresh direct offer link.')
                if response.status in (401, 403, 404, 410):
                    raise ValueError('The supplier link is unavailable or has expired. Ask for a fresh link.')
                if response.status != 200 or response.headers.get_content_type() != 'text/html':
                    raise ValueError('The supplier link did not return an HTML offer page.')
                html = response.read(limit + 1)
                if len(html) > limit:
                    raise ValueError('The supplier offer page exceeds the 8 MB limit.')
        except (OSError, HTTPException):
            raise ValueError('Could not download the supplier offer. Check your connection and try again.') from None
        finally:
            connection.close()

        # Anas System may serve a SHOWCASE wrapper whose medicine rows are
        # encoded in an inline script and inserted into itemsBody by JavaScript.
        # Decode only the known data format; never execute supplier JavaScript.
        from supplier_showcase import decode_showcase_html
        decoded_html = decode_showcase_html(html.decode('utf-8', errors='replace'))
        # Supplier responses can contain a complete medicine table without the
        # optional final HTML closing tag. Validate the actual expected table
        # and medicine rows below instead of rejecting on document suffix.
        soup = BeautifulSoup(decoded_html, 'html.parser')
        table = soup.find('tbody', id=table_id)
        rows = table.find_all('tr', class_=row_class, recursive=False) if table else []
        if not rows:
            raise ValueError('No medicine rows were found in the supplier offer. Ask for a fresh link or contact the vendor.')
        safe_token = re.sub(r'[^A-Za-z0-9_-]', '', token)[:80]
        filename = f'{provider.upper()}_{safe_token}.HTM'
        # Save the decoded, inert HTML so the existing Process workflow sees
        # the same medicine rows that Billmate Inventory import reads.
        return decoded_html.encode('utf-8'), filename
    except ValueError:
        raise
    except Exception:
        raise ValueError('Could not read this supplier offer link. Please check the link and try again.') from None


@app.route('/fetch-vendor-link', methods=['POST'])
def fetch_vendor_link():
    payload = request.get_json(silent=True) or {}
    url = payload.get('url', '')
    if not isinstance(url, str) or not url.strip() or len(url) > 2048:
        return jsonify({'error': 'Paste a valid supplier offer link.'}), 400
    try:
        html, filename = _download_vendor_offer(url)
    except ValueError as error:
        return jsonify({'error': str(error)}), 400
    response = send_file(io.BytesIO(html), mimetype='text/html',
                         as_attachment=True, download_name=filename,
                         max_age=0)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-MedList-Filename'] = filename
    # Report the validated medicine-row count to the client for its save message.
    soup = BeautifulSoup(html.decode('utf-8', errors='replace'), 'html.parser')
    if filename.startswith('ANAS_'):
        table = soup.find('tbody', id='itemsBody')
        row_class = 'item-row'
    else:
        table = soup.find('tbody', id='myTable')
        row_class = 'item'
    rows = table.find_all('tr', class_=row_class, recursive=False) if table else []
    response.headers['X-MedList-Row-Count'] = str(len(rows))
    return response

@app.route('/upload', methods=['POST'])
def upload_file():
    if 'file' not in request.files:
        return jsonify({'error': 'No file uploaded'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400

    if not file.filename.lower().endswith(('.htm', '.html')):
        return jsonify({'error': 'Please upload an HTM or HTML file'}), 400

    # Get decrease value from form (default to 1 if not provided)
    try:
        decrease_value = float(request.form.get('decrease_value', 0))
    except ValueError:
        decrease_value = 0

    # Get separator from form (default to comma)
    separator = request.form.get('separator', ',')

    # Get stock format checkbox (default to False)
    stock_format = request.form.get('stock_format', 'false').lower() == 'true'

    # Get new format checkbox (default to False)
    new_format = request.form.get('new_format', 'false').lower() == 'true'

    # Output format: 'old' (default, name+disc only) or 'extended' (with code|tp|bonus|tax)
    output_format = request.form.get('output_format', 'old').lower()
    extended_output = output_format == 'extended'

    # Get discount ending mark preference (default to 'keep')
    discount_end_mark = request.form.get('discount_end_mark', 'keep')

    try:
        try:
            html_content = file.read().decode('utf-8')
        except UnicodeDecodeError:
            file.seek(0)
            html_content = file.read().decode('latin-1')

        results = process_htm_content(html_content, decrease_value, stock_format, new_format, discount_end_mark)
        # A native supplier capture must never appear successfully processed with
        # zero items. Return parser diagnostics so a bad compact archive is visible.
        native_archive = bool(BeautifulSoup(html_content, "html.parser").find("article", class_="medlist-document"))
        if native_archive and not results:
            from medicine_html_extractor import collect_import_diagnostics
            diagnostics = collect_import_diagnostics(html_content, results)
            return jsonify({
                'error': 'Supplier page was captured, but no medicine rows could be extracted.',
                'details': 'The compacted archive has no rows accepted by the medicine parser. Re-import using the updated capture build.',
                'diagnostics': diagnostics
            }), 422
        text_output = generate_text_output(results, separator, extended=extended_output)

        filename_base = os.path.splitext(secure_filename(file.filename))[0]
        output_filename = f"{filename_base}_name_with_%.txt"
        token = _store_result({
            'text': text_output,
            'filename': output_filename,
            'results': results
        })

        return jsonify({
            'success': True,
            'results': results,
            'text_output': text_output,
            'filename': output_filename,
            'download_token': token,
            'count': len(results),
            'decrease_value': decrease_value
        })
    except Exception as e:
        import traceback
        error_details = traceback.format_exc()
        return jsonify({
            'error': f'Error processing file: {str(e)}',
            'details': error_details
        }), 500

@app.route('/download')
def download_file():
    data = _get_result(request.args.get('token', ''))
    if not data:
        return "No file to download or token expired", 404

    buffer = io.BytesIO()
    buffer.write(data['text'].encode('utf-8'))
    buffer.seek(0)

    return send_file(
        buffer,
        as_attachment=True,
        download_name=data['filename'],
        mimetype='text/plain'
    )

# ============ DEDUPLICATION FUNCTIONALITY ============

def normalize_name(name):
    """Normalize item name for matching.

    Removes extra spaces, punctuation, and standardizes format to catch variations.
    Examples:
    - "Augmentin 625 Tab" == "Augmentin 625Mg Tab."
    - "Betaderm N M Cream" == "Betaderm Nm Cream"
    - "Tab" == "Tab." == "Tablet"
    """
    name = name.lower().strip()

    # Remove special characters completely (backtick, period, comma, hyphen, etc.)
    name = re.sub(r'[`.,;:\'\"-]', '', name)

    # Remove/normalize dosage units: 625mg, 625 mg, 625Mg all become 625
    name = re.sub(r'(\d+)\s*(?:mg|ml|mcg|iu|units?)', r'\1', name)

    # Normalize common abbreviations
    name = re.sub(r'\btabs?\b', 'tablet', name)  # Tab, Tabs -> Tablet
    name = re.sub(r'\btablet\b', 'tablet', name)  # Standardize
    name = re.sub(r'\bcaps?\b', 'capsule', name)  # Cap, Caps -> Capsule
    name = re.sub(r'\binjs?\b', 'injection', name)  # Inj, Injs -> Injection
    name = re.sub(r'\bsyp\b', 'syrup', name)  # Syp -> Syrup
    name = re.sub(r'\bsyrup\b', 'syrup', name)  # Standardize
    name = re.sub(r'\bcream\b', 'cream', name)
    name = re.sub(r'\bointment\b', 'ointment', name)

    # Remove spaces between single letters (N M -> NM)
    name = re.sub(r'\b([a-z])\s+([a-z])\b', r'\1\2', name)

    # Clean up spaces
    name = ' '.join(name.split())

    # Handle common typos
    name = name.replace('alvostan', 'alvoston')

    # Remove variant descriptors
    name = re.sub(r'\b(new|old|fresh|large|small|platinum|generic|standard)\b', '', name)
    name = re.sub(r'\b(bosch|sami|hilton|getz|abbott|abbot|horizon|searle|martin dow|highnoon)\b', '', name)

    # Final cleanup
    name = ' '.join(name.split())

    return name

def quick_match(norm1, norm2):
    """Fast matching - checks if names are likely the same item.

    Uses quick heuristics instead of expensive Levenshtein distance.
    """
    if norm1 == norm2:
        return True

    # If one name is contained in the other (after normalization)
    if len(norm1) > 5 and len(norm2) > 5:
        if norm1 in norm2 or norm2 in norm1:
            return True

    # Split into tokens and compare
    tokens1 = set(norm1.split())
    tokens2 = set(norm2.split())

    # If they share significant common tokens
    common = tokens1 & tokens2
    total = tokens1 | tokens2

    if len(total) > 0:
        similarity = len(common) / len(total)
        # If 70% or more tokens match, consider them the same
        if similarity >= 0.70:
            return True

    return False

def clean_removed_line(line):
    """Normalize spacing in a removed line so the removed-items output reads cleanly.

    Collapses runs of whitespace around the "-----" separator and trims the ends,
    keeping the original "Name----- value" shape.
    """
    line = line.strip()
    if '-----' not in line:
        return re.sub(r'\s+', ' ', line)

    name, _, value = line.partition('-----')
    name = re.sub(r'\s+', ' ', name).strip()
    value = re.sub(r'\s+', ' ', value).strip()
    return f'{name}----- {value}' if value else f'{name}-----'

def deduplicate_items(text_content):
    """Deduplicate items by keeping the highest discount percentage for each item name.

    Uses fast matching to catch similar names (e.g., "Alvostan" vs "Alvoston").

    Returns: (deduplicated_text, removed_text, stats_dict)
    """
    best_items = {}
    order = []
    all_items = []
    name_groups = {}  # Track which names map to which canonical name

    for line in text_content.split('\n'):
        line = line.strip()
        if not line or '-----' not in line:
            continue

        # Split by ----- to separate item name from details
        parts = line.split('-----', 1)
        if len(parts) < 2:
            continue

        # Extract item name (remove line number if present)
        name_part = parts[0].strip()
        if '\t' in name_part:
            name_part = name_part.split('\t', 1)[1].strip()

        item_name = name_part

        # Extract percentage value from the second part
        details = parts[1]
        match = re.search(r'(\d+\.?\d*)%', details)

        if match:
            try:
                discount_value = float(match.group(1))
            except ValueError:
                discount_value = -1.0
        else:
            discount_value = -1.0

        all_items.append((item_name, discount_value, line))

        # Normalize name for matching
        normalized = normalize_name(item_name)

        # Find canonical name (group key)
        canonical_name = None

        # Check if we already have this exact normalized name
        if normalized in name_groups:
            canonical_name = name_groups[normalized]
        else:
            # Check for similar names using FAST matching
            for existing_norm, existing_canonical in name_groups.items():
                if quick_match(normalized, existing_norm):
                    canonical_name = existing_canonical
                    break

        # If no match found, this is a new group
        if canonical_name is None:
            canonical_name = item_name
            name_groups[normalized] = canonical_name

        # Track this name under its canonical form
        if canonical_name not in best_items:
            best_items[canonical_name] = (discount_value, line, item_name)
            order.append(canonical_name)
        else:
            # Update if current discount is higher
            if discount_value > best_items[canonical_name][0]:
                best_items[canonical_name] = (discount_value, line, item_name)

    # Build output for kept items - KEEP ORIGINAL FORMAT
    output_lines = [best_items[name][1] for name in order]
    output_text = '\n'.join(output_lines)

    # Subtract only the kept occurrences, not every line with equal text.
    # Identical extra copies are removed items too and must remain restorable.
    kept_remaining = {}
    for line in output_lines:
        kept_remaining[line] = kept_remaining.get(line, 0) + 1
    removed_lines = []
    for item_name, discount, line in all_items:
        if kept_remaining.get(line, 0):
            kept_remaining[line] -= 1
        else:
            removed_lines.append(clean_removed_line(line))

    removed_text = '\n'.join(removed_lines)

    # Calculate statistics
    original_count = len(all_items)
    unique_count = len(best_items)
    duplicates_removed = original_count - unique_count

    # Find duplicate examples
    sample_duplicates = []
    item_dict = {}
    for item_name, discount, line in all_items:
        normalized = normalize_name(item_name)
        # Find which canonical name this belongs to
        canonical_name = None
        for existing_norm, existing_canonical in name_groups.items():
            if normalized == existing_norm or quick_match(normalized, existing_norm):
                canonical_name = existing_canonical
                break

        if canonical_name not in item_dict:
            item_dict[canonical_name] = []
        item_dict[canonical_name].append((discount, line, item_name))

    for canonical_name, entries in item_dict.items():
        if len(entries) > 1:
            kept_discount = best_items[canonical_name][0]
            other_discounts = [d for d, l, n in entries if d != kept_discount]
            # Get all variant names for this group
            variant_names = list(set([n for d, l, n in entries]))
            if len(sample_duplicates) < 15:
                sample_duplicates.append({
                    'name': canonical_name,
                    'variants': variant_names,
                    'kept': kept_discount,
                    'removed': other_discounts
                })

    stats = {
        'original_count': original_count,
        'unique_count': unique_count,
        'duplicates_removed': duplicates_removed,
        'sample_duplicates': sample_duplicates
    }

    return output_text, removed_text, stats


@app.route('/deduplicate-upload', methods=['POST'])
def deduplicate_upload():
    if 'file' not in request.files:
        return jsonify({'error': 'No file uploaded'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400

    if not file.filename.lower().endswith(('.txt', '.text', '.md')):
        return jsonify({'error': 'Please upload a text file (.txt, .text, or .md)'}), 400

    try:
        try:
            text_content = file.read().decode('utf-8')
        except UnicodeDecodeError:
            file.seek(0)
            text_content = file.read().decode('latin-1')

        deduplicated_text, removed_text, stats = deduplicate_items(text_content)

        if not deduplicated_text.strip():
            return jsonify({'error': 'No valid items found in file. Format should be: item_name----- discount%'}), 400

        filename_base = os.path.splitext(secure_filename(file.filename))[0]
        output_filename = f"{filename_base}_deduplicated.txt"
        removed_filename = f"{filename_base}_removed.txt"

        token = _store_result({
            'text': deduplicated_text,
            'filename': output_filename,
            'stats': stats
        })

        removed_token = _store_result({
            'text': removed_text,
            'filename': removed_filename,
            'stats': stats
        })

        return jsonify({
            'success': True,
            'filename': output_filename,
            'download_token': token,
            'removed_filename': removed_filename,
            'removed_token': removed_token,
            'deduplicated_text': deduplicated_text,
            'removed_text': removed_text,
            'stats': stats
        })
    except Exception as e:
        import traceback
        error_details = traceback.format_exc()
        return jsonify({
            'error': f'Error processing file: {str(e)}',
            'details': error_details
        }), 500

# ============ MAKE HTML FILE FUNCTIONALITY ============

def parse_text_content(text_content):
    """Parse text content (data.txt format) and return list of (item_name, discount_or_bonus).

    Accepts both legacy lines ('Name----- 7%') and extended lines
    ('code|Name----- 7%|tp|bonus|tax'). Only the name/value pair is returned —
    callers that need the extended fields should use parse_text_content_extended().
    """
    items = []
    for line in text_content.split('\n'):
        line = line.strip()
        if not line:
            continue
        if '→' in line:
            line = line.split('→', 1)[1]
        # If the line is in extended format, strip to just the name----- value part.
        if '|' in line:
            parts_pipe = line.split('|')
            if len(parts_pipe) >= 2 and '-----' in parts_pipe[0]:
                # "name----- value | tp | bonus | tax" — keep only name-value part
                line = parts_pipe[0]
            elif len(parts_pipe) >= 2 and '-----' in parts_pipe[1]:
                # legacy: "code | name----- value | ..."
                line = parts_pipe[1]
        if '-----' in line:
            parts = line.split('-----')
            item_name = parts[0].strip()
            value = parts[1].strip() if len(parts) > 1 else ''
            value = value.strip()
            # Strip trailing separators (',' / ';') that the writer added.
            while value and value[-1] in ',;':
                value = value[:-1].rstrip()
            items.append((item_name, value))
    return items

def parse_text_content_extended(text_content):
    """Parse text content and return a list of dicts with all fields.

    Each dict has: name, value, tp, bonus, tax.
    Format: 'Name----- Disc%|tp|bonus|tax'
    Legacy lines (without '|') still parse: tp/bonus default empty, tax='0.00'.
    """
    items = []
    for line in text_content.split('\n'):
        line = line.strip()
        if not line:
            continue
        if '→' in line:
            line = line.split('→', 1)[1]

        tp, bonus, tax = "", "", "0.00"

        if '|' in line:
            parts_pipe = line.split('|')
            # Layout: name----- disc% | tp | bonus | tax
            name_value_part = parts_pipe[0]
            if len(parts_pipe) > 1:
                tp = parts_pipe[1].strip()
            if len(parts_pipe) > 2:
                bonus = parts_pipe[2].strip()
            if len(parts_pipe) > 3 and parts_pipe[3].strip():
                tax = parts_pipe[3].strip()
            line_for_namevalue = name_value_part
        else:
            line_for_namevalue = line

        if '-----' not in line_for_namevalue:
            continue

        name_part, _, value_part = line_for_namevalue.partition('-----')
        name = name_part.strip()
        value = value_part.strip()

        items.append({
            'name': name,
            'value': value,
            'tp': tp,
            'bonus': bonus,
            'tax': tax,
        })
    return items

def _rate_sort_key(value, name=""):
    """Net rates first, then numeric discount rates from low to high."""
    raw = str(value or "").strip()
    number = re.search(r'-?\d+(?:\.\d+)?', raw)
    amount = float(number.group()) if number else float('inf')
    is_net = bool(re.search(r'\bnet\b', raw, re.IGNORECASE))
    return (0 if is_net else (1 if number else 2), amount, str(name or "").upper())


def generate_html_from_template(data_items, template_path, list_no="000001", list_date=None, title="S.S.D PHARMA", whatsapp_number="923337068868", preserve_end_marks=False, sort_order="alpha"):
    """Generate HTML file from template and data items"""
    import datetime
    if list_date is None:
        list_date = datetime.datetime.now().strftime("%d/%m/%Y")

    with open(template_path, 'r', encoding='utf-8') as f:
        content = f.read()

    total_count = len(data_items)

    # Replace title everywhere
    content = content.replace('S.S.D PHARMA', title)

    # Replace WhatsApp number everywhere
    content = content.replace('923337068868', whatsapp_number)
    content = content.replace('%2B923337068868', '%2B' + whatsapp_number)

    # 1. Replace "Code" header with "Sr#"
    content = re.sub(
        r'(<td style="text-align: center; border-radius: 16px 0px 0px 0px;">)(Code|Sr#)(</td>)',
        r'\1Sr#\3',
        content
    )

    # 2. Update tbody
    tbody_start = content.find('<tbody id="myTable">')
    tbody_end = content.find('</tbody>')

    if tbody_start == -1 or tbody_end == -1:
        return None, "ERROR: Could not find tbody section in template"

    # Rate mode keeps NET items first, then discount percentages from low to high.
    if sort_order == 'net_then_discount':
        sorted_items = sorted(data_items, key=lambda x: _rate_sort_key(x[1], x[0]))
    else:
        sorted_items = sorted(data_items, key=lambda x: x[0].upper() if x[0] else "")

    items_html = ""
    current_letter = ""
    for i, (item_name, value) in enumerate(sorted_items, 1):
        if sort_order == 'alpha':
            first_letter = item_name[0].upper() if item_name else "?"
            if first_letter != current_letter:
                current_letter = first_letter
                items_html += generate_section_header(current_letter)
        items_html += generate_item_row(i, item_name, value, preserve_end_marks)

    items_html += f'''<tr class="heading2"> <td style=" text-align: CENTER; border-radius: 0px 0px 16px 16px; padding-left: 10px;" colspan="5" >Total Products :
  {total_count}
</td></tr>
'''

    content = content[:tbody_start + len('<tbody id="myTable">')] + items_html + content[tbody_end:]

    # 3. Update list number and date
    content = re.sub(r'<b>List No : </b>\s*\d+', f'<b>List No : </b>\n{list_no}', content)
    content = re.sub(r'<b>List Date </b> :\s*[\d/]+', f'<b>List Date </b> :\n{list_date}', content)

    # Update global list number variable for PDF generator
    content = re.sub(r'var LISTNO_GLOBAL = "[^"]*";', f'var LISTNO_GLOBAL = "{list_no}";', content)

    # Update global WhatsApp number variable
    content = re.sub(r'var WHATSAPP_GLOBAL = "[^"]*";', f'var WHATSAPP_GLOBAL = "{whatsapp_number}";', content)

    # 4. Update hidden inputs for rows count
    content = re.sub(r'id="rows" value="\d+"', f'id="rows" value="{total_count}"', content)

    # 5. Generate new JS content
    js_vars_full = generate_js_vars_full(sorted_items, preserve_end_marks)
    js_vars_simple = generate_js_vars_simple(sorted_items, preserve_end_marks)
    js_if_blocks_printf = generate_js_if_blocks(sorted_items, 'mywindow')
    js_if_blocks_myfun = generate_js_if_blocks(sorted_items, 'myWindow')
    js_if_whatsapp = generate_js_if_blocks_whatsapp(sorted_items)

    # 6. Update Printf function
    content = re.sub(
        r'(function Printf\(\)\{\nvar ITDATE = ")[^"]*(";\nvar LSTNO = ")[^"]*(")',
        r'\g<1>' + list_date + r'\g<2>' + list_no + r'\g<3>',
        content
    )
    content = re.sub(
        r'(function Printf\(\)\{\nvar ITDATE = "[^"]*";\nvar LSTNO = "[^"]*";\nvar custname = document\.getElementById\("cstname"\)\.value;\nvar serial = 0;\n)'
        r'.*?'
        r'(\n\n\n var mywindow = window\.open)',
        r'\1' + js_vars_full + r'\2',
        content,
        flags=re.DOTALL
    )

    content = re.sub(
        r"if\(namevar1==0 \)\{\n\}\nelse \{\n\nvar serial = \(serial\+1\);\n mywindow\.document\.write\('<tr class=\"item\">.*?"
        r"( mywindow\.document\.write\('<tr class=\"heading2\"> <td)",
        js_if_blocks_printf + r'\1',
        content,
        flags=re.DOTALL,
        count=1
    )

    # 7. Update mywht function
    content = re.sub(
        r'(function mywht\(\)\{\nvar ITDATE = ")[^"]*(";\nvar LSTNO = ")[^"]*(")',
        r'\g<1>' + list_date + r'\g<2>' + list_no + r'\g<3>',
        content
    )
    content = re.sub(
        r'(function mywht\(\)\{.*?var serial = 0;\n)'
        r'.*?'
        r'(\nvar url="https://wa\.me)',
        r'\1' + js_vars_simple + '\n' + js_if_whatsapp + r'\2',
        content,
        flags=re.DOTALL
    )

    # 8. Update myfun function
    content = re.sub(
        r'(function myfun\(\)\{\nvar ITDATE = ")[^"]*(";\nvar LSTNO = ")[^"]*(")',
        r'\g<1>' + list_date + r'\g<2>' + list_no + r'\g<3>',
        content
    )
    content = re.sub(
        r'(function myfun\(\)\{\nvar ITDATE = "[^"]*";\nvar LSTNO = "[^"]*";\nvar custname = document\.getElementById\("cstname"\)\.value;\nvar serial = 0;\n)'
        r'.*?'
        r'(\nmyWindow=window\.open)',
        r'\1' + js_vars_full + r'\2',
        content,
        flags=re.DOTALL
    )

    content = re.sub(
        r"if\(namevar1==0 \)\{\n\}\nelse \{\n\nvar serial = \(serial\+1\);\n myWindow\.document\.write\('<tr class=\"item\">.*?"
        r"( myWindow\.document\.write\('<tr class=\"heading2\"> <td)",
        js_if_blocks_myfun + r'\1',
        content,
        flags=re.DOTALL,
        count=1
    )

    # 9. Update createRows function (PDF generation)
    js_vars_createrows = generate_js_vars_createrows(sorted_items, preserve_end_marks)
    js_if_blocks_pdf = generate_js_if_blocks_pdf(sorted_items)

    content = re.sub(
        r'(function createRows\(count\) \{\n  const rows = \[\];\n\n)'
        r'.*?'
        r'(var serial = 0;)',
        r'\1' + js_vars_createrows + r'\2',
        content,
        flags=re.DOTALL
    )

    content = re.sub(
        r"if\(namevar1==0 \)\{\n\}\nelse \{\n\nvar serial = \(serial\+1\);\nrows\.push.*?"
        r"(\nvar totitem=)",
        js_if_blocks_pdf + r'\1',
        content,
        flags=re.DOTALL,
        count=1
    )

    # 10. Update simpleOrder function item count
    content = re.sub(r'for \(let i = 1; i <= \d+; i\+\+\)', f'for (let i = 1; i <= {total_count}; i++)', content)

    return content, None

@app.route('/generate-html', methods=['POST'])
def generate_html():
    try:
        return _generate_html_inner()
    except Exception as exc:
        import traceback
        return jsonify({'error': f'Server error: {type(exc).__name__}: {exc}',
                        'detail': traceback.format_exc()}), 500

# ---- Optional company-logo upload for the generated New-format .htm ----
# Accepted image types & conservative size cap. SVG and anything else are
# rejected. The validated bytes are base64-embedded into the generated HTML so
# the file stays fully self-contained (no /tmp, no DB, no external URL).
LOGO_ALLOWED_EXT = {'png', 'jpg', 'jpeg', 'webp'}
LOGO_MIME_BY_EXT = {'png': 'image/png', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'webp': 'image/webp'}
LOGO_ALLOWED_MIME = set(LOGO_MIME_BY_EXT.values())
LOGO_MAX_BYTES = 1024 * 1024  # ~1 MB

def _trim_logo_margins(data, mime):
    """Conservatively strip blank outer margins from an uploaded logo.

    Trims ONLY contiguous border strips that are fully/near-transparent
    (alpha <= 16) for PNG/WebP, or near-white (> 244 in every channel) for
    opaque JPEGs. Interior artwork is never cropped, the crop is aborted if it
    would remove more than 50% of a dimension, and the original bytes are
    returned unchanged on any error (e.g. Pillow unavailable) so uploads never
    break. Returns cropped bytes, or None to keep the original.
    """
    try:
        from PIL import Image
    except Exception:
        return None
    import io as _io
    try:
        im = Image.open(_io.BytesIO(data))
        im.load()
        rgba = im.convert('RGBA')
        w, h = rgba.size
        px = rgba.load()

        def near_blank(x, y):
            r, g, b, a = px[x, y]
            if a <= 16:
                return True
            if a < 255:
                return False
            return r > 244 and g > 244 and b > 244

        col_blank = [all(near_blank(x, y) for y in range(h)) for x in range(w)]
        row_blank = [all(near_blank(x, y) for x in range(w)) for y in range(h)]

        left = 0
        while left < w and col_blank[left]:
            left += 1
        right = w - 1
        while right >= left and col_blank[right]:
            right -= 1
        top = 0
        while top < h and row_blank[top]:
            top += 1
        bottom = h - 1
        while bottom >= top and row_blank[bottom]:
            bottom -= 1

        nw = right - left + 1
        nh = bottom - top + 1
        if nw <= 0 or nh <= 0:
            return None  # whole image blank — keep original
        # Conservative guards: only whole-strip blank margins are removed (never
        # artwork), so crop freely — but keep >=10% of each dimension and only
        # act when the trim is meaningful.
        if (w - nw) < 4 and (h - nh) < 4:
            return None
        if nw < w * 0.10 or nh < h * 0.10:
            return None
        if (w * h - nw * nh) / (w * h) < 0.03:
            return None

        cropped = rgba.crop((left, top, right + 1, bottom + 1))
        out = _io.BytesIO()
        if mime == 'image/png':
            cropped.save(out, format='PNG', optimize=True)
        elif mime == 'image/webp':
            cropped.save(out, format='WEBP', quality=92, method=4)
        else:
            cropped.convert('RGB').save(out, format='JPEG', quality=92, optimize=True)
        return out.getvalue()
    except Exception:
        return None

def _build_logo_data_url(file_obj):
    """Validate an uploaded logo file and return a base64 data URL (or None).

    Accepted: PNG / JPEG / WebP. SVG (and anything else) is rejected. Returns
    (data_url_or_None, error_message_or_None). When no file is supplied both
    are None.
    """
    import base64
    if file_obj is None or not getattr(file_obj, 'filename', ''):
        return None, None
    name = (file_obj.filename or '').lower()
    ext = name.rsplit('.', 1)[-1] if '.' in name else ''
    if ext not in LOGO_ALLOWED_EXT or file_obj.content_type not in LOGO_ALLOWED_MIME:
        return None, 'Logo must be a PNG, JPG/JPEG or WebP image (SVG is not allowed).'
    stream = file_obj.stream
    stream.seek(0, os.SEEK_END)
    size = stream.tell()
    stream.seek(0)
    if size == 0:
        return None, 'Logo image is empty.'
    if size > LOGO_MAX_BYTES:
        return None, 'Logo image is too large. Maximum size is 1 MB.'
    data = stream.read()
    mime = LOGO_MIME_BY_EXT[ext]
    # Conservatively strip blank outer margins so the logo renders larger
    # (Pillow optional — falls back to the original bytes if unavailable).
    trimmed = _trim_logo_margins(data, mime)
    if trimmed is not None:
        data = trimmed
    b64 = base64.b64encode(data).decode('ascii')
    return f'data:{mime};base64,{b64}', None

def _generate_html_inner():
    if 'file' not in request.files:
        return jsonify({'error': 'No file uploaded'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400

    if not file.filename.lower().endswith(('.txt', '.md', '.text')):
        return jsonify({'error': 'Please upload a text file (.txt)'}), 400

    # Sanitise inputs that get embedded into generated HTML/JS
    list_no = re.sub(r'[^A-Za-z0-9\-_]', '', request.form.get('list_no', '000001'))[:20] or '000001'
    list_date = request.form.get('list_date', None)
    title = re.sub(r'[<>"\'&]', '', request.form.get('title', '')).strip()[:80]
    whatsapp_number = request.form.get('whatsapp_number', '923337068868')
    message = re.sub(r'<[^>]*>', '', request.form.get('message', ''))[:500]
    list_type = request.form.get('list_type', 'M')
    if list_type not in ('M', 'C'):
        list_type = 'M'
    output_format = request.form.get('output_format', 'old').lower()
    if output_format not in ('old', 'new', 'fresh', 'both'):
        output_format = 'old'
    fresh_theme = request.form.get('fresh_theme', '').strip().lower()
    allowed_fresh_themes = {
        'sapphire', 'emerald', 'amethyst', 'rose', 'sandstone', 'lagoon',
        'cherry blossom', 'sunset', 'citrine', 'pistachio', 'indigo', 'ruby', 'graphite', 'grey', 'black'
    }
    if fresh_theme not in allowed_fresh_themes:
        fresh_theme = ''
    sort_order = request.form.get('sort_order', 'alpha')
    if sort_order not in ('alpha', 'net_then_discount'):
        sort_order = 'alpha'
    whatsapp_number = ''.join(filter(str.isdigit, whatsapp_number))

    # Get preserve_end_marks option
    preserve_end_marks = request.form.get('preserve_end_marks', '0') == '1'

    # Optional company logo — validated server-side and kept for this
    # generation only (NOT stored/persisted). Embedded as a base64 data URL so
    # the generated HTML remains self-contained and shareable offline.
    logo_data_url = None
    logo_file = request.files.get('logo')
    if logo_file and logo_file.filename:
        logo_data_url, logo_err = _build_logo_data_url(logo_file)
        if logo_err:
            return jsonify({'error': logo_err}), 400

    try:
        text_content = file.read().decode('utf-8')
    except UnicodeDecodeError:
        file.seek(0)
        text_content = file.read().decode('latin-1')

    # Parse text content (legacy tuples, used by the old generator)
    data_items = parse_text_content(text_content)

    if not data_items:
        return jsonify({'error': 'No valid items found in the file. Format should be: item_name----- discount%'}), 400

    base_dir = os.path.dirname(__file__)
    template_path_old = os.path.join(base_dir, 'list_to_htm', 'list.HTM')
    template_path_new = os.path.join(base_dir, 'list_to_htm', 'list_new.HTM')

    # Use first word of title (uppercase) as filename prefix: "SSD MEDICOS" → "SSD"
    title_prefix = re.sub(r'[^a-zA-Z0-9]', '', title.split()[0]).upper() if title.strip() else 'OFFER_LIST'

    response_payload = {
        'success': True,
        'count': len(data_items),
        'output_format': output_format,
    }

    # ---- OLD format ----
    if output_format in ('old', 'both'):
        if not os.path.exists(template_path_old):
            return jsonify({'error': 'Old-format template file not found'}), 500
        html_old, err_old = generate_html_from_template(
            data_items, template_path_old, list_no, list_date, title, whatsapp_number, preserve_end_marks, sort_order
        )
        if err_old:
            return jsonify({'error': err_old}), 500
        old_filename = f"{title_prefix}_{list_type}{list_no}.htm"
        old_token = _store_result({
            'content': html_old, 'filename': old_filename, 'count': len(data_items),
        })
        response_payload['old_filename'] = old_filename
        response_payload['old_token'] = old_token
        response_payload['old_file'] = _browser_result_payload(html_old)

    # ---- NEW format ----
    if output_format in ('new', 'fresh', 'both'):
        result_kind = 'fresh' if output_format == 'fresh' else 'new'
        if not os.path.exists(template_path_new):
            return jsonify({'error': 'New-format template file not found'}), 500
        items_extended = parse_text_content_extended(text_content)
        if not items_extended:
            return jsonify({'error': 'No valid items for new format'}), 400
        has_pipe_data = '|' in text_content
        if has_pipe_data and not any((it.get('tp') or '').strip() for it in items_extended):
            return jsonify({
                'error': 'New format needs T.P values. Re-export your TXT in '
                         '"Extended TXT" mode from the home page (or include code|name|tp|bonus|tax).'
            }), 400
        html_new, err_new = generate_html_new_format(
            template_path_new, items_extended, list_no, list_date, title, whatsapp_number, message,
            logo_data_url=logo_data_url or '', sort_order=sort_order,
            fresh_format=output_format == 'fresh',
            pdf_url=PDF_PUBLIC_ORIGIN + '/order/pdf' if output_format == 'fresh' else '',
            default_theme=fresh_theme if output_format == 'fresh' else ''
        )
        if err_new:
            return jsonify({'error': err_new}), 500
        new_filename = f"{title_prefix}_{list_type}{list_no}_{result_kind}.htm"
        new_token = _store_result({
            'content': html_new, 'filename': new_filename, 'count': len(items_extended),
        })
        response_payload[f'{result_kind}_filename'] = new_filename
        response_payload[f'{result_kind}_token'] = new_token
        response_payload[f'{result_kind}_file'] = _browser_result_payload(html_new)

    response_payload['filename'] = (
        response_payload.get('old_filename') or response_payload.get('new_filename')
        or response_payload.get('fresh_filename')
    )
    response_payload['message'] = f'Generated {output_format} format with {len(data_items)} items'
    return jsonify(response_payload)

def _browser_result_payload(html):
    """Return the generated bytes with the generation response.

    Vercel instances do not share process memory, so a later token download can
    hit another instance. Compress large HTML before including it in the same
    response; the client keeps it in memory for save, preview and sharing.
    """
    import base64 as _base64
    import gzip as _gzip
    data = html.encode('utf-8')
    if len(data) <= 512 * 1024:
        return {'encoding': 'utf8', 'data': html}
    return {'encoding': 'gzip-base64', 'data': _base64.b64encode(_gzip.compress(data, compresslevel=6)).decode('ascii')}


def _send_html_payload():
    data = _get_result(request.args.get('token', ''))
    if not data:
        return "No file to download or token expired", 404
    buffer = io.BytesIO()
    buffer.write(data['content'].encode('utf-8'))
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name=data['filename'], mimetype='text/html')

@app.route('/download-html')
def download_html():
    return _send_html_payload()

@app.route('/download-html-new')
def download_html_new():
    return _send_html_payload()

@app.route('/preview-html')
def preview_html():
    data = _get_result(request.args.get('token', ''))
    if not data:
        return "No HTML generated yet or token expired.", 404
    return data['content']

@app.route('/preview-html-new')
def preview_html_new():
    data = _get_result(request.args.get('token', ''))
    if not data:
        return "No new-format HTML generated yet or token expired.", 404
    return data['content']

# ============ SEARCH MEDICINES FUNCTIONALITY ============

@app.route('/search')
def search_page():
    return render_template('search.html')


@app.route('/diff')
def diff_page():
    return render_template('diff.html')

import atexit
import shutil
import tempfile
import gzip as gzip_module
import time

SESSION_TTL = 4 * 3600  # 4 hours in seconds

# Global instance to store uploaded files: {session_id: {'files': [...], 'expires_at': timestamp}}
uploaded_files_storage = {}

def purge_expired_sessions():
    """Remove sessions that have passed their 5-minute TTL."""
    now = time.time()
    expired = [sid for sid, data in uploaded_files_storage.items() if data['expires_at'] < now]
    for sid in expired:
        del uploaded_files_storage[sid]

def cleanup_uploads():
    """Clean up uploaded files when the application stops"""
    upload_dir = os.path.join(tempfile.gettempdir(), 'medicine_uploads')
    if os.path.exists(upload_dir):
        # Clean all files in the uploads directory
        for filename in os.listdir(upload_dir):
            file_path = os.path.join(upload_dir, filename)
            try:
                if os.path.isfile(file_path) or os.path.islink(file_path):
                    os.unlink(file_path)
                elif os.path.isdir(file_path):
                    shutil.rmtree(file_path)
            except Exception as e:
                print(f'Failed to delete {file_path}. Reason: {e}')

# Register cleanup function to run on exit
atexit.register(cleanup_uploads)

def _session_dir(session_id):
    """Return the on-disk folder for a session."""
    base = os.path.join(tempfile.gettempdir(), 'medicine_uploads')
    # Sanitise session_id so it is safe as a directory name
    safe_sid = re.sub(r'[^A-Za-z0-9_\-]', '', session_id)[:64]
    return os.path.join(base, safe_sid)

def _reconstruct_session(session_id):
    """Re-populate uploaded_files_storage from disk if folder exists and is fresh."""
    folder = _session_dir(session_id)
    if not os.path.isdir(folder):
        return False
    # Use folder mtime as a proxy for last-upload time
    age = time.time() - os.path.getmtime(folder)
    if age > SESSION_TTL:
        shutil.rmtree(folder, ignore_errors=True)
        return False
    files = [os.path.join(folder, f) for f in os.listdir(folder)
             if os.path.isfile(os.path.join(folder, f))]
    if not files:
        return False
    uploaded_files_storage[session_id] = {
        'files': files,
        'expires_at': time.time() + (SESSION_TTL - age)
    }
    return True

@app.route('/upload-lists', methods=['POST'])
def upload_lists():
    if 'files' not in request.files:
        return jsonify({'error': 'No files uploaded'}), 400

    files = request.files.getlist('files')

    # session_id: reuse existing or create new
    client_sid = request.form.get('session_id', '').strip()
    purge_expired_sessions()
    if client_sid and (client_sid in uploaded_files_storage or _reconstruct_session(client_sid)):
        session_id = client_sid
    else:
        session_id = secrets.token_urlsafe(32)
        uploaded_files_storage[session_id] = {'files': [], 'expires_at': 0}

    folder = _session_dir(session_id)
    os.makedirs(folder, exist_ok=True)

    file_paths = []
    for file in files:
        if file.filename == '':
            continue
        if not file.filename.lower().endswith(('.htm', '.html', '.txt', '.text', '.pdf')):
            continue
        filename = secure_filename(file.filename) or 'upload'
        filepath = os.path.join(folder, filename)
        file_data = decompress_if_needed(file.read())
        with open(filepath, 'wb') as f:
            f.write(file_data)
        file_paths.append(filepath)

    # Touch folder mtime so age tracking stays current
    os.utime(folder, None)

    uploaded_files_storage[session_id]['files'] = [
        os.path.join(folder, f) for f in os.listdir(folder)
        if os.path.isfile(os.path.join(folder, f))
    ]
    uploaded_files_storage[session_id]['expires_at'] = time.time() + SESSION_TTL

    total_files_for_session = len(uploaded_files_storage[session_id]['files'])
    return jsonify({
        'success': True,
        'message': f'Uploaded {len(file_paths)} files, total files in session: {total_files_for_session}',
        'session_id': session_id,
        'expires_in': SESSION_TTL
    })

# ---------------------------------------------------------------------------
# Web Share Target (Stage 2) — Android share sheet -> installed PWA
#
# Architecture: the incoming file NEVER touches Vercel /tmp or any server-side
# session. The validated bytes are base64-embedded into the chooser page HTML
# returned by this SAME request (Chrome renders the POST response directly),
# and the chooser JS commits them to browser IndexedDB. From that point the
# file lives entirely on the device — no later request depends on server state.
# ---------------------------------------------------------------------------
import base64 as _base64

SHARE_WORKER_VERSION = 'v11'
SHARED_ALLOWED_EXTENSIONS = ('.pdf', '.txt', '.html', '.htm')

# Per-type destination compatibility (mirrors each page's file input accept=)
SHARED_FILE_TYPE_LABELS = {
    '.pdf': 'PDF',
    '.txt': 'TXT',
    '.html': 'HTML',
    '.htm': 'HTML',
}

def _share_error_page(message, hint=None, diagnostics=None, recovery=None):
    """Render a friendly in-app error page for failed share-target requests."""
    return render_template('shared_error.html', message=message, hint=hint,
                           diagnostics=diagnostics, recovery=recovery), 400


def _shared_file_extension(filename, data):
    """Recover types when a sharing app replaces the original filename."""
    lower_name = filename.lower()
    for ext in SHARED_ALLOWED_EXTENSIONS:
        if lower_name.endswith(ext):
            return ext
    head = data[:4096].lstrip(b'\xef\xbb\xbf \t\r\n').lower()
    if head.startswith(b'%pdf-'):
        return '.pdf'
    if head.startswith((b'<!doctype html', b'<html')) or b'<html' in head[:1024]:
        return '.htm'
    try:
        sample = data[:4096].decode('utf-8-sig')
        if sample and not any(ord(char) < 32 and char not in '\t\r\n' for char in sample):
            return '.txt'
    except UnicodeDecodeError:
        pass
    return None


@app.route('/share-target', methods=['POST'])
@app.route('/share-target-v11', methods=['POST'])
def share_target():
    """Receive a document shared from Android (WhatsApp etc.) via Web Share Target.

    Validates by extension or a small content sample (sharing apps may rename files), then
    renders the destination-chooser page directly (HTTP 200) with the file
    bytes safely embedded for same-request transfer into IndexedDB.
    """
    import time as _time
    t0 = _time.perf_counter()
    # Collect candidate files from any form field — Android/Chrome variations
    # in field naming are tolerated, though the manifest contract names
    # 'shared_file'.
    candidates = []
    for field_files in request.files.listvalues():
        candidates.extend(field_files)
    _tlog('route entered, files available', t0)

    if not candidates:
        # Text/URL-only share (no document) or invalid multipart
        # Show only structural metadata; never echo shared text, filenames,
        # document contents, or request headers on the public error page.
        def safe_header(name, allowed=None, default='unknown', limit=120):
            value = (request.headers.get(name) or '').strip()[:limit]
            if not value:
                return default
            if allowed is not None and value not in allowed:
                return default
            return value

        request_type = (request.mimetype or 'missing').lower()
        receiver_version = safe_header(
            'X-Medlist-Share-Worker', allowed=('v7', 'v8', 'v9'),
            default='direct (v11)')
        request_id = safe_header('X-Medlist-Share-Request-Id')
        client = safe_header('X-Medlist-Share-Client')
        incoming_type = safe_header('X-Medlist-Share-Incoming-Type')
        incoming_length = safe_header('X-Medlist-Share-Incoming-Length')
        incoming_files = safe_header('X-Medlist-Share-Incoming-Files')
        incoming_fields = safe_header('X-Medlist-Share-Incoming-Fields')
        outgoing_files = safe_header('X-Medlist-Share-Outgoing-Files')
        outgoing_fields = safe_header('X-Medlist-Share-Outgoing-Fields')
        parse_state = safe_header(
            'X-Medlist-Share-Parse-State', allowed=('parsed', 'failed'),
            default='not reported')
        failure_stage = safe_header(
            'X-Medlist-Share-Failure-Stage',
            allowed=('none', 'source-share-sheet', 'service-worker-parse',
                     'service-worker-forward', 'server-multipart'),
            default='direct-to-server')
        payload_state = safe_header(
            'X-Medlist-Share-Payload',
            allowed=('file', 'text-only', 'metadata-only', 'empty'),
            default='not reported')
        has_title = bool(request.form.get('title'))
        has_text = bool(request.form.get('text'))
        has_url = bool(request.form.get('url'))
        if payload_state == 'not reported':
            if has_text:
                payload_state = 'text-only'
            elif has_title or len(request.form) > 0:
                payload_state = 'metadata-only'
            else:
                payload_state = 'empty'

        if payload_state == 'text-only':
            message = 'Share text was received, but no document was attached.'
        elif payload_state == 'metadata-only' or has_title:
            message = 'Share metadata was received, but no document was attached.'
        else:
            message = 'No document was received.'

        if receiver_version == 'direct (v11)':
            likely_cause = 'Chrome sent the original Android share request directly to Flask through the v11 MIME-only share target, but it contained no file field. The service worker did not inspect or rebuild this request.'
        elif incoming_files == '0':
            likely_cause = 'Android sent no file to the PWA. The loss happened before MediList Pro could forward the request.'
        elif incoming_files not in ('unknown', '0') and len(request.files) == 0:
            likely_cause = 'The PWA saw a file, but Flask received no file field. The loss happened while forwarding or parsing the multipart body.'
        else:
            likely_cause = 'No file field reached Flask. Compare the incoming and outgoing counts below to locate the failing stage.'

        diagnostics = [
            ('Code', 'SHARE-NO-FILE'),
            ('Request ID', request_id),
            ('Failure stage', failure_stage),
            ('Likely cause', likely_cause),
            ('Share path', 'Chrome → Flask (service worker bypassed)' if receiver_version == 'direct (v11)' else 'Chrome → service worker → Flask'),
            ('PWA receiver', receiver_version),
            ('Client', client),
            ('Incoming content type', incoming_type),
            ('Incoming body size', incoming_length),
            ('FormData parse', parse_state),
            ('Incoming files', incoming_files),
            ('Incoming fields', incoming_fields),
            ('Outgoing files', outgoing_files),
            ('Outgoing fields', outgoing_fields),
            ('Payload state', payload_state),
            ('Server request type', request_type if request_type in (
                'multipart/form-data', 'application/x-www-form-urlencoded',
                'text/plain', 'application/json') else 'other / missing'),
            ('Server body', 'present' if (request.content_length or 0) > 0 else 'empty / unknown'),
            ('Server file fields', str(len(request.files))),
            ('Server text fields', str(len(request.form))),
            ('Title field', 'present' if has_title else 'absent'),
            ('Text field', 'present' if has_text else 'absent'),
            ('URL field', 'present' if has_url else 'absent'),
        ]
        return _share_error_page(
            message,
            'This report shows whether Chrome delivered the original Android share directly to Flask. No file contents or filenames are exposed.',
            diagnostics=diagnostics,
            recovery={'receiver_version': SHARE_WORKER_VERSION})

    # Read candidates once; Android sometimes replaces the original name with
    # an extensionless DOC-* name while preserving the file bytes.
    chosen = None
    file_data = None
    ext = None
    rejected = []
    for file in candidates:
        if not file:
            continue
        try:
            candidate_data = decompress_if_needed(file.read())
        except Exception:
            rejected.append(file.filename or 'unnamed file')
            continue
        candidate_ext = _shared_file_extension(file.filename or '', candidate_data)
        if candidate_data and candidate_ext:
            chosen = file
            file_data = candidate_data
            ext = candidate_ext
            break
        rejected.append(file.filename or 'unnamed file')

    if chosen is None:
        return _share_error_page(
            'Unsupported file type.',
            'Only PDF, TXT and HTML/HTM files are supported. '
            'Received: ' + ', '.join(secure_filename(f) for f in rejected[:5]))

    filename = secure_filename(chosen.filename or '') or 'shared_file'
    if not filename.lower().endswith(SHARED_ALLOWED_EXTENSIONS):
        filename += ext
    _tlog('validation complete', t0)
    _tlog('file.read() complete', t0)

    if not file_data:
        return _share_error_page(
            'The shared file is empty.',
            'The document contains no data. Check the file in WhatsApp and try again.')

    b64 = _base64.b64encode(file_data).decode('ascii')
    _tlog('base64 encoding complete', t0)

    # Payload consumed by the chooser page's JavaScript. Serialized with
    # Jinja's |tojson which escapes <, >, & — raw bytes never appear as HTML.
    payload = {
        'filename': filename,
        'type': SHARED_FILE_TYPE_LABELS.get(ext, 'File'),
        'ext': ext,
        'size': len(file_data),
        'data_b64': b64,
    }

    _tlog('template render start', t0)
    response = render_template('shared_file.html', shared_payload=payload)
    _tlog('response ready', t0)
    return response


@app.errorhandler(413)
def too_large(error):
    """Friendly page when a shared/uploaded file exceeds MAX_CONTENT_LENGTH."""
    if request.path == '/share-target':
        return _share_error_page(
            'The shared file is too large.',
            'Maximum size is 16MB. Try sharing a smaller document.')
    return jsonify({'error': 'File too large. Maximum size is 16MB.'}), 413


@app.route('/remove-file', methods=['POST'])
def remove_file():
    data = request.get_json()
    session_id = (data.get('session_id') or '').strip()
    filename = (data.get('filename') or '').strip()

    if not session_id or not filename:
        return jsonify({'error': 'session_id and filename required'}), 400

    session_data = uploaded_files_storage.get(session_id)
    if not session_data:
        _reconstruct_session(session_id)
        session_data = uploaded_files_storage.get(session_id)
    if not session_data:
        return jsonify({'error': 'Session not found'}), 404

    files = session_data['files']
    match = next((p for p in files if os.path.basename(p) == filename), None)
    if not match:
        return jsonify({'error': 'File not found in session'}), 404

    files.remove(match)
    try:
        os.unlink(match)
    except OSError:
        pass

    return jsonify({'success': True, 'remaining': len(files)})

@app.route('/search-medicines', methods=['POST'])
def search_medicines():
    data = request.get_json()
    search_terms = data.get('search_terms', [])
    session_id = (data.get('session_id') or '').strip()

    if not search_terms:
        return jsonify({'error': 'No search terms provided'}), 400

    if not session_id:
        return jsonify({'error': 'session_id is required'}), 400

    # Get file paths for this session, checking expiry
    # Try to reconstruct from disk if server was restarted
    session_data = uploaded_files_storage.get(session_id)
    if not session_data:
        if not _reconstruct_session(session_id):
            return jsonify({'error': 'Session expired or no files uploaded. Please upload your files again.', 'expired': True}), 400
        session_data = uploaded_files_storage[session_id]
    if time.time() > session_data['expires_at']:
        del uploaded_files_storage[session_id]
        shutil.rmtree(_session_dir(session_id), ignore_errors=True)
        return jsonify({'error': 'Session expired. Please upload your files again.', 'expired': True}), 400
    file_paths = session_data['files']
    if not file_paths:
        return jsonify({'error': 'No files uploaded for this session'}), 400

    # Check if MedicineSearcher is available (imported lazily)
    searcher_cls = _get_searcher()
    if searcher_cls is None:
        return jsonify({'error': 'Search functionality not available, unable to import required modules'}), 500

    # Perform the search
    searcher = searcher_cls()
    results = searcher.search_medicines(file_paths, search_terms)

    return jsonify({
        'success': True,
        'results': results,
        'total_files': len(file_paths),
        'total_matches': sum(len(result['matches']) for result in results)
    })

if __name__ == '__main__':
    # host='0.0.0.0' allows access from other devices on same network
    app.run(debug=True, host='0.0.0.0', port=5001)
