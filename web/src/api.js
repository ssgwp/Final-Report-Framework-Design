async function readError(res) {
  const text = await res.text();
  try {
    const body = JSON.parse(text);
    const detail = body.detail ?? body.error;
    if (Array.isArray(detail)) {
      return detail.map((item) => (typeof item === "string" ? item : item.msg || JSON.stringify(item))).join(" ");
    }
    if (detail && typeof detail === "object") return detail.msg || JSON.stringify(detail);
    return detail || text || res.statusText;
  } catch {
    return text || res.statusText;
  }
}

export async function fetchInfo() {
  const res = await fetch("/api/info");
  if (!res.ok) throw new Error(await readError(res));
  return res.json();
}

export async function previewFiles(formData) {
  const res = await fetch("/api/preview", { method: "POST", body: formData });
  if (!res.ok) throw new Error(await readError(res));
  return res.json();
}

export async function startJob(formData) {
  const res = await fetch("/api/jobs", { method: "POST", body: formData });
  if (!res.ok) throw new Error(await readError(res));
  return res.json();
}

export async function fetchResult(jobId) {
  const res = await fetch(`/api/jobs/${jobId}/result`);
  if (!res.ok) throw new Error(await readError(res));
  return res.json();
}

export function subscribeJob(jobId, { onLog, onDone, onError }) {
  const source = new EventSource(`/api/jobs/${jobId}/events`);
  source.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.type === "log") onLog(msg.line);
    if (msg.type === "done") {
      source.close();
      onDone();
    }
    if (msg.type === "error") {
      source.close();
      onError(msg.error || "Simulation failed", msg.traceback);
    }
  };
  source.onerror = () => {
    if (source.readyState === EventSource.CLOSED) return;
    source.close();
    onError("Lost connection to the simulation server.");
  };
  return () => source.close();
}

export function downloadUrl(jobId, kind) {
  return `/api/jobs/${jobId}/download/${kind}`;
}

export function templateUrl(filename) {
  return `/api/templates/${filename}`;
}
