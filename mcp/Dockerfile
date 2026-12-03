# syntax=docker/dockerfile:1

FROM node:20-slim

WORKDIR /app

COPY package.json package-lock.json ./
RUN --mount=type=cache,target=/root/.npm \
    npm ci

COPY tsconfig.json ./
COPY src/ ./src/
RUN npm run build

ENV MCP_TRANSPORT=sse

CMD ["node", "dist/index.js"]
