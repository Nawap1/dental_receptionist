FROM node:22-alpine AS build
RUN npm install --global pnpm@11.19.0
WORKDIR /app/web
COPY web/package.json web/pnpm-lock.yaml web/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY clinic.yaml /app/clinic.yaml
COPY web ./
ENV NEXT_TELEMETRY_DISABLED=1
RUN pnpm build

FROM node:22-alpine
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000 CLINIC_CONFIG=/app/clinic.yaml
WORKDIR /app/web
COPY clinic.yaml /app/clinic.yaml
COPY --from=build --chown=node:node /app/web/.next/standalone ./
COPY --from=build --chown=node:node /app/web/.next/static ./.next/static
USER node
CMD ["node", "server.js"]
