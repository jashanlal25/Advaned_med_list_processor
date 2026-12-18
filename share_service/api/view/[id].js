function sendExpired(res) {
  res.setHeader("Content-Type", "text/html; charset=utf-8");
  res.setHeader("Cache-Control", "no-store");
  res.setHeader("X-Content-Type-Options", "nosniff");
  return res.status(404).send("<!doctype html><html><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"><title>Link expired</title><style>body{font:16px system-ui,sans-serif;max-width:560px;margin:12vh auto;padding:24px;color:#222;text-align:center}h1{font-size:24px}</style></head><body><h1>This sharing link has expired</h1><p>This HTML offer list is no longer available. Please ask the sender to generate a new link.</p></body></html>");
}

module.exports = async function handler(req, res) {
  if (req.method !== "GET") {
    res.setHeader("Allow", "GET");
    return res.status(405).send("Method not allowed.");
  }

  const id = String(req.query.id || "");
  if (!/^[A-Za-z0-9_-]{20,40}$/.test(id)) return sendExpired(res);

  const redisUrl = (process.env.MED_LIST_SHARE_REDIS_REST_URL || "").replace(/\/+$/, "");
  const redisToken = process.env.MED_LIST_SHARE_REDIS_REST_TOKEN || "";
  if (!redisUrl || !redisToken) {
    res.setHeader("Cache-Control", "no-store");
    return res.status(503).send("Sharing storage is not configured.");
  }

  try {
    const response = await fetch(redisUrl, {
      method: "POST",
      headers: {
        Authorization: "Bearer " + redisToken,
        "Content-Type": "application/json"
      },
      body: JSON.stringify(["GET", "med-list-share:" + id])
    });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok || payload.error || !payload.result) return sendExpired(res);

    let record;
    try {
      record = JSON.parse(payload.result);
    } catch (_) {
      return sendExpired(res);
    }
    if (!record || typeof record.html !== "string") return sendExpired(res);

    res.setHeader("Content-Type", "text/html; charset=utf-8");
    res.setHeader("Cache-Control", "no-store, max-age=0");
    res.setHeader("X-Content-Type-Options", "nosniff");
    res.setHeader("Referrer-Policy", "no-referrer");
    // Render the offer list with scripts enabled, but in an opaque sandboxed
    // origin so its scripts cannot read this service's cookies or storage.
    res.setHeader(
      "Content-Security-Policy",
      "sandbox allow-scripts allow-popups allow-popups-to-escape-sandbox allow-modals allow-downloads; " +
      "default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net; " +
      "style-src 'unsafe-inline' https://cdnjs.cloudflare.com https://cdn.jsdelivr.net; " +
      "img-src data: blob:; font-src data: https://cdnjs.cloudflare.com https://cdn.jsdelivr.net; " +
      "connect-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    );
    return res.status(200).send(record.html);
  } catch (error) {
    res.setHeader("Cache-Control", "no-store");
    return res.status(502).send("Could not load this sharing link. Please try again.");
  }
};
