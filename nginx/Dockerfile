# ===============================
# Build Staff + Client Portal (Vite, frontend/tenant)
# ===============================
FROM node:20-alpine AS tenant_build
WORKDIR /app

ENV PATH=/app/node_modules/.bin:$PATH

COPY frontend/tenant/package*.json ./
RUN --mount=type=cache,target=/root/.npm npm install --no-audit --no-fund

COPY frontend/tenant ./
RUN chmod -R +x /app/node_modules/.bin
RUN npm run build


# ===============================
# Final Nginx Image
# ===============================
FROM nginx:1.25-alpine

# Install openssl
RUN apk add --no-cache openssl

# Remove default config
RUN rm /etc/nginx/conf.d/default.conf

# Copy nginx configs
COPY nginx/nginx.conf /etc/nginx/nginx.conf
COPY nginx/conf.d/ /etc/nginx/conf.d/

# Create directories
RUN mkdir -p /var/www/tenant \
             /var/www/static \
             /var/www/media \
             /var/www/certbot \
             /var/cache/nginx \
             /etc/letsencrypt

# Copy React build output from build stages
# The landing site is Django-rendered (backend/templates/angaba/), so the
# portal build is the only static app here.
COPY --from=tenant_build  /app/dist /var/www/tenant

# Permissions
RUN chmod -R 755 /var/www

# Health check
RUN echo "OK" > /var/www/health.html

EXPOSE 80 443

CMD ["sh", "-c", "nginx -t && nginx -g 'daemon off;'"]
