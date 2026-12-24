# Universal Supplier-Link Import Upgrade

## Goal

Extend the existing Med List Android app so a supplier offer link can be captured from more website layouts, then processed by the existing Files ready batch and Process workflow. This is an upgrade to the current application, not a rewrite.

## Baseline and safety

- Development starts from the commit used for Test APK 1.5.10: `a57f189b16895a8d07006941bb021b7a280ff96f`.
- Work stays on `feature/universal-supplier-link-import-test`.
- The `main` branch is not modified during development.
- Existing Tehseen and Anas paths remain specialized and are not replaced by the generic path.
- Manual HTML/TXT upload and the existing processing/output pipeline remain in place.
- The Android test package remains `com.medlist.nativeapp.test`; the baseline is versionCode 16 / versionName 1.5.10-test.

## Six priorities

1. **Universal iframe collector** — the isolated Android capture WebView injects a data-only collector into HTTPS frames, scans table rows in each frame, and checks accessible `srcdoc` / `about:blank` child documents. Tehseen's existing origin/path restrictions remain.
2. **Flexible HTML parser** — retain known `tr.item-row` and `tr.item` parsing; use a conservative fallback for other table layouts, with header mapping and a cautious headerless-row heuristic.
3. **Dynamic-content readiness** — wait for page load and DOM quiet periods, observe later mutations, allow a bounded capture window, and report when no medicine rows are found.
4. **Complete HTML archive** — preserve each captured frame's full document HTML, not only the first matching table, so headers and surrounding markup remain available to the processor.
5. **Medicine normalization** — map medicine name, code, discount, trade price, bonus and tax where the source provides them; retain raw row HTML for traceability. Do not invent missing values.
6. **Import diagnostics** — report table/frame counts, duplicate table markup, known-format and generic rows, extracted rows, repeated row signatures, and generic rows skipped with reasons.

## Five implementation phases

1. **Baseline and safeguards:** use the 1.5.10 test baseline, isolate changes on the feature branch, and protect existing supplier workflows.
2. **Capture layer:** add generic Android HTTPS capture, multi-frame collection, DOM readiness checks and complete HTML preservation.
3. **Extraction and normalization:** add the generic table parser as a fallback and connect it to the existing processing pipeline.
4. **Diagnostics and regression coverage:** show import diagnostics in the result card and test generic table fixtures alongside existing Tehseen/Anas contracts.
5. **Single consolidated test release:** run the complete checks first; build one test APK only after the implementation is ready. Merge into main only after user testing and approval.

## Current implementation notes

- Generic capture is client-side in the Android app; arbitrary supplier URLs are not fetched by the Flask server. The generic path requires a public HTTPS page.
- Tehseen and Anas retain their existing specialized paths.
- The captured HTML is saved through the existing IndexedDB Files ready batch. The user still presses Process.
- The 1.5.10 test wrapper currently points to an older Vercel preview origin. Before the consolidated APK is built, its test origin must be verified or replaced with a preview serving this feature branch; the production origin must not be changed.
- The current Vercel Git status reports a build-rate-limit failure for this feature branch. The consolidated APK remains gated until a working preview deployment is available; no Vercel plan upgrade or production deployment has been attempted.
- Pages requiring interactive sign-in, CAPTCHA, or a non-table layout may need a dedicated supplier adapter. A failed generic capture should report diagnostics rather than guess medicine rows.

## Build policy

- Normal commits run tests, Android unit tests and lint; they do **not** build an APK.
- The test APK build is opt-in and runs only after the test job succeeds.
- The first consolidated test APK will use a persistent cached test signing key for future updates. The old 1.5.10 test APK used a runner-generated debug key that is no longer available; the first new signed build therefore requires a one-time reinstall. Later test APKs can reuse the cached key.
- Production `main` remains unchanged until approval. The workflow retains a separate main-APK build/release job for pushes to `main`.
