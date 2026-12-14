FROM node:22-bookworm-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-fund
COPY . .
ARG NEXT_PUBLIC_API_URL
ARG NEXT_PUBLIC_REGISTRATION=false
ARG LOCAL_WEB_BUILD=false
ENV NEXT_PUBLIC_REGISTRATION=$NEXT_PUBLIC_REGISTRATION NEXT_PUBLIC_DEVELOPER_MODE=false
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL NEXT_TELEMETRY_DISABLED=1
RUN node -e "const u=new URL(process.env.NEXT_PUBLIC_API_URL); if(u.origin!==process.env.NEXT_PUBLIC_API_URL||(u.protocol!=='https:'&&!(process.env.LOCAL_WEB_BUILD==='true'&&u.protocol==='http:'&&u.hostname==='localhost')))process.exit(1)"
RUN npm run build

FROM node:22-bookworm-slim AS runtime
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000
COPY --from=build --chown=node:node /app/package.json /app/package-lock.json ./
COPY --from=build --chown=node:node /app/node_modules ./node_modules
COPY --from=build --chown=node:node /app/.next ./.next
COPY --from=build --chown=node:node /app/public ./public
COPY --from=build --chown=node:node /app/next.config.mjs ./next.config.mjs
USER node
EXPOSE 3000
HEALTHCHECK --interval=30s --timeout=5s CMD node -e "fetch('http://127.0.0.1:3000/').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["npm", "run", "start", "--", "--hostname", "0.0.0.0"]
