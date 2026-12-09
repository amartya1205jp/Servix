# Servix web (landing + cockpit). Static build served by nginx; /api and /process are proxied to the
# agent container, mirroring the production Vercel rewrites (same-origin, relative paths only).
FROM node:22-alpine AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
