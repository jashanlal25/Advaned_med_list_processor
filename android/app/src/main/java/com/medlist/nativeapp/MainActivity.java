package com.medlist.nativeapp;

import android.annotation.SuppressLint;
import android.app.*;
import android.content.*;
import android.database.Cursor;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.OpenableColumns;
import android.webkit.*;
import android.view.*;
import android.widget.*;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;
import androidx.core.content.FileProvider;
import java.io.*;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.*;
import org.json.*;

public final class MainActivity extends Activity {
    private static final int PICK_FILE = 10, SAVE_FILE = 11;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private WebView web;
    private TextView status;
    private LinearLayout toolbar;
    private Button retry;
    private ValueCallback<Uri[]> fileCallback;
    private File pendingShare, pendingDownload;
    private String pendingName;
    private boolean busy;

    @SuppressLint("SetJavaScriptEnabled")
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.rgb(18, 34, 56));
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            view.setPadding(insets.getSystemWindowInsetLeft(), insets.getSystemWindowInsetTop(),
                insets.getSystemWindowInsetRight(), insets.getSystemWindowInsetBottom());
            return insets;
        });
        toolbar = new LinearLayout(this);
        toolbar.setGravity(Gravity.CENTER_VERTICAL);
        status = new TextView(this);
        status.setTextColor(Color.WHITE);
        status.setText("Med List Trial");
        status.setPadding(8, 8, 8, 8);
        toolbar.addView(status, new LinearLayout.LayoutParams(0, -2, 1));
        retry = new Button(this);
        retry.setText("Retry");
        retry.setVisibility(View.GONE);
        retry.setOnClickListener(view -> {
            if (pendingShare != null && pendingShare.exists()) openPending();
            else web.reload();
        });
        toolbar.addView(retry);
        toolbar.setVisibility(View.GONE);

        web = new WebView(this);
        web.setBackgroundColor(Color.rgb(18, 34, 56));
        FrameLayout content = new FrameLayout(this);
        content.addView(web, new FrameLayout.LayoutParams(-1, -1));
        int unit = Math.max(1, Math.round(getResources().getDisplayMetrics().density));
        ProgressBar spinner = new ProgressBar(this);
        toolbar.addView(spinner, 0, new LinearLayout.LayoutParams(24 * unit, 24 * unit));
        toolbar.setPadding(12 * unit, 4 * unit, 12 * unit, 4 * unit);
        toolbar.setBackgroundColor(Color.rgb(25, 43, 67));
        status.setTextSize(13);
        status.setMaxLines(2);
        FrameLayout.LayoutParams floating = new FrameLayout.LayoutParams(-2, -2, Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL);
        floating.setMargins(16 * unit, 0, 16 * unit, 16 * unit);
        content.addView(toolbar, floating);
        root.addView(content, new LinearLayout.LayoutParams(-1, 0, 1));
        setContentView(root);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setUserAgentString(settings.getUserAgentString() + " MedListNative/1.5");
        // The existing website gates its persistent file batch on standalone mode.
        // Set this before page scripts run, only on the exact MedList origin.
        if (WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)) {
            WebViewCompat.addDocumentStartJavaScript(web,
                "window.__MEDLIST_NATIVE__=true;Object.defineProperty(navigator,'standalone',{get:()=>true});",
                Collections.singleton(ShareUpload.ORIGIN));
            String genericFetchBridge = "(function(){try{"
                + "if(window.__MEDLIST_GENERIC_FETCH_BRIDGE__)return;window.__MEDLIST_GENERIC_FETCH_BRIDGE__=true;"
                + "var attempts=0;function install(){var bridge=window.MedListNativeFetch;"
                + "if(!bridge||typeof bridge.postMessage!=='function'){if(++attempts<200){setTimeout(install,50);return;}bridge=null;}"
                + "if(window.__MEDLIST_GENERIC_FETCH_INSTALLED__)return;window.__MEDLIST_GENERIC_FETCH_INSTALLED__=true;"
                + "var originalFetch=window.fetch.bind(window),pending=new Map(),seq=0;"
                + "var unavailable=function(){return new Response(JSON.stringify({error:'Android native supplier capture bridge is unavailable. Reopen the Med List Trial app and retry.'}),{status:503,headers:{'Content-Type':'application/json'}});};"
                + "var routeForHost=function(host){return host==='anas-system.com'||host==='anassystem.com'?'ANAS':'GENERIC';};"
                + "var showGenericStatus=function(host,stage,detail,isError){try{var el=document.getElementById('vendorLinkStatus');if(!el)return;el.textContent='Route: '+routeForHost(host)+' — '+stage+' '+host+(detail?' · '+detail:'');el.style.display='block';el.style.color=isError?'#dc3545':'#198754';}catch(e){}};"
                + "var rewriteLegacyGenericStatus=function(){try{var state=window.__MEDLIST_GENERIC_CAPTURE_ACTIVE__;if(!state)return;var el=document.getElementById('vendorLinkStatus');if(!el)return;var t=el.textContent||'';if(/^Downloading and checking the Anas System offer/i.test(t)){showGenericStatus(state.host,'capture started for','waiting for supplier documents and frames',false);return;}var match=t.match(/^Captured\\s+(\\d+)\\s+ANAS\\s+medicine rows/i);if(match)showGenericStatus(state.host,'capture completed for',match[1]+' medicine rows saved to Files ready',false);}catch(e){}};"
                + "var installGenericStatusObserver=function(){try{if(!document.documentElement||!window.MutationObserver||window.__MEDLIST_GENERIC_STATUS_OBSERVER__)return;window.__MEDLIST_GENERIC_STATUS_OBSERVER__=true;new MutationObserver(rewriteLegacyGenericStatus).observe(document.documentElement,{subtree:true,childList:true,characterData:true});rewriteLegacyGenericStatus();}catch(e){}};"
                + "if(document.documentElement)installGenericStatusObserver();else document.addEventListener('DOMContentLoaded',installGenericStatusObserver,{once:true});"
                + "if(bridge)bridge.onmessage=function(event){try{var data=JSON.parse(event.data),p=pending.get(data.id);if(!p)return;if(data.state==='started'){showGenericStatus(p.host,'capture running for','waiting for dynamic content and iframe documents',false);return;}pending.delete(data.id);"
                + "if(data.error){showGenericStatus(p.host,'capture failed for',data.error,true);p.resolve(new Response(JSON.stringify({error:data.error}),{status:400,headers:{'Content-Type':'application/json'}}));return;}"
                + "var count=Number(data.count||0);if(typeof data.html!=='string'||!data.html.length||!Number.isInteger(count)||count<1){var error='Native generic capture returned no medicine rows.';showGenericStatus(p.host,'capture failed for',error,true);p.resolve(new Response(JSON.stringify({error:error}),{status:422,headers:{'Content-Type':'application/json'}}));return;}"
                + "showGenericStatus(p.host,'capture completed for',count+' medicine rows detected',false);var safe=p.host.replace(/[^a-z0-9.-]/g,'_').slice(0,80);"
                + "var route=routeForHost(p.host);var headers={'Content-Type':'text/html','X-MedList-Filename':route+'_SUPPLIER_'+safe+'_'+Date.now()+'.HTM','X-MedList-Row-Count':String(count),'X-MedList-Capture-Route':route,'X-MedList-Capture-Source':'android-native'};"
                + "p.resolve(new Response(data.html,{status:200,headers:headers}));}catch(e){}};"
                + "window.fetch=function(input,init){var raw=typeof input==='string'?input:(input&&input.url)||'';var u;"
                + "try{u=new URL(raw,location.href);}catch(e){return originalFetch(input,init);}"
                + "if(u.origin!==location.origin||!u.pathname.endsWith('/fetch-vendor-link'))return originalFetch(input,init);"
                + "var method=((init&&init.method)||(input&&input.method)||'GET').toUpperCase();if(method!=='POST')return originalFetch(input,init);"
                + "if(!bridge)return Promise.resolve(unavailable());"
                + "var readBody=init&&init.body!==undefined?Promise.resolve(init.body):(input&&typeof input.clone==='function'?input.clone().text():Promise.resolve(''));"
                + "return readBody.then(function(body){var payload;try{payload=JSON.parse(body);}catch(e){return originalFetch(input,init);}"
                + "var target;try{target=new URL(payload.url);}catch(e){return originalFetch(input,init);}"
                + "var h=target.hostname.toLowerCase(),p=target.pathname,q=target.search;"
                + "var legacyTehseen=target.protocol==='https:'&&(h==='tehseentraders.com'||h==='www.tehseentraders.com')&&p==='/offer-upload/index.php'&&!target.username&&!target.password&&(!target.port||target.port==='443');"
                + "if(legacyTehseen){window.__MEDLIST_GENERIC_CAPTURE_ACTIVE__=null;return originalFetch(input,init);}"
                + "var id='legacy-capture-'+Date.now()+'-'+(++seq),host=h;window.__MEDLIST_GENERIC_CAPTURE_ACTIVE__={id:id,host:host};showGenericStatus(host,'capture starting for','preparing Android native capture',false);"
                + "if(!bridge){showGenericStatus(host,'capture failed for','Android native supplier bridge is unavailable',true);return Promise.resolve(unavailable());}"
                + "return new Promise(function(resolve){pending.set(id,{resolve:resolve,url:target.href,host:host});"
                + "try{bridge.postMessage(JSON.stringify({action:'capture',id:id,url:target.href}));}catch(e){pending.delete(id);var error='Could not contact Android supplier capture engine: '+String(e&&e.message||e);showGenericStatus(host,'capture failed for',error,true);resolve(new Response(JSON.stringify({error:error}),{status:503,headers:{'Content-Type':'application/json'}}));}"
                + "setTimeout(function(){var p=pending.get(id);if(p){pending.delete(id);var error='Supplier capture timed out. Please retry.';showGenericStatus(p.host,'capture failed for',error,true);p.resolve(new Response(JSON.stringify({error:error}),{status:408,headers:{'Content-Type':'application/json'}}));}},78000);});"
                + "});};};install();}catch(e){}})();";
            WebViewCompat.addDocumentStartJavaScript(web, genericFetchBridge,
                Collections.singleton(ShareUpload.ORIGIN));
            try (InputStream input = getAssets().open("editor-recovery.js")) {
                ByteArrayOutputStream script = new ByteArrayOutputStream();
                ShareUpload.copyLimited(input, script, 1024 * 1024);
                WebViewCompat.addDocumentStartJavaScript(web, script.toString("UTF-8"),
                    Collections.singleton(ShareUpload.ORIGIN));
            } catch (IOException e) { throw new IllegalStateException("Missing editor recovery", e); }
        } else {
            new AlertDialog.Builder(this).setTitle("Update Android System WebView")
                .setMessage("Update Android System WebView in the Play Store to enable shared-file processing in this app.")
                .setPositiveButton("OK", null).show();
        }
        if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            WebViewCompat.addWebMessageListener(web, "MedListNativeShare",
                Collections.singleton(ShareUpload.ORIGIN), (view, message, origin, mainFrame, reply) -> {
                    if (!mainFrame || !ShareUpload.isTrusted(origin.toString()) ||
                        !ShareUpload.isTrusted(view.getUrl()) || message.getData() == null) return;
                    receiveGeneratedFile(message.getData());
                });
        }
        // Tehseen blocks server-side requests with HTTP 403. Capture the
        // rendered offer in an isolated WebView; never expose a native bridge
        // to the supplier page itself.
        if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            WebViewCompat.addWebMessageListener(web, "MedListNativeTehseen",
                Collections.singleton(ShareUpload.ORIGIN), (view, message, origin, mainFrame, reply) -> {
                    if (!mainFrame || !ShareUpload.isTrusted(origin.toString()) ||
                        !ShareUpload.isTrusted(view.getUrl()) || message.getData() == null) return;
                    captureTehseen(message.getData(), reply);
                });
        }

        // Generic supplier import runs in a disposable WebView. The supplier
        // receives no Android interface; this listener only accepts DOM snapshots.
        if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            WebViewCompat.addWebMessageListener(web, "MedListNativeCapture",
                Collections.singleton(ShareUpload.ORIGIN), (view, message, origin, mainFrame, reply) -> {
                    if (!mainFrame || !ShareUpload.isTrusted(origin.toString()) ||
                        !ShareUpload.isTrusted(view.getUrl()) || message.getData() == null) return;
                    captureGenericSupplier(message.getData(), reply);
                });
        }

        // Compatibility bridge for the currently deployed Med List website.
        // Older website builds POST unknown supplier URLs to /fetch-vendor-link;
        // route those requests into the same native rendered-DOM extractor without
        // requiring a production website deployment or changing its UI.
        if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            WebViewCompat.addWebMessageListener(web, "MedListNativeFetch",
                Collections.singleton(ShareUpload.ORIGIN), (view, message, origin, mainFrame, reply) -> {
                    if (!mainFrame || !ShareUpload.isTrusted(origin.toString()) ||
                        !ShareUpload.isTrusted(view.getUrl()) || message.getData() == null) return;
                    captureGenericSupplier(message.getData(), reply);
                });
        }
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, false);
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                if (ShareUpload.isTrusted(request.getUrl().toString())) return false;
                if (request.isForMainFrame()) openExternal(request.getUrl());
                return true;
            }
            @Override public void onPageStarted(WebView view, String url, android.graphics.Bitmap favicon) {
                if (!busy) { toolbar.setVisibility(View.VISIBLE); status.setText("Opening…"); }
            }
            @Override public void onPageFinished(WebView view, String url) {
                if (!busy && retry.getVisibility() != View.VISIBLE) toolbar.setVisibility(View.GONE);
                if (ShareUpload.isTrusted(url) && !url.contains("/native-share"))
                    getPreferences(MODE_PRIVATE).edit().putString("lastPage", url.split("\\?", 2)[0]).apply();
            }
            @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame() && !busy) showError("Page could not load. Check your connection.");
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if (!ShareUpload.isTrusted(view.getUrl())) return false;
                if (fileCallback != null) fileCallback.onReceiveValue(null);
                fileCallback = callback;
                Intent pick = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                pick.addCategory(Intent.CATEGORY_OPENABLE);
                pick.setType("*/*");
                pick.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, params.getMode() == FileChooserParams.MODE_OPEN_MULTIPLE);
                try { startActivityForResult(pick, PICK_FILE); }
                catch (ActivityNotFoundException e) { fileCallback.onReceiveValue(null); fileCallback = null; }
                return true;
            }
        });
        web.setDownloadListener((url, agent, disposition, mime, size) -> {
            if (busy || pendingDownload != null) { toast("Finish the current transfer first."); return; }
            if (!ShareUpload.isTrusted(web.getUrl())) return;
            String name = ShareUpload.safeName(URLUtil.guessFileName(url, disposition, mime));
            if (url.startsWith("blob:" + ShareUpload.ORIGIN + "/")) downloadBlob(url, name, mime);
            else if (ShareUpload.isTrusted(url)) downloadFile(url, name, mime);
        });
        // Restore the staged output before Android delivers the document-picker result.
        if (state != null) {
            String download = state.getString("pendingDownload");
            if (download != null && download.equals(new File(download).getName())) {
                File staged = new File(getCacheDir(), download);
                if (staged.isFile()) pendingDownload = staged;
            }
        }
        // Restore only the page reference; the bundled script restores the durable draft.
        if (state != null) {
            String page = state.getString("page", getPreferences(MODE_PRIVATE).getString("lastPage", ShareUpload.ORIGIN + "/"));
            web.loadUrl(ShareUpload.isTrusted(page) && !page.contains("/native-share") ? page : ShareUpload.ORIGIN + "/");
            String cached = state.getString("pendingShare");
            if (cached != null) {
                File file = new File(getCacheDir(), cached);
                if (file.exists()) { pendingShare = file; pendingName = state.getString("pendingName", "shared_document");
                    openPending(); }
            }
        } else {
            if (IncomingShare.isShare(getIntent())) handleShare(getIntent());
            else {
                String last = getPreferences(MODE_PRIVATE).getString("lastPage", ShareUpload.ORIGIN + "/");
                web.loadUrl(ShareUpload.isTrusted(last) ? last : ShareUpload.ORIGIN + "/");
            }
        }
        // Cache is private and excluded from backups; expire abandoned transfer files.
        File[] old = getCacheDir().listFiles();
        if (old != null) for (File file : old)
            if (file.getName().startsWith("medlist-") && System.currentTimeMillis() - file.lastModified() > 86400000L) file.delete();
        File shareRoot = new File(getCacheDir(), "shares");
        File[] oldShares = shareRoot.listFiles();
        if (oldShares != null) for (File folder : oldShares)
            if (System.currentTimeMillis() - folder.lastModified() > 86400000L) {
                File[] files = folder.listFiles();
                if (files != null) for (File item : files) item.delete();
                folder.delete();
            }
    }

    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleShare(intent);
    }

    private void handleShare(Intent intent) {
        if (!IncomingShare.isShare(intent)) return;
        if (busy) { toast("A file is already transferring. Share the next file after it finishes."); return; }
        List<Uri> uris;
        try { uris = IncomingShare.files(intent); }
        catch (RuntimeException e) { showError("Android could not read this share. Send it again from Files."); return; }
        if (uris.isEmpty()) { showError("No attachment was supplied to the native app. Share the document itself."); return; }
        if (uris.size() != 1) { showError("Please share one document at a time; no files were uploaded."); return; }
        busy = true;
        retry.setVisibility(View.GONE);
        web.stopLoading();
        toolbar.setVisibility(View.VISIBLE);
        status.setText("Preparing file…");
        Uri uri = uris.get(0);
        worker.execute(() -> {
            File staged = null;
            try {
                String name = "shared_document";
                try (Cursor cursor = getContentResolver().query(uri,
                    new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
                    if (cursor != null && cursor.moveToFirst()) name = cursor.getString(0);
                } catch (RuntimeException ignored) { /* Content can still be readable without metadata. */ }
                staged = File.createTempFile("medlist-share-", ".tmp", getCacheDir());
                try (InputStream input = getContentResolver().openInputStream(uri);
                     OutputStream output = new FileOutputStream(staged)) {
                    if (input == null) throw new IOException("The sending app did not grant access to this file.");
                    if (ShareUpload.copyLimited(input, output, ShareUpload.MAX_FILE_BYTES) == 0)
                        throw new IOException("The shared document is empty.");
                }
                File ready = staged;
                String filename = ShareUpload.safeName(name);
                runOnUiThread(() -> {
                    if (isDestroyed()) { ready.delete(); return; }
                    if (pendingShare != null) pendingShare.delete();
                    pendingShare = ready;
                    pendingName = filename;
                    busy = false;
                    openPending();
                });
            } catch (Exception e) {
                if (staged != null) staged.delete();
                fail(e instanceof SecurityException ? "Android denied access to the attachment. Share it again from Files."
                    : "Could not read attachment: " + safeMessage(e));
            }
        });
    }

    private void openPending() {
        if (busy || pendingShare == null) return;
        busy = true;
        retry.setVisibility(View.GONE);
        toolbar.setVisibility(View.VISIBLE);
        status.setText("Preparing file…");
        File file = pendingShare;
        String name = pendingName;
        worker.execute(() -> {
            try {
                byte[] bytes = LocalShare.readDocument(file);
                ByteArrayOutputStream template = new ByteArrayOutputStream();
                try (InputStream input = getAssets().open("share.html")) {
                    ShareUpload.copyLimited(input, template, 1024 * 1024);
                }
                String html = LocalShare.render(template.toString("UTF-8"), name, bytes);
                runOnUiThread(() -> {
                    if (isDestroyed()) return;
                    busy = false;
                    toolbar.setVisibility(View.GONE);
                    // No network request: all chooser assets and document bytes are local.
                    // HTTPS base keeps the same IndexedDB as the online processing tools.
                    web.loadDataWithBaseURL(ShareUpload.ORIGIN + "/native-share", html,
                        "text/html", "UTF-8", ShareUpload.ORIGIN + "/native-share");
                    // Keep the private copy for retry/recreation; expire it after 24h.
                });
            } catch (Exception e) { fail("Could not prepare file: " + safeMessage(e) + " Tap Retry."); }
        });
    }

    private static String normalizeCaptureHost(String host) {
        String value = host == null ? "" : host.toLowerCase(Locale.ROOT);
        return value.startsWith("www.") ? value.substring(4) : value;
    }

    private static boolean validPublicSupplierUri(java.net.URI uri) {
        if (uri == null || !"https".equalsIgnoreCase(uri.getScheme()) ||
            uri.getRawUserInfo() != null || uri.getRawFragment() != null ||
            (uri.getPort() != -1 && uri.getPort() != 443)) return false;
        String host = uri.getHost();
        if (host == null || host.length() < 4 || !host.contains(".") ||
            host.equalsIgnoreCase("localhost") || host.endsWith(".local") ||
            host.endsWith(".internal") || host.endsWith(".test") ||
            host.matches("(?i)^[0-9.]+$") || host.contains(":")) return false;
        for (String label : host.split("\\.")) {
            if (label.isEmpty() || label.length() > 63 ||
                !label.matches("(?i)[a-z0-9](?:[a-z0-9-]*[a-z0-9])?")) return false;
        }
        return true;
    }

    private static boolean sameSupplierSite(String frameHost, String supplierRoot) {
        String host = normalizeCaptureHost(frameHost);
        String root = normalizeCaptureHost(supplierRoot);
        return !host.isEmpty() && !root.isEmpty() &&
            (host.equals(root) || host.endsWith("." + root));
    }

    private static String safeCaptureUrl(String raw) {
        try {
            java.net.URI uri = new java.net.URI(raw);
            return uri.getScheme() + "://" + uri.getHost() + (uri.getPort() == -1 ? "" : ":" + uri.getPort()) +
                (uri.getRawPath() == null ? "/" : uri.getRawPath());
        } catch (Exception e) { return "(unavailable)"; }
    }

    private static String htmlAttribute(String value) {
        if (value == null) return "";
        return value.replace("&", "&amp;").replace("\"", "&quot;")
            .replace("<", "&lt;").replace(">", "&gt;");
    }

    private void captureGenericSupplier(String rawMessage, androidx.webkit.JavaScriptReplyProxy reply) {
        final String target;
        final String requestId;
        final String supplierRoot;
        try {
            JSONObject request = new JSONObject(rawMessage);
            if (!"capture".equals(request.getString("action")))
                throw new IOException("Unknown capture action.");
            requestId = request.getString("id");
            if (requestId.length() > 96 || !requestId.matches("[A-Za-z0-9_-]{1,96}"))
                throw new IOException("Invalid capture request.");
            target = request.getString("url");
            java.net.URI uri = new java.net.URI(target);
            if (!validPublicSupplierUri(uri))
                throw new IOException("Use a public HTTPS supplier offer link.");
            supplierRoot = normalizeCaptureHost(uri.getHost());
        } catch (Exception e) {
            sendGenericCaptureError(reply, "", e instanceof IOException ? e.getMessage() :
                "Invalid supplier offer link. Use a public HTTPS URL.");
            return;
        }

        final String captureId = requestId;
        runOnUiThread(() -> {
            sendGenericCaptureProgress(reply, captureId, supplierRoot);
            final WebView capture = new WebView(this);
            final Handler handler = new Handler(Looper.getMainLooper());
            final Map<String, JSONObject> documents = new LinkedHashMap<>();
            // Large supplier DOMs are transported as small ordered message chunks.
            final Map<String, JSONObject> pendingDocumentMetadata = new HashMap<>();
            final Map<String, StringBuilder> pendingDocumentHtml = new HashMap<>();
            final Map<String, StringBuilder> pendingDocumentBody = new HashMap<>();
            final Map<String, Integer> pendingHtmlNextChunk = new HashMap<>();
            final Map<String, Integer> pendingBodyNextChunk = new HashMap<>();
            final Set<String> knownFrameHosts = Collections.synchronizedSet(new HashSet<>());
            final LinkedHashSet<String> fallbackFrameUrls = new LinkedHashSet<>();
            final Set<String> visitedFallbackFrameUrls = new HashSet<>();
            final List<String> networkSignals = Collections.synchronizedList(new ArrayList<>());
            final int[] captureMessageCounts = {0, 0, 0}; // all, document, done
            final boolean[] fallbackSnapshotAttempted = {false};
            final String[] lastPageUrl = {target};
            final String[] lastPageTitle = {""};
            final String[] lastReadyState = {""};
            final String[] lastCaptureScriptError = {""};
            final String[] lastRejectReason = {""};
            final String[] lastMessageOrigin = {""};
            final String[] lastDocumentUrl = {""};
            final String[] lastFrameFlag = {""};
            final String[] lastHtmlInfo = {""};
            final boolean[] finished = {false};
            final boolean[] topDone = {false};
            final Runnable[] finish = new Runnable[1];
            final Runnable cleanup = () -> {
                if (finished[0]) return;
                finished[0] = true;
                handler.removeCallbacksAndMessages(null);
                capture.stopLoading();
                ViewGroup parent = (ViewGroup) capture.getParent();
                if (parent != null) parent.removeView(capture);
                capture.destroy();
                pendingDocumentMetadata.clear();
                pendingDocumentHtml.clear();
                pendingDocumentBody.clear();
                pendingHtmlNextChunk.clear();
                pendingBodyNextChunk.clear();
                busy = false;
                toolbar.setVisibility(View.GONE);
            };

            WebSettings settings = capture.getSettings();
            settings.setJavaScriptEnabled(true);
            settings.setDomStorageEnabled(true);
            settings.setLoadsImagesAutomatically(false);
            settings.setBlockNetworkImage(true);
            settings.setAllowFileAccess(false);
            settings.setAllowContentAccess(false);
            settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
            settings.setSupportMultipleWindows(false);
            CookieManager.getInstance().setAcceptCookie(true);
            CookieManager.getInstance().setAcceptThirdPartyCookies(capture, false);

            capture.setAlpha(0.01f);
            capture.setClickable(false);
            capture.setFocusable(false);
            capture.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            ((ViewGroup) getWindow().getDecorView()).addView(capture,
                new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.MATCH_PARENT));

            if (!WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT) ||
                !WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
                sendGenericCaptureError(reply, captureId,
                    "This Android System WebView is too old for supplier capture. Update Android System WebView and retry.");
                cleanup.run();
                return;
            }

            finish[0] = () -> {
                if (finished[0] || !topDone[0]) return;
                String fallbackUrl = null;
                synchronized (fallbackFrameUrls) {
                    for (String candidate : fallbackFrameUrls) {
                        if (visitedFallbackFrameUrls.contains(candidate)) continue;
                        String safeCandidate = safeCaptureUrl(candidate);
                        boolean alreadyCaptured = false;
                        synchronized (documents) {
                            for (JSONObject capturedDoc : documents.values()) {
                                if (safeCandidate.equals(capturedDoc.optString("safeUrl", ""))) {
                                    alreadyCaptured = true;
                                    break;
                                }
                            }
                        }
                        if (alreadyCaptured) {
                            visitedFallbackFrameUrls.add(candidate);
                            continue;
                        }
                        fallbackUrl = candidate;
                        visitedFallbackFrameUrls.add(candidate);
                        break;
                    }
                }
                if (fallbackUrl != null) {
                    topDone[0] = false;
                    status.setText("Opening embedded supplier offer frame…");
                    capture.loadUrl(fallbackUrl);
                    return;
                }
                if (documents.isEmpty()) {
                    String diagnostic = "CAPTURE DIAGNOSTICS"
                        + "\\nurl=" + safeCaptureUrl(lastPageUrl[0])
                        + "\\ntitle=" + lastPageTitle[0]
                        + "\\nreadyState=" + lastReadyState[0]
                        + "\\nwebViewVersion=" + WebViewCompat.getCurrentWebViewPackage(this)
                        + "\\nmessages=" + captureMessageCounts[0]
                        + ", documents=" + captureMessageCounts[1]
                        + ", done=" + captureMessageCounts[2]
                        + "\\nfallbackSnapshotAttempted=" + fallbackSnapshotAttempted[0]
                        + "\\nlastRejectReason=" + lastRejectReason[0]
                        + "\\nlastMessageOrigin=" + lastMessageOrigin[0]
                        + "\\nlastDocumentUrl=" + safeCaptureUrl(lastDocumentUrl[0])
                        + "\\nlastFrameFlag=" + lastFrameFlag[0]
                        + "\\nlastHtmlInfo=" + lastHtmlInfo[0]
                        + "\\nscriptError=" + (lastCaptureScriptError[0].isEmpty() ? "none" : lastCaptureScriptError[0])
                        + "\\nnetworkSignals=" + networkSignals.toString()
                        + "\\niframeFallbackCandidates=" + fallbackFrameUrls.size()
                        + "\\ndocumentsStored=" + documents.size();
                    sendGenericCaptureError(reply, captureId,
                        "No supplier document was captured. Diagnostic details:\\n" + diagnostic);
                    cleanup.run();
                    return;
                }
                try {
                    int totalTables = 0, totalRows = 0, medicineRows = 0, iframeDocuments = 0;
                    int duplicates = 0;
                    long sourceBytes = 0;
                    StringBuilder archive = new StringBuilder();
                    String supplierTitle = "";
                    // The medicine grid can live inside a supplier iframe. Search all
                    // captured documents for the actual shop heading before falling
                    // back to the wrapper page's generic document title.
                    for (JSONObject captured : documents.values()) {
                        String detectedVendor = captured.optString("vendorName", "").trim();
                        if (!detectedVendor.isEmpty()) {
                            supplierTitle = detectedVendor;
                            break;
                        }
                    }
                    // Read Anas business identity from the complete captured HTML,
                    // not only the rendered body. OFFLINE_META and .shopname commonly
                    // live in the document head, which is intentionally omitted from
                    // bodyHtml when building the compact upload archive.
                    if (supplierTitle.isEmpty()) {
                        java.util.regex.Pattern shopTitlePattern = java.util.regex.Pattern.compile(
                            "(?is)\\\\bOFFLINE_META\\\\s*=\\\\s*\\\\{.{0,5000}?\\\\bshopTitle\\\\s*:\\\\s*(['\\\"])(.*?)\\\\1");
                        java.util.regex.Pattern shopHeadingPattern = java.util.regex.Pattern.compile(
                            "(?is)<h1\\\\b[^>]*class\\\\s*=\\\\s*(['\\\"])[^'\\\"]*\\\\bshopname\\\\b[^'\\\"]*\\\\1[^>]*>(.*?)</h1>");
                        for (JSONObject captured : documents.values()) {
                            String fullHtml = captured.optString("html", "");
                            java.util.regex.Matcher metaMatch = shopTitlePattern.matcher(fullHtml);
                            if (metaMatch.find()) {
                                supplierTitle = metaMatch.group(2).replaceAll("<[^>]*>", " ")
                                    .replaceAll("&amp;", "&").replaceAll("&quot;", "\\\\\\"")
                                    .replaceAll("&#39;", "'").replaceAll("&nbsp;", " ")
                                    .replaceAll("\\\\s+", " ").trim();
                            }
                            if (supplierTitle.isEmpty()) {
                                java.util.regex.Matcher headingMatch = shopHeadingPattern.matcher(fullHtml);
                                if (headingMatch.find()) {
                                    supplierTitle = headingMatch.group(2).replaceAll("<[^>]*>", " ")
                                        .replaceAll("&amp;", "&").replaceAll("&nbsp;", " ")
                                        .replaceAll("\\\\s+", " ").trim();
                                }
                            }
                            if (!supplierTitle.isEmpty()) break;
                        }
                    }
                    // If the script-level vendor metadata was not exposed, inspect
                    // every captured frame title. Anas offer grids commonly render in
                    // a child frame while the top-level wrapper title is generic.
                    if (supplierTitle.isEmpty()) {
                        for (JSONObject captured : documents.values()) {
                            String frameTitle = captured.optString("title", "").trim();
                            String normalized = frameTitle.toLowerCase(java.util.Locale.ROOT)
                                .replaceAll("\\s*(?:[-–—|:]\\s*)?(?:daily\\s+)?(?:offer|price|stock)\\s+list\\s*$", "").trim();
                            if (normalized.length() >= 4 && normalized.length() <= 100 &&
                                (normalized.contains("medicos") || normalized.contains("medicose") ||
                                 normalized.contains("medico") || normalized.contains("pharma") ||
                                 normalized.contains("pharmacy") || normalized.contains("impex") ||
                                 normalized.contains("traders") || normalized.contains("medical") ||
                                 normalized.contains("chemist") || normalized.contains("distributor"))) {
                                supplierTitle = normalized;
                                break;
                            }
                        }
                    }
                    if (supplierTitle.isEmpty()) {
                        for (JSONObject captured : documents.values()) {
                            if (captured.optBoolean("mainFrame") && !captured.optString("title", "").isEmpty()) {
                                supplierTitle = captured.optString("title", "");
                                break;
                            }
                        }
                    }
                    if (supplierTitle.isEmpty()) supplierTitle = lastPageTitle[0] == null ? "" : lastPageTitle[0];
                    archive.append("<!doctype html><html><head><meta charset=\"utf-8\">")
                        .append("<meta name=\"medlist-archive-version\" content=\"3\">")
                        .append("<meta name=\"medlist-supplier-title\" content=\"")
                        .append(htmlAttribute(supplierTitle)).append("\">")
                        .append("<title>Med List Supplier Capture</title></head><body>");
                    Set<String> seenHtml = new HashSet<>();
                    for (JSONObject doc : documents.values()) {
                        String bodyHtml = doc.optString("bodyHtml", "");
                        if (bodyHtml.isEmpty()) continue;
                        // bodyHtml already contains the rendered document body. The previous
                        // archive also embedded the complete outerHTML as Base64, duplicating
                        // the same page and adding ~33% Base64 overhead. Keep only the parsed
                        // body needed by the server-side medicine-row extractor.
                        String fingerprint = Integer.toHexString(bodyHtml.hashCode()) + ":" + bodyHtml.length();
                        if (!seenHtml.add(fingerprint)) { duplicates++; continue; }
                        byte[] raw = bodyHtml.getBytes(StandardCharsets.UTF_8);
                        sourceBytes += raw.length;
                        if (sourceBytes > 9L * 1024L * 1024L)
                            throw new IOException("Supplier page archive exceeds the 9 MB source limit.");
                        String sourceUrl = htmlAttribute(doc.optString("safeUrl", ""));
                        String title = htmlAttribute(doc.optString("title", ""));
                        String frameId = htmlAttribute(doc.optString("frameId", ""));
                        archive.append("<article class=\"medlist-document\" data-medlist-source-url=\"")
                            .append(sourceUrl).append("\" data-medlist-title=\"").append(title)
                            .append("\" data-medlist-frame-id=\"").append(frameId)
                            .append("\" data-medlist-main-frame=\"").append(doc.optBoolean("mainFrame") ? "true" : "false")
                            .append("\" data-medlist-supplier=\"").append(htmlAttribute(supplierRoot)).append("\">")
                            .append("<div class=\"medlist-parsed-body\">").append(bodyHtml).append("</div>")
                            .append("</article>");
                        totalTables += doc.optInt("tables", 0);
                        totalRows += doc.optInt("rows", 0);
                        medicineRows += doc.optInt("medicineRows", 0);
                        if (!doc.optBoolean("mainFrame")) iframeDocuments++;
                    }
                    archive.append("</body></html>");
                    if (archive.length() > 22 * 1024 * 1024)
                        throw new IOException("Captured supplier archive exceeds the supported file size.");
                    if (medicineRows < 1) {
                        sendGenericCaptureError(reply, captureId,
                            "Captured " + documents.size() + " page documents and " + totalTables +
                            " tables, but no medicine rows were identified. The supplier may use an unsupported layout.");
                        cleanup.run();
                        return;
                    }
                    JSONObject diagnostics = new JSONObject();
                    diagnostics.put("documents", documents.size() - duplicates);
                    diagnostics.put("iframeDocuments", iframeDocuments);
                    diagnostics.put("iframeSources", knownFrameHosts.size());
                    diagnostics.put("fallbackFramesOpened", visitedFallbackFrameUrls.size());
                    diagnostics.put("tables", totalTables);
                    diagnostics.put("rows", totalRows);
                    diagnostics.put("medicineRows", medicineRows);
                    diagnostics.put("duplicateDocuments", duplicates);
                    diagnostics.put("sourceBytes", sourceBytes);
                    diagnostics.put("networkSignals", new JSONArray(networkSignals));
                    String diagnosticsB64 = android.util.Base64.encodeToString(
                        diagnostics.toString().getBytes(StandardCharsets.UTF_8), android.util.Base64.NO_WRAP);
                    archive.append("<meta name=\"medlist-capture-diagnostics\" content=\"")
                        .append(diagnosticsB64).append("\">");
                    JSONObject response = new JSONObject();
                    response.put("id", captureId);
                    response.put("state", "completed");
                    response.put("route", "GENERIC");
                    response.put("supplierHost", supplierRoot);
                    response.put("count", medicineRows);
                    response.put("html", archive.toString());
                    response.put("diagnostics", diagnostics);
                    reply.postMessage(response.toString());
                    cleanup.run();
                } catch (Exception e) {
                    sendGenericCaptureError(reply, captureId, e instanceof IOException ?
                        e.getMessage() : "Could not assemble the supplier HTML archive.");
                    cleanup.run();
                }
            };

            final Runnable timeout = () -> {
                if (finished[0]) return;
                sendGenericCaptureError(reply, captureId,
                    documents.isEmpty() ? "Supplier page timed out before its documents loaded." :
                    "Supplier page timed out while waiting for dynamic content and iframe documents.");
                cleanup.run();
            };
            handler.postDelayed(timeout, 75000);

            String captureScript = "(function(){try{"
                + "var session=" + JSONObject.quote(captureId) + ";"
                + "var fastAnasCapture=" + (supplierRoot.equals("anas-system.com") || supplierRoot.equals("anassystem.com")) + ";"
                + "var started=Date.now(),lastChange=Date.now(),lastSent='',lastVendorName='',snapshots=0,topDone=false,loadedFrames=new WeakSet();"
                + "var maxDocumentChars=9437184,chunkChars=131072;"
                + "var top=window===window.top,frameId='frame-'+Math.random().toString(36).slice(2)+Date.now().toString(36);"
                + "var scrollDone=!top,scrollSteps=0,scrollStable=0,scrollLastHeight=-1,scrollLastRows=-1,scrollLastAt=0;"
                + "if(location.protocol!=='https:'&&!top)return;"
                + "var driveScroll=function(){if(!top||scrollDone)return;var h=Math.max(document.documentElement?document.documentElement.scrollHeight:0,document.body?document.body.scrollHeight:0),y=window.scrollY||window.pageYOffset||0,rows=document.querySelectorAll('tr').length;"
                + "if(fastAnasCapture&&rows>=20){scrollDone=true;window.scrollTo(0,0);lastChange=Date.now();return;}"
                + "if(Date.now()-started>55000||scrollSteps>=80){scrollDone=true;window.scrollTo(0,0);lastChange=Date.now();return;}"
                + "if(y+window.innerHeight<h-8){window.scrollTo(0,Math.min(h,y+Math.max(320,Math.floor(window.innerHeight*0.8))));scrollSteps++;scrollStable=0;}"
                + "else{window.scrollTo(0,h);if(h===scrollLastHeight&&rows===scrollLastRows)scrollStable++;else scrollStable=0;"
                + "if(scrollStable>=3){scrollDone=true;window.scrollTo(0,0);lastChange=Date.now();}else scrollSteps++;}"
                + "scrollLastHeight=h;scrollLastRows=rows;scrollLastAt=Date.now();};"
                + "var schedule=function(){lastChange=Date.now();};"
                + "document.addEventListener('load',function(e){if(e.target&&(e.target.tagName==='IFRAME'||e.target.tagName==='FRAME'))loadedFrames.add(e.target);schedule();},true);"
                + "var observer=new MutationObserver(schedule);"
                + "if(document.documentElement)observer.observe(document.documentElement,{subtree:true,childList:true,attributes:true,characterData:true});"
                + "var send=function(){try{var root=document.documentElement,body=document.body;if(!root||!body)return;"
                + "var text=(body.innerText||body.textContent||'');if(snapshots>=32)return;"
                + "var findVendorName=function(){var terms=['medicos','medicose','medico','impex','pharma','pharmacy','dealer','medical','chemist','traders','distributor','distributors'];var clean=function(v){return String(v||'').replace(/\\s+/g,' ').trim().replace(/\\s*(?:[-–—|:]\\s*)?(?:daily\\s+)?(?:offer|price|stock)\\s+list\\s*$/i,'').trim();};var good=function(v){var x=clean(v),l=x.toLowerCase();return x.length>=4&&x.length<=100&&!/^(offer|price|stock|medicine|item|customer|list|developed|designed)\\b/i.test(x)&&!/\\b(developed|designed)\\s+by\\b/i.test(x)&&terms.some(function(t){return l.indexOf(t)>=0;})?x:'';};var candidates=[],explicitCandidates=[];var pushExplicit=function(v){v=String(v||'').replace(/\\s+/g,' ').trim();if(v)explicitCandidates.push(v);};try{if(typeof OFFLINE_META!=='undefined'&&OFFLINE_META&&OFFLINE_META.shopTitle)pushExplicit(OFFLINE_META.shopTitle);else if(window.OFFLINE_META&&window.OFFLINE_META.shopTitle)pushExplicit(window.OFFLINE_META.shopTitle);}catch(e){};var shopHeading=document.querySelector('.shopname');if(shopHeading)pushExplicit(shopHeading.innerText||shopHeading.textContent||'');Array.from(document.querySelectorAll('meta')).slice(0,80).forEach(function(e){var key=(e.getAttribute('property')||e.getAttribute('name')||'').toLowerCase(),v=e.getAttribute('content')||'';if(key.indexOf('og:title')>=0||key.indexOf('shop')>=0||key.indexOf('vendor')>=0||key.indexOf('supplier')>=0||key.indexOf('company')>=0)pushExplicit(v);});Array.from(document.querySelectorAll('[data-shop-title],[data-vendor-name],[data-supplier-name],[data-company-name],input[name*=shop i],input[name*=vendor i],input[name*=supplier i],input[name*=company i]')).slice(0,40).forEach(function(e){pushExplicit(e.getAttribute('data-shop-title')||e.getAttribute('data-vendor-name')||e.getAttribute('data-supplier-name')||e.getAttribute('data-company-name')||e.value||e.getAttribute('value')||'');});var readScriptValue=function(source,key){var at=source.toLowerCase().indexOf(key.toLowerCase());if(at<0)return '';var eq=source.indexOf('=',at),colon=source.indexOf(':',at),sep=eq<0?colon:(colon>=0&&colon<eq?colon:eq);if(sep<0||sep-at>120)return '';var q1=source.indexOf(String.fromCharCode(34),sep),q2=source.indexOf(String.fromCharCode(39),sep),q=q1<0?q2:(q2<0?q1:Math.min(q1,q2));if(q<0||q-sep>40)return '';var end=source.indexOf(source.charAt(q),q+1);return end>q?source.slice(q+1,end):'';};Array.from(document.scripts).slice(0,80).forEach(function(s){var src=s.textContent||'';['shopTitle','TITLETOTO','vendorName','supplierName','companyName','businessName','storeName','dealerName'].forEach(function(k){var value=readScriptValue(src,k);if(value)pushExplicit(value);});var offlineAt=src.indexOf('OFFLINE_META');if(offlineAt>=0){var metaText=src.slice(offlineAt,offlineAt+5000),keyAt=metaText.indexOf('shopTitle'),colonAt=keyAt<0?-1:metaText.indexOf(':',keyAt);if(colonAt>=0){var dq=metaText.indexOf(String.fromCharCode(34),colonAt),sq=metaText.indexOf(String.fromCharCode(39),colonAt),q=dq<0?sq:(sq<0?dq:Math.min(dq,sq));if(q>colonAt&&q-colonAt<=40){var end=metaText.indexOf(metaText.charAt(q),q+1);if(end>q)pushExplicit(metaText.slice(q+1,end));}}}});var explicitGood=function(v){var x=clean(v),l=x.toLowerCase();return x.length>=4&&x.length<=100&&/[a-z]{3}/i.test(x)&&! /^(offer|price|stock|medicine|item|customer|list|developed|designed|med list|medicine list processor)\\b/i.test(x)&&!/\\b(developed|designed)\\s+by\\b|\\boffer\\s+list\\b/i.test(x)?x:'';};for(var ei=0;ei<explicitCandidates.length;ei++){var explicit=explicitGood(explicitCandidates[ei]);if(explicit)return explicit;}Array.from(document.querySelectorAll('[class*=vendor],[id*=vendor],[class*=supplier],[id*=supplier],[class*=shop],[id*=shop],h1,h2,h3')).slice(0,100).forEach(function(e){candidates.push(e.innerText||e.textContent||'');});var labels=text.split(/[\\r\\n]+/).slice(0,50);labels.forEach(function(v){var m=v.match(/^\\s*(?:vendor|supplier|company|shop)\\s*:\\s*(.+)$/i);if(m)candidates.unshift(m[1]);});candidates.push(document.title||'');for(var i=0;i<candidates.length;i++){var found=good(candidates[i]);if(found)return found;}return '';};"
                + "var cellValue=function(c){var values=[],base=(c.innerText||c.textContent||'').replace(/\\s+/g,' ').trim();if(base)values.push(base);['data-name','data-value','data-code','data-disc','data-tp','data-bonus','data-tax','value'].forEach(function(k){var v=c.getAttribute(k);if(v&&values.indexOf(v.trim())<0)values.push(v.trim());});Array.from(c.querySelectorAll('input,textarea,select')).forEach(function(el){var v=el.value;if(el.tagName==='SELECT'&&el.selectedIndex>=0){var op=el.options[el.selectedIndex];if(op)v=op.text||op.value;}v=String(v||el.getAttribute('value')||'').replace(/\\s+/g,' ').trim();if(v&&values.indexOf(v)<0)values.push(v);});return values.join(' ');};var compactedMedicineRows=0;var isMedicineRow=function(r){var v=Array.from(r.querySelectorAll('td,th')).map(cellValue);if(v.length<2||!/[A-Za-z]{3}/.test(v.join(' ')))return false;var n=v.findIndex(function(x){return /[A-Za-z]{3}/.test(x)&&!/^\\d+$/.test(x);});return n>=0&&(v.some(function(x){return /%|\\b\\d+\\s*\\+\\s*\\d+\\b|\\b(?:rs|pkr|tp)\\b/i.test(x);})||v.some(function(x,i){return i>n&&/^\\d+(?:[.,]\\d+)?$/.test(x);}));};"
                + "var compactTables=function(d){var out=[];Array.from(d.querySelectorAll('table')).forEach(function(t){var tr=Array.from(t.querySelectorAll('tr')).filter(function(r){return r.closest('table')===t;});var valid=tr.filter(isMedicineRow);if(!valid.length)return;compactedMedicineRows+=valid.length;var keep=tr.filter(function(r){if(isMedicineRow(r))return true;var cells=Array.from(r.children).filter(function(c){return c.tagName==='TD'||c.tagName==='TH';});if(!cells.length)return false;if(cells.some(function(c){return c.tagName==='TH';}))return true;var headers=cells.filter(function(c){return /\\b(code|medicine|product|name|discount|disc|trade|price|qty|quantity|bonus|offer|tax|stock)\\b/i.test(cellValue(c));}).length;return headers>=2;});var escapeHtml=function(v){return String(v||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/\\x22/g,'&quot;');};var quote=String.fromCharCode(34);var compactRow=function(r){var attrs=['class','data-name','data-code','data-disc','data-disc-suffix','data-tp','data-bonus','data-tax'].map(function(k){var v=r.getAttribute(k);return v===null?'':' '+k+'='+quote+escapeHtml(v)+quote;}).join('');var cells=Array.from(r.children).filter(function(c){return c.tagName==='TD'||c.tagName==='TH';}).map(function(c){var tag=c.tagName.toLowerCase(),cls=c.getAttribute('class'),cellAttrs=cls===null?'':' class='+quote+escapeHtml(cls)+quote;return '<'+tag+cellAttrs+'>'+escapeHtml(cellValue(c))+'</'+tag+'>';}).join('');return '<tr'+attrs+'>'+cells+'</tr>';};out.push('<table>'+keep.map(compactRow).join('')+'</table>');});return out.join('');};"
                + "var frames=Array.from(document.querySelectorAll('iframe,frame'));"
                + "var iframeSources=frames.map(function(f){var raw=f.getAttribute('src')||'',resolved='';try{resolved=raw?new URL(raw,location.href).href:'';}catch(e){}"
                + "var srcdoc=f.getAttribute('srcdoc')||'',accessible=false,frameRows=-1;try{if(f.contentDocument){accessible=true;frameRows=f.contentDocument.querySelectorAll('tr').length;}}catch(e){}"
                + "var special=(String(f.id||'').toLowerCase()==='alam-offer-frame'||resolved.toLowerCase().indexOf('qty_frame')>=0);"
                + "var fallback=special&&(!accessible||frameRows<=2);"
                + "return {url:resolved,id:String(f.id||'').slice(0,100),name:String(f.name||'').slice(0,100),sandbox:f.hasAttribute('sandbox'),srcdocLength:srcdoc.length,accessible:accessible,rows:frameRows,fallback:fallback};}).filter(function(x){return x.url||x.srcdocLength>0;}).slice(0,40);"
                + "var tables=Array.from(document.querySelectorAll('table')),rows=Array.from(document.querySelectorAll('tr'));"
                + "var detectedMedicineRows=rows.filter(isMedicineRow).length,bodyHtml=compactTables(document),compactTableCount=(bodyHtml.match(/<table>/g)||[]).length;"
                + "var srcdocTables='';frames.forEach(function(f){var sd=f.getAttribute('srcdoc')||'';if(sd.length>0&&sd.length<=5242880){try{var d=new DOMParser().parseFromString(sd,'text/html');var compact=compactTables(d);if(compact){srcdocTables+=compact;compactTableCount+=(compact.match(/<table>/g)||[]).length;}}catch(e){}}});"
                + "bodyHtml+=srcdocTables;var medicineRows=compactedMedicineRows;var html='<!doctype html><html><head><meta charset=\\\"utf-8\\\"></head><body></body></html>';"
                + "var vendorName=findVendorName();if(!bodyHtml||(bodyHtml===lastSent&&vendorName===lastVendorName))return;"
                + "if(bodyHtml.length>maxDocumentChars){window.SupplierCapture.postMessage(JSON.stringify({kind:'capture-limit',id:session,htmlLength:html.length,bodyHtmlLength:bodyHtml.length,limit:maxDocumentChars}));return;}"
                + "var evidence=compactTableCount>0||/medicine|product|discount|offer|pharma|drug|stock/i.test(text)||medicineRows>0;"
                + "if(!top&&!evidence)return;"
                + "var safeUrl=String(location.href||'');"
                + "var payload={kind:'document-start',id:session,frameId:frameId,url:safeUrl,title:(document.title||'').slice(0,160),vendorName:vendorName,"
                + "readyState:document.readyState,htmlLength:html.length,bodyHtmlLength:bodyHtml.length,tables:compactTableCount,rows:rows.length,"
                + "medicineRows:medicineRows,mainFrame:top,textLength:text.length,frameCount:frames.length,iframeSources:iframeSources};"
                + "window.SupplierCapture.postMessage(JSON.stringify(payload));"
                + "var postChunks=function(field,value){for(var offset=0,index=0;offset<value.length;offset+=chunkChars,index++){window.SupplierCapture.postMessage(JSON.stringify({kind:'document-chunk',id:session,frameId:frameId,field:field,index:index,data:value.slice(offset,offset+chunkChars)}));}};"
                + "postChunks('html',html);postChunks('bodyHtml',bodyHtml);"
                + "window.SupplierCapture.postMessage(JSON.stringify({kind:'document-end',id:session,frameId:frameId}));lastSent=bodyHtml;lastVendorName=vendorName;snapshots++;"
                + "}catch(e){try{window.SupplierCapture.postMessage(JSON.stringify({kind:'script-error',id:session,error:String(e).slice(0,200)}));}catch(x){}}};"
                + "var tick=function(){try{if(document.documentElement&&document.body){"
                + "if(top&&!scrollDone&&Date.now()-scrollLastAt>450)driveScroll();"
                + "if(Date.now()-lastChange>700)send();"
                + "var frames=Array.from(document.querySelectorAll('iframe,frame'));var allFramesLoaded=frames.every(function(f){try{return loadedFrames.has(f)||(f.contentDocument&&f.contentDocument.readyState==='complete');}catch(e){return loadedFrames.has(f);}});"
                + "if(top&&scrollDone&&!topDone&&((allFramesLoaded&&Date.now()-lastChange>1500)||Date.now()-lastChange>5000)){"
                + "send();topDone=true;window.SupplierCapture.postMessage(JSON.stringify({kind:'done',id:session,readyState:document.readyState,frames:frames.length}));}"
                + "}}catch(e){try{window.SupplierCapture.postMessage(JSON.stringify({kind:'script-error',id:session,error:String(e).slice(0,200)}));}catch(x){}}};"
                + "window.addEventListener('load',function(){schedule();if(top){lastChange=0;send();}},{once:true});"
                + "document.addEventListener('DOMContentLoaded',function(){schedule();if(top){lastChange=0;send();}},{once:true});"
                + "window.addEventListener('pageshow',schedule,{once:true});"
                + "window.__medListCaptureForce=function(){try{if(top&&!scrollDone){window.scrollTo(0,Math.max(document.documentElement.scrollHeight,document.body.scrollHeight));scrollLastAt=0;}lastChange=Date.now();send();}catch(e){}};"
                + "window.addEventListener('beforeunload',function(){try{observer.disconnect();}catch(e){}});"
                + "setInterval(tick,500);tick();"
                + "}catch(e){}})();";

            WebViewCompat.addWebMessageListener(capture, "SupplierCapture", Collections.singleton("*"),
                (view, message, origin, mainFrame, frameReply) -> {
                    if (finished[0] || message.getData() == null || message.getData().length() > 512 * 1024) return;
                    try {
                        JSONObject data = new JSONObject(message.getData());
                        if (!captureId.equals(data.optString("id", ""))) return;
                        captureMessageCounts[0]++;
                        String kind = data.optString("kind", "");
                        if ("capture-limit".equals(kind)) {
                            lastRejectReason[0] = "source_document_exceeds_transport_limit";
                            lastHtmlInfo[0] = "htmlLength=" + data.optInt("htmlLength", -1) +
                                ", bodyHtmlLength=" + data.optInt("bodyHtmlLength", -1) +
                                ", limit=" + data.optInt("limit", -1);
                            return;
                        }
                        if ("document-start".equals(kind)) {
                            String frameId = data.optString("frameId", "");
                            int htmlLength = data.optInt("htmlLength", -1);
                            int bodyLength = data.optInt("bodyHtmlLength", -1);
                            if (frameId.isEmpty() || htmlLength < 1 || bodyLength < 0 ||
                                htmlLength > 9 * 1024 * 1024 || bodyLength > 9 * 1024 * 1024) {
                                lastRejectReason[0] = "invalid_or_oversized_document_stream";
                                return;
                            }
                            pendingDocumentMetadata.put(frameId, data);
                            pendingDocumentHtml.put(frameId, new StringBuilder(htmlLength));
                            pendingDocumentBody.put(frameId, new StringBuilder(bodyLength));
                            pendingHtmlNextChunk.put(frameId, 0);
                            pendingBodyNextChunk.put(frameId, 0);
                            return;
                        }
                        if ("document-chunk".equals(kind)) {
                            String frameId = data.optString("frameId", "");
                            String field = data.optString("field", "");
                            String chunk = data.optString("data", "");
                            StringBuilder destination = "html".equals(field) ?
                                pendingDocumentHtml.get(frameId) :
                                ("bodyHtml".equals(field) ? pendingDocumentBody.get(frameId) : null);
                            Map<String, Integer> nextChunks = "html".equals(field) ?
                                pendingHtmlNextChunk : ("bodyHtml".equals(field) ? pendingBodyNextChunk : null);
                            int chunkIndex = data.optInt("index", -1);
                            int expectedChunk = nextChunks == null ? -1 : nextChunks.getOrDefault(frameId, -1);
                            if (destination == null || nextChunks == null || chunk.isEmpty() ||
                                chunk.length() > 131072 || chunkIndex != expectedChunk ||
                                destination.length() + chunk.length() > 9 * 1024 * 1024) {
                                lastRejectReason[0] = "invalid_or_out_of_order_document_chunk";
                                return;
                            }
                            destination.append(chunk);
                            nextChunks.put(frameId, expectedChunk + 1);
                            return;
                        }
                        if ("document-end".equals(kind)) {
                            String frameId = data.optString("frameId", "");
                            JSONObject metadata = pendingDocumentMetadata.remove(frameId);
                            StringBuilder htmlParts = pendingDocumentHtml.remove(frameId);
                            StringBuilder bodyParts = pendingDocumentBody.remove(frameId);
                            if (metadata == null || htmlParts == null || bodyParts == null ||
                                htmlParts.length() != metadata.optInt("htmlLength", -1) ||
                                bodyParts.length() != metadata.optInt("bodyHtmlLength", -1)) {
                                lastRejectReason[0] = "incomplete_document_chunk_stream";
                                pendingDocumentMetadata.remove(frameId);
                                pendingDocumentHtml.remove(frameId);
                                pendingDocumentBody.remove(frameId);
                                pendingHtmlNextChunk.remove(frameId);
                                pendingBodyNextChunk.remove(frameId);
                                return;
                            }
                            pendingHtmlNextChunk.remove(frameId);
                            pendingBodyNextChunk.remove(frameId);
                            metadata.put("kind", "document");
                            metadata.put("html", htmlParts.toString());
                            metadata.put("bodyHtml", bodyParts.toString());
                            data = metadata;
                            kind = "document";
                        }
                        if ("script-error".equals(kind)) {
                            lastCaptureScriptError[0] = data.optString("error", "unknown script error");
                            networkSignals.add("CAPTURE_JS_ERROR:" + lastCaptureScriptError[0]);
                            return;
                        }
                        if ("done".equals(kind)) {
                            captureMessageCounts[2]++;
                            lastReadyState[0] = data.optString("readyState", lastReadyState[0]);
                            if (!mainFrame) return;
                            topDone[0] = true;
                            handler.removeCallbacks(finish[0]);
                            handler.postDelayed(finish[0], 2500);
                            return;
                        }
                        if (!"document".equals(kind)) {
                            networkSignals.add("IGNORED_MESSAGE_KIND:" + kind);
                            return;
                        }
                        captureMessageCounts[1]++;
                        lastPageUrl[0] = data.optString("url", lastPageUrl[0]);
                        lastPageTitle[0] = data.optString("title", lastPageTitle[0]);
                        lastReadyState[0] = data.optString("readyState", lastReadyState[0]);
                        String documentUrl = data.optString("url", "");
                        lastDocumentUrl[0] = documentUrl;
                        lastMessageOrigin[0] = origin.toString();
                        lastFrameFlag[0] = String.valueOf(mainFrame);
                        java.net.URI documentUri = new java.net.URI(documentUrl);
                        // Some Anas share pages render their top document in an opaque
                        // WebView origin (reported by JavaScript as null://null). For the
                        // main frame only, bind that snapshot to WebView's already-approved
                        // current HTTPS URL. Never apply this fallback to child frames.
                        if (!validPublicSupplierUri(documentUri) && mainFrame) {
                            // Prefer WebView's current URL; some WebView versions expose an
                            // opaque URL for Anas share pages. If that is also opaque, use the
                            // original HTTPS target, which was validated before navigation.
                            String nativeMainUrl = view.getUrl();
                            java.net.URI nativeMainUri = null;
                            try { nativeMainUri = new java.net.URI(nativeMainUrl); }
                            catch (Exception ignored) {}
                            if (nativeMainUri == null || !validPublicSupplierUri(nativeMainUri) ||
                                !sameSupplierSite(nativeMainUri.getHost(), supplierRoot)) {
                                nativeMainUrl = target;
                                try { nativeMainUri = new java.net.URI(nativeMainUrl); }
                                catch (Exception ignored) { nativeMainUri = null; }
                            }
                            if (nativeMainUri != null && validPublicSupplierUri(nativeMainUri) &&
                                sameSupplierSite(nativeMainUri.getHost(), supplierRoot)) {
                                documentUrl = nativeMainUrl;
                                documentUri = nativeMainUri;
                                lastDocumentUrl[0] = documentUrl;
                                lastRejectReason[0] = "opaque_main_frame_url_rebound_to_validated_supplier_target";
                            }
                        }
                        if (!validPublicSupplierUri(documentUri)) {
                            lastRejectReason[0] = "invalid_public_document_url";
                            return;
                        }
                        String documentHost = documentUri.getHost().toLowerCase(Locale.ROOT);
                        if (mainFrame) {
                            JSONArray sources = data.optJSONArray("iframeSources");
                            if (sources != null) for (int si = 0; si < sources.length(); si++) {
                                JSONObject source = sources.optJSONObject(si);
                                if (source == null) continue;
                                String frameUrl = source.optString("url", "");
                                try {
                                    java.net.URI frameUri = new java.net.URI(frameUrl);
                                    if (validPublicSupplierUri(frameUri)) {
                                        knownFrameHosts.add(normalizeCaptureHost(frameUri.getHost()));
                                        if (source.optBoolean("fallback")) {
                                            synchronized (fallbackFrameUrls) {
                                                if (fallbackFrameUrls.size() < 8) fallbackFrameUrls.add(frameUri.toString());
                                            }
                                        }
                                    }
                                } catch (Exception ignored) {}
                            }
                        }
                        java.net.URI messageOrigin = new java.net.URI(origin.toString());
                        boolean originMatchesDocument = "https".equalsIgnoreCase(messageOrigin.getScheme()) &&
                            messageOrigin.getHost() != null &&
                            messageOrigin.getHost().equalsIgnoreCase(documentUri.getHost());
                        boolean declaredOpaqueFrame = !mainFrame && "null".equalsIgnoreCase(origin.toString()) &&
                            knownFrameHosts.contains(normalizeCaptureHost(documentHost));
                        // Android WebView may report a null source origin for an otherwise
                        // trusted main-frame message. The isolated capture WebView has already
                        // validated its navigation target; bind main-frame messages to that
                        // approved supplier site instead of rejecting them on sourceOrigin alone.
                        boolean trustedMainFrame = mainFrame && sameSupplierSite(documentHost, supplierRoot);
                        if (!originMatchesDocument && !declaredOpaqueFrame && !trustedMainFrame) {
                            lastRejectReason[0] = "origin_mismatch";
                            return;
                        }
                        int tables = data.optInt("tables", 0);
                        int medicineRows = data.optInt("medicineRows", 0);
                        boolean declaredFrame = knownFrameHosts.contains(normalizeCaptureHost(documentHost));
                        if (!mainFrame && !sameSupplierSite(documentHost, supplierRoot) &&
                            !declaredFrame && (tables < 1 || medicineRows < 1)) {
                            lastRejectReason[0] = "cross_site_frame_without_medicine_table";
                            return;
                        }
                        String frameId = data.optString("frameId", "");
                        String html = data.optString("html", "");
                        String bodyHtml = data.optString("bodyHtml", "");
                        lastHtmlInfo[0] = "frameId=" + frameId + ", htmlLength=" + html.length() +
                            ", bodyHtmlLength=" + bodyHtml.length() + ", tables=" + tables +
                            ", medicineRows=" + medicineRows;
                        if (frameId.isEmpty() || html.isEmpty() || html.length() > 9 * 1024 * 1024 ||
                            bodyHtml.length() > 9 * 1024 * 1024) {
                            lastRejectReason[0] = "empty_or_oversized_html_or_missing_frame_id";
                            return;
                        }
                        JSONObject doc = new JSONObject();
                        doc.put("frameId", frameId);
                        doc.put("safeUrl", safeCaptureUrl(documentUrl));
                        doc.put("title", data.optString("title", ""));
                        doc.put("vendorName", data.optString("vendorName", ""));
                        doc.put("html", html);
                        doc.put("bodyHtml", bodyHtml);
                        doc.put("tables", tables);
                        doc.put("rows", data.optInt("rows", 0));
                        doc.put("medicineRows", medicineRows);
                        doc.put("mainFrame", mainFrame);
                        synchronized (documents) {
                            documents.put(frameId, doc);
                            lastRejectReason[0] = "accepted:" + frameId;
                            int currentBytes = 0;
                            for (JSONObject saved : documents.values())
                                currentBytes += saved.optString("html", "").length();
                            if (currentBytes > 9 * 1024 * 1024) {
                                sendGenericCaptureError(reply, captureId, "Supplier HTML archive exceeds the 9 MB source limit.");
                                cleanup.run();
                                return;
                            }
                        }
                        if (topDone[0]) {
                            handler.removeCallbacks(finish[0]);
                            handler.postDelayed(finish[0], 2500);
                        }
                    } catch (Exception error) {
                        lastRejectReason[0] = "exception:" + error.getClass().getSimpleName() +
                            ":" + String.valueOf(error.getMessage());
                    }
                });

            WebViewCompat.addDocumentStartJavaScript(capture, captureScript, Collections.singleton("*"));
            capture.setWebChromeClient(new WebChromeClient() {
                @Override public boolean onConsoleMessage(ConsoleMessage message) {
                    if (message.messageLevel() == ConsoleMessage.MessageLevel.ERROR &&
                        networkSignals.size() < 30) {
                        synchronized (networkSignals) {
                            if (networkSignals.size() < 30) networkSignals.add("JSERR:" +
                                safeCaptureUrl(message.sourceId()) + ":" + message.lineNumber());
                        }
                    }
                    return true;
                }
            });
            capture.setWebViewClient(new WebViewClient() {
                @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                    if (!request.isForMainFrame()) return false;
                    try {
                        java.net.URI uri = new java.net.URI(request.getUrl().toString());
                        if (validPublicSupplierUri(uri) &&
                            (sameSupplierSite(uri.getHost(), supplierRoot) ||
                             knownFrameHosts.contains(normalizeCaptureHost(uri.getHost())))) return false;
                    } catch (Exception ignored) {}
                    sendGenericCaptureError(reply, captureId,
                        "Supplier page redirected outside its original website. Capture was stopped for safety.");
                    cleanup.run();
                    return true;
                }

                @Override public void onPageStarted(WebView view, String url, android.graphics.Bitmap favicon) {
                    try {
                        java.net.URI uri = new java.net.URI(url);
                        if (!validPublicSupplierUri(uri) ||
                            (!sameSupplierSite(uri.getHost(), supplierRoot) &&
                             !knownFrameHosts.contains(normalizeCaptureHost(uri.getHost())))) {
                            sendGenericCaptureError(reply, captureId,
                                "Supplier page redirected outside its original website. Capture was stopped for safety.");
                            cleanup.run();
                        }
                    } catch (Exception e) {
                        sendGenericCaptureError(reply, captureId, "Supplier page URL is invalid.");
                        cleanup.run();
                    }
                }

                @Override public void onPageFinished(WebView view, String url) {
                    // Fallback: if document-start messaging did not deliver the main document,
                    // snapshot it directly from the finished WebView instead of failing empty.
                    try {
                        java.net.URI finishedUri = new java.net.URI(url);
                        if (validPublicSupplierUri(finishedUri) &&
                            sameSupplierSite(finishedUri.getHost(), supplierRoot)) {
                            boolean hasMainDocument = false;
                            synchronized (documents) {
                                for (JSONObject saved : documents.values()) {
                                    if (saved.optBoolean("mainFrame")) { hasMainDocument = true; break; }
                                }
                            }
                            if (!hasMainDocument) {
                                fallbackSnapshotAttempted[0] = true;
                                lastPageUrl[0] = url;
                                lastPageTitle[0] = view.getTitle() == null ? "" : view.getTitle();
                                // Reuse the same chunked sender as document-start capture.
                                // A single evaluateJavascript message can exceed Android's bridge limit.
                                view.evaluateJavascript(
                                    "try{if(window.__medListCaptureForce)window.__medListCaptureForce();}catch(e){}", null);
                            }
                        }
                    } catch (Exception ignored) {}
                    // DOM readiness is controlled by the injected stability monitor,
                    // not by onPageFinished alone. This only handles slow script startup.
                    // not by onPageFinished alone. This only handles slow script startup.
                    handler.postDelayed(() -> {
                        if (!finished[0] && !topDone[0])
                            view.evaluateJavascript("try{window.__medListCaptureForce&&window.__medListCaptureForce()}catch(e){}", null);
                    }, 12000);
                }

                @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                    if (request.isForMainFrame() && !finished[0]) {
                        sendGenericCaptureError(reply, captureId,
                            "Supplier page could not load. Check that the HTTPS offer link is still available.");
                        cleanup.run();
                    }
                }

                @Override public void onReceivedHttpError(WebView view, WebResourceRequest request,
                                                           WebResourceResponse response) {
                    if (response.getStatusCode() >= 400 && networkSignals.size() < 30) {
                        synchronized (networkSignals) {
                            if (networkSignals.size() < 30)
                                networkSignals.add("HTTP:" + safeCaptureUrl(request.getUrl().toString()) +
                                    ":" + response.getStatusCode());
                        }
                    }
                }
            });
            busy = true;
            toolbar.setVisibility(View.VISIBLE);
            status.setText("GENERIC route: Loading supplier documents and waiting for dynamic content…");
            capture.loadUrl(target);
            // Do not leave the import UI busy forever if the supplier page never
            // reaches document-ready. A loading page must not be reported as captured.
            handler.postDelayed(() -> {
                if (finished[0] || topDone[0]) return;
                lastRejectReason[0] = "supplier_document_ready_timeout";
                String detail = "Supplier page did not reach readyState=complete within 75 seconds."
                    + " Last readyState=" + lastReadyState[0]
                    + ", messages=" + captureMessageCounts[0]
                    + ", documents=" + captureMessageCounts[1]
                    + ", networkSignals=" + networkSignals.toString();
                sendGenericCaptureError(reply, captureId,
                    "Supplier page did not finish loading. Please retry the link; the page was not treated as a successful capture. " + detail);
                cleanup.run();
            }, 75000);
        });
    }

    private static boolean isTrustedTehseenPage(String value) {
        try {
            java.net.URI uri = new java.net.URI(value);
            String host = uri.getHost() == null ? "" : uri.getHost().toLowerCase(Locale.ROOT);
            return "https".equalsIgnoreCase(uri.getScheme()) &&
                ("tehseentraders.com".equals(host) || "www.tehseentraders.com".equals(host)) &&
                "/offer-upload/index.php".equals(uri.getPath()) &&
                uri.getRawUserInfo() == null && (uri.getPort() == -1 || uri.getPort() == 443);
        } catch (Exception e) { return false; }
    }

    private static String safeTehseenResourceLabel(String raw) {
        try {
            java.net.URI uri = new java.net.URI(raw);
            String host = uri.getHost() == null ? "" : uri.getHost().toLowerCase(Locale.ROOT);
            String path = uri.getPath() == null ? "/" : uri.getPath();
            String[] parts = path.split("/", -1);
            for (int i = 0; i < parts.length; i++) {
                if (parts[i].length() > 24 || parts[i].matches("(?i)[0-9a-f]{24,}"))
                    parts[i] = "[redacted]";
            }
            return (uri.getScheme() == null ? "" : uri.getScheme() + "://") + host + String.join("/", parts);
        } catch (Exception e) { return "(unavailable)"; }
    }

    private static void addTehseenSignal(List<String> signals, String kind, String rawUrl, String detail) {
        String entry = kind + ":" + safeTehseenResourceLabel(rawUrl);
        if (detail != null && !detail.isEmpty()) entry += ":" + detail;
        synchronized (signals) {
            if (signals.size() < 30) signals.add(entry);
        }
    }

    private void captureTehseen(String rawMessage, androidx.webkit.JavaScriptReplyProxy reply) {
        final String target;
        String requestId = "";
        try {
            JSONObject request = new JSONObject(rawMessage);
            if (!"capture".equals(request.getString("action"))) throw new IOException("Unknown Tehseen action.");
            requestId = request.getString("id");
            target = request.getString("url");
            java.net.URI uri = new java.net.URI(target);
            String host = uri.getHost() == null ? "" : uri.getHost().toLowerCase(Locale.ROOT);
            String query = uri.getRawQuery();
            if (!"https".equalsIgnoreCase(uri.getScheme()) ||
                !("tehseentraders.com".equals(host) || "www.tehseentraders.com".equals(host)) ||
                !"/offer-upload/index.php".equals(uri.getPath()) ||
                uri.getRawUserInfo() != null || uri.getRawFragment() != null ||
                (uri.getPort() != -1 && uri.getPort() != 443) ||
                query == null || !query.matches("open=u-[A-Za-z0-9_-]{8,200}"))
                throw new IOException("Use the secure Tehseen offer-upload link.");
        } catch (Exception e) {
            sendTehseenError(reply, requestId, "Invalid Tehseen offer link.");
            return;
        }

        final String captureId = requestId;
        runOnUiThread(() -> {
            final WebView capture = new WebView(this);
            WebSettings settings = capture.getSettings();
            settings.setJavaScriptEnabled(true);
            settings.setDomStorageEnabled(true);
            settings.setLoadsImagesAutomatically(false);
            settings.setBlockNetworkImage(true);
            settings.setAllowFileAccess(false);
            settings.setAllowContentAccess(false);
            settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
            CookieManager.getInstance().setAcceptCookie(true);
            CookieManager.getInstance().setAcceptThirdPartyCookies(capture, false);
            final Handler handler = new Handler(Looper.getMainLooper());
            final int[] attempts = {0};
            final boolean[] finished = {false};
            // Keep a short, query-free trace of resources requested by the offer
            // page. This distinguishes an empty shell from failed scripts/API calls.
            final List<String> networkSignals = Collections.synchronizedList(new ArrayList<>());
            final Runnable cleanup = () -> {
                if (!finished[0]) {
                    finished[0] = true;
                    handler.removeCallbacksAndMessages(null);
                    capture.stopLoading();
                    ViewGroup parent = (ViewGroup) capture.getParent();
                    if (parent != null) parent.removeView(capture);
                    capture.destroy();
                }
            };
            // Keep the capture WebView at the device's real viewport size.
            // A 1x1 WebView can trigger responsive CSS that hides/reflows the
            // Tehseen offer table, so DOM polling never sees any medicine rows.
            capture.setAlpha(0.01f);
            capture.setClickable(false);
            capture.setFocusable(false);
            capture.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            ((ViewGroup) getWindow().getDecorView()).addView(capture,
                new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
            handler.postDelayed(() -> {
                if (!finished[0]) {
                    sendTehseenError(reply, captureId, "Tehseen took too long to load. Please retry.");
                    cleanup.run();
                }
            }, 60000);

            final Runnable[] poll = new Runnable[1];
            poll[0] = () -> {
                if (finished[0]) return;
                if (++attempts[0] > 60) {
                    String diagnosticScript = "(function(){try{"
                        + "var safe=function(raw){try{var u=new URL(raw,location.href);var p=u.pathname.split('/').map(function(s){return s.length>24?'[redacted]':s;}).join('/');return u.origin+p;}catch(e){return '(unavailable)';}};"
                        + "var frame=document.querySelector('iframe');var d=document;var frameError='';"
                        + "if(frame){try{if(frame.contentDocument){d=frame.contentDocument;}else{frameError='contentDocument unavailable';}}catch(e){frameError=String(e&&e.message||e);}}"
                        + "var rows=Array.from(d.querySelectorAll('tr.item'));"
                        + "var allRows=Array.from(d.querySelectorAll('tr'));"
                        + "var bodies=Array.from(d.querySelectorAll('tbody')).map(function(x){return {id:x.id||'',className:String(x.className||''),rows:x.querySelectorAll('tr').length};}).slice(0,12);"
                        + "var rowClasses=Array.from(new Set(allRows.map(function(x){return String(x.className||'').trim();}).filter(Boolean))).slice(0,20);"
                        + "var scripts=Array.from(d.scripts).map(function(x){return x.src?safe(x.src):'inline';}).slice(0,20);"
                        + "var frames=Array.from(d.querySelectorAll('iframe,frame')).map(function(x){return safe(x.src||x.getAttribute('src')||'');}).slice(0,20);"
                        + "var resources=performance.getEntriesByType('resource').slice(-30).map(function(x){return {url:safe(x.name),type:x.initiatorType||''};});"
                        + "return JSON.stringify({stage:'dom-row-detection',readyState:d.readyState,title:(d.title||'').slice(0,160),"
                        + "page:safe(d.location.href),bodyLength:(d.body&&d.body.innerText||'').length,"
                        + "itemRows:rows.length,allRows:allRows.length,tbody:bodies,rowClasses:rowClasses,"
                        + "tableIds:Array.from(d.querySelectorAll('table')).map(function(x){return x.id||'(no id)';}).slice(0,12),"
                        + "scriptSrcs:scripts,frames:frames,frameCount:window.frames.length,frameError:frameError,resources:resources});"
                        + "}catch(e){return JSON.stringify({stage:'dom-diagnostic',error:String(e&&e.message||e)});}})()";
                    capture.evaluateJavascript(diagnosticScript, diagnosticResult -> {
                        String details = "stage=dom-row-detection; attempts=" + attempts[0];
                        try {
                            Object decoded = new org.json.JSONTokener(diagnosticResult).nextValue();
                            JSONObject data = decoded instanceof String ? new JSONObject((String) decoded) : (JSONObject) decoded;
                            details += "; readyState=" + data.optString("readyState", "unknown")
                                + "; page=" + data.optString("page", "unknown")
                                + "; title=" + data.optString("title", "unknown")
                                + "; bodyTextLength=" + data.optInt("bodyLength", -1)
                                + "; tr.item=" + data.optInt("itemRows", -1)
                                + "; allTr=" + data.optInt("allRows", -1)
                                + "; tbody=" + data.optJSONArray("tbody")
                                + "; tableIds=" + data.optJSONArray("tableIds")
                                + "; rowClasses=" + data.optJSONArray("rowClasses")
                                + "; scriptSrcs=" + data.optJSONArray("scriptSrcs")
                                + "; frames=" + data.optJSONArray("frames")
                                + "; frameCount=" + data.optInt("frameCount", -1)
                                + "; frameError=" + data.optString("frameError", "")
                                + "; resources=" + data.optJSONArray("resources")
                                + "; androidNetwork=" + new JSONArray(networkSignals).toString();
                        } catch (Exception e) {
                            details += "; diagnosticParseError=" + e.getClass().getSimpleName();
                        }
                        sendTehseenError(reply, captureId,
                            "Tehseen page loaded, but Med List could not identify its medicine rows. " + details);
                        cleanup.run();
                    });
                    return;
                }
                // Match the server parser's actual contract: a medicine row is
                // tr.item with at least four cells and a non-empty name in td[1].
                // Four cells are valid because the parser supports basic offers
                // without TP/Tax columns as well as extended rows.
                String script = "(function(){try{var frame=document.querySelector('iframe');var d=document;if(frame&&frame.contentDocument)d=frame.contentDocument;"
                    + "var rows=Array.from(d.querySelectorAll('tr.item')).filter(function(r){var c=r.querySelectorAll('td');return c.length>=4&&(c[1].textContent||'').trim();});"
                    + "if(!rows.length)return JSON.stringify({count:0});"
                    + "var tables=Array.from(new Set(rows.map(function(r){return r.closest('table');}).filter(Boolean)));"
                    + "if(!tables.length)return JSON.stringify({count:0});"
                    + "var html='<!doctype html><html><head><meta charset=\\\"utf-8\\\"></head><body>'+tables.map(function(t){return t.outerHTML;}).join('')+'</body></html>';"
                    + "return JSON.stringify({count:rows.length,html:html});"
                    + "}catch(e){return JSON.stringify({error:true});}})()";
                capture.evaluateJavascript(script, result -> {
                    if (finished[0]) return;
                    try {
                        Object decoded = new org.json.JSONTokener(result).nextValue();
                        JSONObject data = decoded instanceof String ? new JSONObject((String) decoded) : (JSONObject) decoded;
                        int count = data.optInt("count", 0);
                        String html = data.optString("html", "");
                        if (count > 0 && !html.isEmpty()) {
                            if (html.length() > 12 * 1024 * 1024) {
                                sendTehseenError(reply, captureId, "The Tehseen offer is too large to import.");
                                cleanup.run();
                                return;
                            }
                            JSONObject response = new JSONObject();
                            response.put("id", captureId);
                            response.put("count", count);
                            response.put("html", html);
                            reply.postMessage(response.toString());
                            cleanup.run();
                        } else if (data.optBoolean("error")) {
                            sendTehseenError(reply, captureId, "Could not read the Tehseen offer table.");
                            cleanup.run();
                        } else {
                            handler.postDelayed(poll[0], 750);
                        }
                    } catch (Exception e) {
                        handler.postDelayed(poll[0], 750);
                    }
                });
            };

            // The supplier wraps its offer document in a sandboxed iframe. Its
            // contentDocument is intentionally opaque to the outer page, so capture
            // the frame from inside that frame at document start instead.
            if (WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT) &&
                WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
                WebViewCompat.addWebMessageListener(capture, "TehseenFrameCapture",
                    Collections.singleton("*"), (view, message, origin, mainFrame, frameReply) -> {
                        if (mainFrame || finished[0] || message.getData() == null) return;
                        try {
                            JSONObject data = new JSONObject(message.getData());
                            java.net.URI frameUri = new java.net.URI(data.optString("url", ""));
                            String host = frameUri.getHost() == null ? "" : frameUri.getHost().toLowerCase(Locale.ROOT);
                            if (!"https".equalsIgnoreCase(frameUri.getScheme()) ||
                                !("tehseentraders.com".equals(host) || "www.tehseentraders.com".equals(host)) ||
                                !"/offer-upload/index.php".equals(frameUri.getPath())) return;
                            int count = data.optInt("count", 0);
                            String html = data.optString("html", "");
                            if (count <= 0 || html.isEmpty() || html.length() > 12 * 1024 * 1024) return;
                            handler.post(() -> {
                                if (finished[0]) return;
                                try {
                                    JSONObject response = new JSONObject();
                                    response.put("id", captureId);
                                    response.put("count", count);
                                    response.put("html", html);
                                    reply.postMessage(response.toString());
                                } catch (JSONException ignored) {}
                                cleanup.run();
                            });
                        } catch (Exception ignored) { /* Ignore malformed/untrusted frame messages. */ }
                    });
                String frameScript = "(function(){try{"
                    + "if(window===window.top||location.protocol!=='https:'||"
                    + "location.hostname!=='tehseentraders.com'&&location.hostname!=='www.tehseentraders.com'||"
                    + "location.pathname!=='/offer-upload/index.php')return;"
                    + "var sent=false,timer=null,loaded=document.readyState==='complete';"
                    + "var send=function(){if(sent||!loaded)return;var rows=Array.from(document.querySelectorAll('tr.item')).filter(function(r){var c=r.querySelectorAll('td');return c.length>=4&&(c[1].textContent||'').trim();});"
                    + "if(!rows.length)return;var tables=Array.from(new Set(rows.map(function(r){return r.closest('table');}).filter(Boolean)));if(!tables.length)return;"
                    + "var html='<!doctype html><html><head><meta charset=\\\"utf-8\\\"></head><body>'+tables.map(function(t){return t.outerHTML;}).join('')+'</body></html>';"
                    + "sent=true;window['TehseenFrameCapture'].postMessage(JSON.stringify({url:location.href,count:rows.length,html:html}));};"
                    + "var schedule=function(){if(sent)return;if(timer)clearTimeout(timer);timer=setTimeout(send,2500);};"
                    + "window.addEventListener('load',function(){loaded=true;schedule();},{once:true});"
                    + "new MutationObserver(schedule).observe(document,{childList:true,subtree:true,characterData:true});"
                    + "if(loaded)schedule();"
                    + "}catch(e){}})();";
                WebViewCompat.addDocumentStartJavaScript(capture, frameScript, Collections.singleton("*"));
            }
            capture.setWebChromeClient(new WebChromeClient() {
                @Override public boolean onConsoleMessage(ConsoleMessage message) {
                    if (message.messageLevel() == ConsoleMessage.MessageLevel.ERROR)
                        addTehseenSignal(networkSignals, "JSERR", message.sourceId(),
                            String.valueOf(message.lineNumber()));
                    return true;
                }
            });
            capture.setWebViewClient(new WebViewClient() {
                @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                    if (!request.isForMainFrame())
                        addTehseenSignal(networkSignals, "REQ", request.getUrl().toString(), request.getMethod());
                    return super.shouldInterceptRequest(view, request);
                }
                @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                    if (!request.isForMainFrame()) return false;
                    if (isTrustedTehseenPage(request.getUrl().toString())) return false;
                    sendTehseenError(reply, captureId, "Tehseen redirected to an unsupported website.");
                    cleanup.run();
                    return true;
                }
                @Override public void onPageStarted(WebView view, String url, android.graphics.Bitmap favicon) {
                    if (!isTrustedTehseenPage(url)) {
                        sendTehseenError(reply, captureId, "Tehseen redirected to an unsupported website.");
                        cleanup.run();
                    }
                }
                @Override public void onPageFinished(WebView view, String url) {
                    if (!finished[0]) handler.postDelayed(poll[0], 900);
                }
                @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                    if (!request.isForMainFrame())
                        addTehseenSignal(networkSignals, "ERR", request.getUrl().toString(),
                            String.valueOf(error.getErrorCode()));
                    if (request.isForMainFrame() && !finished[0]) {
                        sendTehseenError(reply, captureId, "Tehseen page could not load on this device.");
                        cleanup.run();
                    }
                }
                @Override public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse response) {
                    if (!request.isForMainFrame() && response.getStatusCode() >= 400)
                        addTehseenSignal(networkSignals, "HTTP", request.getUrl().toString(),
                            String.valueOf(response.getStatusCode()));
                    if (request.isForMainFrame() && !finished[0] && response.getStatusCode() >= 400) {
                        sendTehseenError(reply, captureId, "Tehseen did not allow this offer link to open (HTTP " + response.getStatusCode() + ").");
                        cleanup.run();
                    }
                }
            });
            capture.loadUrl(target);
        });
    }

    private void sendGenericCaptureProgress(androidx.webkit.JavaScriptReplyProxy reply, String id, String host) {
        try {
            JSONObject response = new JSONObject();
            response.put("id", id);
            response.put("state", "started");
            response.put("route", "GENERIC");
            response.put("supplierHost", host);
            reply.postMessage(response.toString());
        } catch (JSONException ignored) {}
    }

    private void sendGenericCaptureError(androidx.webkit.JavaScriptReplyProxy reply, String id, String message) {
        try {
            JSONObject response = new JSONObject();
            response.put("id", id);
            response.put("state", "failed");
            response.put("route", "GENERIC");
            response.put("error", message);
            reply.postMessage(response.toString());
        } catch (JSONException ignored) {}
    }

    private void sendTehseenError(androidx.webkit.JavaScriptReplyProxy reply, String id, String message) {
        try {
            JSONObject response = new JSONObject();
            response.put("id", id); response.put("error", message);
            reply.postMessage(response.toString());
        } catch (JSONException ignored) {}
    }

    private void receiveGeneratedFile(String data) {
        if (busy || pendingDownload != null) { toast("Finish the current transfer first."); return; }
        if (data.length() > 22 * 1024 * 1024) { toast("Generated file is too large to share."); return; }
        busy = true;
        toolbar.setVisibility(View.VISIBLE);
        status.setText("Preparing HTML…");
        worker.execute(() -> {
            try {
                JSONObject request = new JSONObject(data);
                String action = request.getString("action");
                if (!"share".equals(action) && !"save".equals(action)) throw new IOException("Unknown action");
                String filename = ShareUpload.safeName(request.getString("filename"));
                if (!filename.toLowerCase(Locale.ROOT).endsWith(".htm") &&
                    !filename.toLowerCase(Locale.ROOT).endsWith(".html")) throw new IOException("Only HTML files can be shared.");
                byte[] bytes = android.util.Base64.decode(request.getString("data_b64"), android.util.Base64.DEFAULT);
                if (bytes.length == 0 || bytes.length > ShareUpload.MAX_FILE_BYTES)
                    throw new IOException("Generated HTML exceeds the file size limit.");
                if ("save".equals(action)) {
                    File staged = File.createTempFile("medlist-download-", ".htm", getCacheDir());
                    try (OutputStream out = new FileOutputStream(staged)) { out.write(bytes); }
                    runOnUiThread(() -> offerSave(staged, filename, "text/html"));
                } else {
                    File folder = new File(getCacheDir(), "shares/" + UUID.randomUUID());
                    if (!folder.mkdirs()) throw new IOException("Could not prepare the shared file.");
                    File output = new File(folder, filename);
                    try (OutputStream out = new FileOutputStream(output)) { out.write(bytes); }
                    runOnUiThread(() -> {
                        if (isDestroyed()) return;
                        busy = false;
                        toolbar.setVisibility(View.GONE);
                        Uri uri = FileProvider.getUriForFile(this, getPackageName() + ".files", output);
                        Intent send = new Intent(Intent.ACTION_SEND);
                        send.setType("text/html");
                        send.putExtra(Intent.EXTRA_STREAM, uri);
                        send.setClipData(ClipData.newRawUri(filename, uri));
                        send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                        try { startActivity(Intent.createChooser(send, "Share HTML file")); }
                        catch (ActivityNotFoundException e) { toast("No app can share this file."); }
                    });
                }
            } catch (Exception e) { fail("Could not prepare HTML: " + safeMessage(e)); }
        });
    }

    private void downloadFile(String url, String name, String mime) {
        busy = true;
        toolbar.setVisibility(View.VISIBLE);
        status.setText("Preparing download…");
        String cookie = CookieManager.getInstance().getCookie(ShareUpload.ORIGIN);
        worker.execute(() -> {
            File staged = null;
            HttpURLConnection connection = null;
            try {
                connection = (HttpURLConnection) new URL(url).openConnection();
                connection.setInstanceFollowRedirects(false);
                connection.setConnectTimeout(20000);
                connection.setReadTimeout(90000);
                if (cookie != null) connection.setRequestProperty("Cookie", cookie);
                if (connection.getResponseCode() != 200) throw new IOException("Server returned HTTP " + connection.getResponseCode());
                staged = File.createTempFile("medlist-download-", ".tmp", getCacheDir());
                try (InputStream input = connection.getInputStream(); OutputStream output = new FileOutputStream(staged)) {
                    ShareUpload.copyLimited(input, output, ShareUpload.MAX_RESPONSE_BYTES);
                }
                File ready = staged;
                runOnUiThread(() -> offerSave(ready, name, mime));
            } catch (Exception e) {
                if (staged != null) staged.delete();
                fail("Download failed: " + safeMessage(e));
            } finally { if (connection != null) connection.disconnect(); }
        });
    }

    private void downloadBlob(String url, String name, String mime) {
        busy = true;
        toolbar.setVisibility(View.VISIBLE);
        status.setText("Preparing download…");
        // Read only the requested same-origin blob; no persistent JavaScript-to-native bridge.
        String token = "__medlistDownload" + UUID.randomUUID().toString().replace("-", "");
        String script = "(async()=>{try{const b=await(await fetch(" + JSONObject.quote(url)
            + ")).blob();if(b.size>15728640)throw Error('File too large');const r=new FileReader();"
            + "r.onload=()=>window['" + token + "']={data:r.result};r.onerror=()=>window['" + token
            + "']={error:true};r.readAsDataURL(b);}catch(e){window['" + token + "']={error:true};}})();";
        web.evaluateJavascript(script, ignored -> pollBlob(token, name, mime, 0));
    }

    private void pollBlob(String token, String name, String mime, int attempt) {
        if (isDestroyed()) return;
        if (!ShareUpload.isTrusted(web.getUrl()) || attempt > 60) { fail("Download interrupted. Please try again."); return; }
        web.evaluateJavascript("window['" + token + "']||null", result -> {
            if ("null".equals(result)) {
                web.postDelayed(() -> pollBlob(token, name, mime, attempt + 1), 250);
                return;
            }
            web.evaluateJavascript("delete window['" + token + "']", null);
            worker.execute(() -> {
                File staged = null;
                try {
                    JSONObject value = new JSONObject(result);
                    String data = value.getString("data");
                    int split = data.indexOf(',');
                    if (split < 0 || data.length() > 22 * 1024 * 1024) throw new IOException("Invalid download");
                    byte[] bytes = android.util.Base64.decode(data.substring(split + 1), android.util.Base64.DEFAULT);
                    staged = File.createTempFile("medlist-download-", ".tmp", getCacheDir());
                    try (OutputStream output = new FileOutputStream(staged)) { output.write(bytes); }
                    File ready = staged;
                    runOnUiThread(() -> offerSave(ready, name, mime));
                } catch (Exception e) { if (staged != null) staged.delete(); fail("Could not save the generated download. Try again."); }
            });
        });
    }

    private void offerSave(File file, String name, String mime) {
        if (isDestroyed()) { file.delete(); return; }
        busy = false;
        toolbar.setVisibility(View.GONE);
        pendingDownload = file;
        Intent save = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        save.addCategory(Intent.CATEGORY_OPENABLE);
        save.setType(mime == null || mime.isEmpty() ? "application/octet-stream" : mime);
        save.putExtra(Intent.EXTRA_TITLE, name);
        try { startActivityForResult(save, SAVE_FILE); }
        catch (ActivityNotFoundException e) { file.delete(); pendingDownload = null; showError("No document saver is installed."); }
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == PICK_FILE && fileCallback != null) {
            List<Uri> uris = new ArrayList<>();
            if (result == RESULT_OK && data != null) {
                if (data.getClipData() != null) for (int i = 0; i < data.getClipData().getItemCount(); i++)
                    uris.add(data.getClipData().getItemAt(i).getUri());
                else if (data.getData() != null) uris.add(data.getData());
            }
            fileCallback.onReceiveValue(uris.isEmpty() ? null : uris.toArray(new Uri[0]));
            fileCallback = null;
        }
        if (request == SAVE_FILE && pendingDownload != null) {
            File file = pendingDownload;
            pendingDownload = null;
            if (result != RESULT_OK || data == null || data.getData() == null) { file.delete(); status.setText("Save cancelled"); return; }
            Uri uri = data.getData();
            busy = true;
            worker.execute(() -> {
                try (InputStream input = new FileInputStream(file); OutputStream output = getContentResolver().openOutputStream(uri)) {
                    if (output == null) throw new IOException("Cannot open save location");
                    ShareUpload.copyLimited(input, output, ShareUpload.MAX_RESPONSE_BYTES);
                    runOnUiThread(() -> { busy = false; status.setText("File saved"); });
                } catch (Exception e) { fail("Save failed: " + safeMessage(e)); }
                finally { file.delete(); }
            });
        }
    }

    private void openExternal(Uri uri) {
        String scheme = uri.getScheme();
        if (!"https".equals(scheme) && !"http".equals(scheme) && !"mailto".equals(scheme) && !"tel".equals(scheme)) return;
        try { startActivity(new Intent(Intent.ACTION_VIEW, uri)); }
        catch (ActivityNotFoundException e) { toast("No app can open this link."); }
    }
    private static String safeMessage(Exception e) {
        // Do not display provider paths, tokens, filenames or private server responses.
        if (e.getClass() == IOException.class && e.getMessage() != null) return e.getMessage();
        return "Connection or file access was interrupted.";
    }
    private void fail(String message) { runOnUiThread(() -> { if (!isDestroyed()) { busy = false; showError(message); } }); }
    private void showError(String message) {
        toolbar.setVisibility(View.GONE);
        new AlertDialog.Builder(this).setTitle("Med List Trial").setMessage(message)
            .setPositiveButton("Retry", (dialog, which) -> {
                if (pendingShare != null && pendingShare.exists()) openPending(); else web.reload();
            }).setNegativeButton("Close", null).show();
    }
    private void toast(String message) { Toast.makeText(this, message, Toast.LENGTH_LONG).show(); }
    @Override protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        checkpointDraft();
        // Never parcel WebView history: local shared HTML can exceed Android's
        // Binder limit and crash the Activity as soon as a picker/app opens.
        String page = web.getUrl();
        if (ShareUpload.isTrusted(page)) state.putString("page", page);
        if (pendingDownload != null) state.putString("pendingDownload", pendingDownload.getName());
        if (pendingShare != null && (ShareUpload.ORIGIN + "/native-share").equals(web.getUrl())) { state.putString("pendingShare", pendingShare.getName()); state.putString("pendingName", pendingName); }
    }
    private void checkpointDraft() {
        if (web != null && ShareUpload.isTrusted(web.getUrl()))
            web.evaluateJavascript("window.__medlistSaveDraft && window.__medlistSaveDraft()", null);
    }
    @Override protected void onPause() {
        checkpointDraft();
        CookieManager.getInstance().flush();
        super.onPause();
    }
    @SuppressWarnings("deprecation")
    @Override public void onBackPressed() {
        if (busy) { toast("Please wait for the transfer to finish."); return; }
        if (web.canGoBack()) web.goBack(); else super.onBackPressed();
    }
    @Override protected void onDestroy() {
        if (fileCallback != null) fileCallback.onReceiveValue(null);
        worker.shutdown();
        web.destroy();
        super.onDestroy();
    }
}

