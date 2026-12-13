import apiClient from "@/services/api/apiClient";

// Our own API (api.<domain>/api/v1/...) gates every request behind
// the X-Tenant + Authorization headers — see APITenantMiddleware. Those
// headers can only be attached via a real HTTP client (apiClient's axios
// interceptors), never via a plain <a href>/window.open/iframe navigation,
// which is why documents served through our own "secure document" proxy
// views (member/guarantor KYC docs etc.) 400 when opened directly. Files
// stored on Cloudinary's public CDN don't need this and are left as-is.
const API_ORIGIN = (() => {
  try {
    return new URL(import.meta.env.VITE_BACKEND_API_URL || "http://localhost:8000/api/v1").origin;
  } catch {
    return "";
  }
})();

const isOwnApiUrl = (url) => !!API_ORIGIN && typeof url === "string" && url.startsWith(API_ORIGIN);

async function fetchBlob(url) {
  const res = await apiClient.get(url, { responseType: "blob" });
  return res.data;
}

// Turns a Blob into an object URL registered in `win`'s own realm rather
// than the caller's. Chrome silently refuses to navigate a window (or an
// iframe inside a window.document.write()'d document) to a blob: URL that
// was created by a *different* window/document — instead of rendering it,
// it falls back to downloading the blob with a generic UUID filename and
// no extension. Creating the object URL via the target window's own `URL`
// avoids that entirely.
const objectUrlFor = (win, blob) => (win?.URL || URL).createObjectURL(blob);

// Opens a document/image in a new tab. Opens the tab synchronously (before
// the await) so browsers don't treat it as an unsolicited popup.
export async function viewDocument(url) {
  if (!url) return;
  const win = window.open("", "_blank");

  if (!isOwnApiUrl(url)) {
    if (win) win.location.href = url;
    return;
  }

  try {
    const blob = await fetchBlob(url);
    const viewUrl = objectUrlFor(win, blob);
    if (win) win.location.href = viewUrl;
  } catch (err) {
    console.error("Failed to open document:", err);
    win?.close();
  }
}

// Opens a same-origin popup that embeds a (possibly cross-origin, e.g.
// Cloudinary) document/image and triggers print from inside that popup's
// own onload — calling `someCrossOriginWindow.print()` directly from the
// opener throws a SecurityError, but a window we create and populate
// ourselves can safely print itself.
export async function printDocument(url, label = "Document") {
  if (!url) return;
  const win = window.open("", "_blank", "width=850,height=1100");
  if (!win) return;

  let printUrl = url;
  if (isOwnApiUrl(url)) {
    try {
      const blob = await fetchBlob(url);
      printUrl = objectUrlFor(win, blob);
    } catch (err) {
      console.error("Failed to load document for printing:", err);
      win.document.write(`<p style="font-family:sans-serif;color:#64748b;padding:2rem">File could not be loaded.</p>`);
      win.document.close();
      return;
    }
  }

  const isImage = /\.(jpe?g|png|gif|webp|bmp)(\?|$)/i.test(url);
  const safeLabel = String(label).replace(/[<>&]/g, "");

  win.document.write(`
    <!doctype html>
    <html>
      <head><title>${safeLabel}</title></head>
      <body style="margin:0;display:flex;align-items:center;justify-content:center;background:#f8fafc;">
        ${isImage
          ? `<img src="${printUrl}" style="max-width:100%;max-height:100vh;" onload="window.print()" onerror="document.body.innerHTML='<p style=\\'font-family:sans-serif;color:#64748b;padding:2rem\\'>File could not be loaded.</p>'" />`
          : `<iframe src="${printUrl}" style="border:none;width:100vw;height:100vh;" onload="window.print()"></iframe>`}
      </body>
    </html>
  `);
  win.document.close();
}

const EXT_BY_TYPE = {
  "application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png",
  "image/webp": "webp", "image/gif": "gif",
};

export async function downloadDocument(url, filename) {
  if (!url) return;

  let downloadUrl = url;
  let objectUrl = null;
  if (isOwnApiUrl(url)) {
    try {
      const blob = await fetchBlob(url);
      // Proxied files have no extension in their URL — name them from the file type.
      const ext = EXT_BY_TYPE[(blob.type || "").split(";")[0]];
      if (filename && ext) filename = `${filename.replace(/\.[a-z0-9]{1,5}$/i, "")}.${ext}`;
      objectUrl = downloadUrl = objectUrlFor(window, blob);
    } catch (err) {
      console.error("Failed to load document for download:", err);
      return;
    }
  }

  const a = document.createElement("a");
  a.href = downloadUrl;
  if (filename) a.download = filename;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  document.body.appendChild(a);
  a.click();
  a.remove();

  if (objectUrl) {
    setTimeout(() => URL.revokeObjectURL(objectUrl), 10000);
  }
}
