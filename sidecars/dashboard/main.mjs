import { SidecarApp, Response } from 'sidecar_sdk';
import http from 'node:http';
import { execFile } from 'node:child_process';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const app = new SidecarApp();
const port = process.env.CODEX_DUO_PORT || '8765';
const dashboard = resolve(
  fileURLToPath(new URL('.', import.meta.url)),
  '../../skills/antigravity-codex-duo/scripts/dashboard.py',
);
const NO_STORE = { 'Cache-Control': 'no-store' };
let ensurePromise = null;

function ensureDashboard() {
  if (!ensurePromise) {
    ensurePromise = new Promise((resolveDone, reject) => {
      execFile('python3', [dashboard, '--ensure', '--port', port], (err) => {
        if (err) {
          ensurePromise = null;
          reject(err);
        } else {
          resolveDone();
        }
      });
    });
  }
  return ensurePromise;
}

function requestRaw(path, method) {
  return new Promise((resolveDone, reject) => {
    const req = http.request({ host: '127.0.0.1', port, path, method }, (res) => {
      let body = '';
      res.setEncoding('utf8');
      res.on('data', (chunk) => { body += chunk; });
      res.on('error', reject);
      res.on('end', () => resolveDone({
        status: res.statusCode || 200,
        contentType: res.headers['content-type'] || 'application/octet-stream',
        body,
      }));
    });
    req.on('error', reject);
    req.end();
  });
}

async function fetchBackend(path, method = 'GET') {
  try {
    return await requestRaw(path, method);
  } catch {
    ensurePromise = null;
    await ensureDashboard();
    return requestRaw(path, method);
  }
}

function toResponse(res) {
  return new Response(res.body, {
    status: res.status,
    contentType: res.contentType,
    headers: NO_STORE,
  });
}

function unavailable() {
  return new Response(JSON.stringify({ error: 'dashboard backend unavailable' }), {
    status: 502,
    contentType: 'application/json; charset=utf-8',
    headers: NO_STORE,
  });
}

app.page('/', async (data) => {
  try {
    const res = await fetchBackend('/');
    const conv = (data && data.conversationId) || app.config?.conversationId || '';
    const id = JSON.stringify(String(conv)).replaceAll('<', '\\u003c');
    const html = res.body.replace('<head>', () =>
      '<head><script>window.__DUO_HOST_CONV__=' + id + ';</script>');
    return new Response(html, {
      status: res.status,
      contentType: 'text/html; charset=utf-8',
      headers: NO_STORE,
    });
  } catch {
    return unavailable();
  }
});

app.api('/api/health', async () => {
  try {
    const res = await fetchBackend('/api/health');
    const payload = {
      ...JSON.parse(res.body),
      conversation_id: app.config?.conversationId || '',
    };
    return new Response(JSON.stringify(payload), {
      status: res.status,
      contentType: 'application/json; charset=utf-8',
      headers: NO_STORE,
    });
  } catch {
    return unavailable();
  }
}, 'GET');

app.api('/api/runs', async (data) => {
  try {
    const all = data?.all === '1';
    return toResponse(await fetchBackend(all ? '/api/runs?all=1' : '/api/runs'));
  } catch {
    return unavailable();
  }
}, 'GET');

app.api('/api/run', async (data) => {
  try {
    const id = String(data?.id || '');
    return toResponse(await fetchBackend('/api/run?id=' + encodeURIComponent(id)));
  } catch {
    return unavailable();
  }
}, 'GET');

app.api('/api/runs/cleanup', async () => {
  try {
    return toResponse(await fetchBackend('/api/runs/cleanup', 'POST'));
  } catch {
    return unavailable();
  }
}, 'POST');

app.run();
