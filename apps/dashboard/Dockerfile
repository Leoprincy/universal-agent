# UGA dashboard production image: Vite build served by nginx.
FROM node:20-alpine AS build
WORKDIR /app

# VITE_API_BASE_URL must point at the deployed API origin (or be empty for
# same-origin behind the nginx proxy below). VITE_API_KEY must NOT be set —
# production builds ignore it anyway.
ARG VITE_API_BASE_URL=
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL

COPY package.json package-lock.json* ./
RUN npm ci --no-audit --no-fund || npm install --no-audit --no-fund
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
COPY --from=build /app/dist /usr/share/nginx/html
# Official nginx image envsubst's /etc/nginx/templates/*.template into
# conf.d at startup, injecting ${UGA_API_KEY} server-side.
COPY nginx.conf /etc/nginx/templates/default.conf.template
EXPOSE 80
