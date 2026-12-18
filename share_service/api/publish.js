const crypto = require("crypto");

const MAX_BYTES = 4 * 1024 * 1024;
const TTL_SECONDS = 48 * 60 * 60;

module.exports.config = { api: { bodyParser: false } };

async function readRawBody(req) {
  const chunks = [];
  let size = 0;
  for await (const chunk of req) {
    size += chunk.length;
    if (size > MAX_BYTES) {
      const error = new Error("The HTML file exceeds the 4 MiB sharing limit.");
      error.statusCode = 413;
      throw error;
    }
    chunks.push(chunk);
  }
  return Buffer.concat(chunks);
}

function safeEqual(a, b) {
  const left = Buffer.from(String(a || ""));
  const right = Buffer.from(String(b || ""));
  return left.length === right.length && left.length > 0 &&
    crypto.timingSafeEqual(left, right);
}

function sendJson(res, status, payload) {
  res.setHeader("Content-Type", "application/json; charset=utf-8");
  res.setHeader("Cache-Control", "no-store");
  return res.status(status).json(payload);
}

module.exports = async function handler(req, res) {
  if (req.method !== "POST") {
    res.setHeader("Allow", "POST");
    return sendJson(res, 405, { error: "Method not allowed." });
  }

  const secret = process.env.MED_LIST_SHARE_SECRET || "";
  const authorization = req.headers.authorization || "";
  const suppliedSecret = authorization.startsWith("Bearer ")
    ? authorization.slice(7)
    : "";
  if (secret.length < 32 || !safeEqual(suppliedSecret, secret)) {
    return sendJson(res, 401, { error: "Unauthorized." });
  }

  const redisUrl = (process.env.MED_LIST_SHARE_REDIS_REST_URL || "").replace(/\/+$/, "");
  const redisToken = process.env.MED_LIST_SHARE_REDIS_REST_TOKEN || "";
  if (!redisUrl || !redisToken) {
    return sendJson(res, 503, { error: "Sharing storage is not configured." });
  }

  let htmlBuffer;
  try {
    htmlBuffer = await readRawBody(req);
  } catch (error) {
    return sendJson(res, error.statusCode || 400, { error: error.message || "Could not read HTML." });
  }

  if (!htmlBuffer.length) {
    return sendJson(res, 400, { error: "No HTML file was supplied." });
  }
  const htmlStart = htmlBuffer.subarray(0, 4096).toString("utf8");
  if (!/<(?:!doctype\\s+html|html\\b|head\\b)/i.test(htmlStart)) {
    return sendJson(res, 400, { error: "The uploaded content is not valid HTML." });
  }

  const id = crypto.randomBytes(18).toString("base64url");
  const filename = String(req.headers["x-file-name"] || "offer-list.html")
    .replace(/[\\r\\n\\0]/g, "")
    .replace(/[^a-zA-Z0-9._-]+/g, "_")
    .slice(0, 120) || "offer-list.html";
  const record = JSON.stringify({
    html: htmlBuffer.toString("utf8"),
    filename,
    createdAt: Date.now()
  });

  try {
    const redisResponse = await fetch(redisUrl, {
      method: "POST",
      headers: {
        Authorization: "Bearer " + redisToken,
        "Content-Type": "application/json"
      },
      body: JSON.stringify(["SET", "med-list-share:" + id, record, "EX", TTL_SECONDS])
    });
    const redisPayload = await redisResponse.json().catch(() => ({}));
    if (!redisResponse.ok || redisPayload.error || redisPayload.result !== "OK") {
      return sendJson(res, 502, { error: "Could not save the HTML file to sharing storage." });
    }

    const configuredOrigin = (process.env.MED_LIST_SHARE_PUBLIC_ORIGIN || "").trim();
    const deploymentHost = process.env.VERCEL_URL || "";
    const origin = (configuredOrigin || (deploymentHost ? "https://" + deploymentHost : ""))
      .replace(/\\/+$/, "");
    if (!origin) {
      return sendJson(res, 500, { error: "The sharing URL is not configured for this deployment." });
    }

    return sendJson(res, 201, {
      ok: true,
      url: origin + "/s/" + id,
      expiresAt: Date.now() + TTL_SECONDS * 1000,
      ttlSeconds: TTL_SECONDS
    });
  } catch (error) {
    return sendJson(res, 502, { error: "Could not reach sharing storage. Please retry." });
  }
};
