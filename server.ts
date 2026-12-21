import 'dotenv/config';
import express from 'express';
import fs from 'fs';
import path from 'path';
import { fileURLToPath } from 'url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const PORT = Number(process.env.PORT || 3000);
const PYTHON_BACKEND_URL = (process.env.PYTHON_BACKEND_URL || '').trim().replace(/\/+$/, '');

function maskBackendUrl(raw: string): string | null {
  if (!raw) return null;
  try {
    const u = new URL(raw);
    return `${u.protocol}//${u.host}`;
  } catch {
    return null;
  }
}

async function startServer() {
  const app = express();
  app.use(express.json({ limit: '25mb' }));

  // Live probe against configured Python FastAPI ML backend
  app.get('/api/status', async (_req, res) => {
    const checkedAt = new Date().toISOString();
    const emptyModels = {
      rf: false,
      xgboost: false,
      transformer: false,
      gnn: false,
      hybrid: false,
    };

    if (!PYTHON_BACKEND_URL) {
      res.json({
        reachable: false,
        backendUrlConfigured: false,
        backendUrlMasked: null,
        checkedAt,
        trainedModels: emptyModels,
        amrfinderAvailable: false,
        biopythonAvailable: false,
        pytorchAvailable: false,
        pygAvailable: false,
        message:
          'PYTHON_BACKEND_URL is not configured. Browser-side FASTA validation, split auditing, evidence graph, and report export remain active.',
      });
      return;
    }

    try {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 3500);
      const upstream = await fetch(`${PYTHON_BACKEND_URL}/health`, {
        signal: controller.signal,
      });
      clearTimeout(timeout);

      if (!upstream.ok) {
        throw new Error(`HTTP ${upstream.status}`);
      }
      const data = await upstream.json();
      const isGonoAmrBackend =
        data &&
        typeof data === 'object' &&
        (data.service === 'gonoamr-hybrid-backend' ||
          (data.trainedModels &&
            typeof data.trainedModels === 'object' &&
            'hybrid' in data.trainedModels &&
            'amrfinderAvailable' in data));

      if (!isGonoAmrBackend) {
        res.json({
          reachable: false,
          backendUrlConfigured: true,
          backendUrlMasked: maskBackendUrl(PYTHON_BACKEND_URL),
          checkedAt,
          trainedModels: emptyModels,
          checkpointMetadataAvailable: false,
          amrfinderAvailable: false,
          biopythonAvailable: false,
          pytorchAvailable: false,
          pygAvailable: false,
          sklearnAvailable: false,
          xgboostAvailable: false,
          message:
            'PYTHON_BACKEND_URL responded on /health, but it is NOT a GonoAMR Hybrid FastAPI backend (missing service/trainedModels schema — another service may be using port 8000). Start FastAPI on port 8001 and update PYTHON_BACKEND_URL.',
        });
        return;
      }

      res.json({
        reachable: true,
        backendUrlConfigured: true,
        backendUrlMasked: maskBackendUrl(PYTHON_BACKEND_URL),
        checkedAt,
        trainedModels: data.trainedModels ?? emptyModels,
        checkpointMetadataAvailable: Boolean(data.checkpointMetadataAvailable),
        amrfinderAvailable: Boolean(data.amrfinderAvailable),
        biopythonAvailable: Boolean(data.biopythonAvailable),
        pytorchAvailable: Boolean(data.pytorchAvailable),
        pygAvailable: Boolean(data.pygAvailable),
        sklearnAvailable: Boolean(data.sklearnAvailable),
        xgboostAvailable: Boolean(data.xgboostAvailable),
        message: data.message || 'Connected to Python FastAPI ML backend.',
      });
    } catch {
      res.json({
        reachable: false,
        backendUrlConfigured: true,
        backendUrlMasked: maskBackendUrl(PYTHON_BACKEND_URL),
        checkedAt,
        trainedModels: emptyModels,
        checkpointMetadataAvailable: false,
        amrfinderAvailable: false,
        biopythonAvailable: false,
        pytorchAvailable: false,
        pygAvailable: false,
        sklearnAvailable: false,
        xgboostAvailable: false,
        message:
          'Configured PYTHON_BACKEND_URL did not respond to /health. Start FastAPI (`uvicorn app.main:app --port 8001`) to enable ML inference.',
      });
    }
  });

  // Explicit proxy endpoint forwarding JSON routes + query strings to Python FastAPI
  app.all('/api/backend/*', async (req, res) => {
    if (!PYTHON_BACKEND_URL) {
      res.status(503).json({
        error: 'Python ML backend is not configured (set PYTHON_BACKEND_URL).',
      });
      return;
    }
    const subPath = req.path.replace(/^\/api\/backend/, '');
    if (!/^\/[a-zA-Z0-9_/-]*$/.test(subPath)) {
      res.status(400).json({ error: 'Invalid backend route path.' });
      return;
    }

    const queryIndex = req.originalUrl.indexOf('?');
    const queryString = queryIndex !== -1 ? req.originalUrl.slice(queryIndex) : '';

    try {
      const targetUrl = `${PYTHON_BACKEND_URL}${subPath}${queryString}`;
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 120000);
      const upstream = await fetch(targetUrl, {
        method: req.method,
        headers: { 'content-type': 'application/json' },
        body: req.method === 'GET' || req.method === 'HEAD' ? undefined : JSON.stringify(req.body),
        signal: controller.signal,
      });
      clearTimeout(timeout);
      const text = await upstream.text();
      res
        .status(upstream.status)
        .type(upstream.headers.get('content-type') || 'application/json')
        .send(text);
    } catch {
      res.status(502).json({ error: 'Failed to reach configured Python FastAPI backend.' });
    }
  });

  if (process.env.NODE_ENV !== 'production') {
    const { createServer: createViteServer } = await import('vite');
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const localDist = path.resolve(__dirname, 'dist');
    const parentDist = path.resolve(__dirname, '..', 'dist');
    const distDir = fs.existsSync(localDist) ? localDist : parentDist;
    app.use(express.static(distDir));
    app.get('*', (_req, res) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }

  app.listen(PORT, '0.0.0.0', () => {
    console.log(`GonoAMR Hybrid server listening on http://localhost:${PORT}`);
  });
}

startServer();
