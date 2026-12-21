# GonoAMR Hybrid — React/Vite Frontend + Express API Gateway
# Uses the existing Bun lockfile (bun.lock, lockfileVersion 2 -> Bun >= 1.4.0 via oven/bun:1-alpine).
# Runtime container is Node.js 22 Alpine running as non-root user `node` on port 3000.

FROM oven/bun:1-alpine AS deps
WORKDIR /app
COPY package.json bun.lock ./
RUN bun install --frozen-lockfile

FROM oven/bun:1-alpine AS prod-deps
WORKDIR /app
COPY package.json bun.lock ./
RUN bun install --frozen-lockfile --production

FROM node:22-alpine AS builder
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY package.json tsconfig.json vite.config.ts index.html server.ts ./
COPY src ./src
COPY public ./public

# Build static Vite frontend (./dist) and bundle Express gateway (./dist-server/server.mjs)
RUN ./node_modules/.bin/vite build && \
    ./node_modules/.bin/esbuild server.ts \
      --platform=node \
      --bundle \
      --format=esm \
      --packages=external \
      --outfile=dist-server/server.mjs

FROM node:22-alpine AS runner

ENV NODE_ENV=production \
    PORT=3000 \
    PYTHON_BACKEND_URL=http://backend:8001

WORKDIR /app
COPY --chown=node:node package.json ./package.json
COPY --from=prod-deps --chown=node:node /app/node_modules ./node_modules
COPY --from=builder --chown=node:node /app/dist ./dist
COPY --from=builder --chown=node:node /app/dist-server ./dist-server

USER node
EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:3000/api/status').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"

CMD ["node", "dist-server/server.mjs"]
