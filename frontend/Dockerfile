FROM node:22-alpine AS build

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY . .

ARG VITE_API_URL=http://localhost:8000
ENV VITE_API_URL=${VITE_API_URL}
# The token is compiled into the bundle, so anyone who can load the page can read it.
# It is a shop gate for the API, not a user login.
ARG VITE_API_TOKEN=
ENV VITE_API_TOKEN=${VITE_API_TOKEN}
RUN npm run build

FROM nginxinc/nginx-unprivileged:stable-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 8080