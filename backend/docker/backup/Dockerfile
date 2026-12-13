FROM alpine:3.19

# Install postgres client, rclone, and other tools
RUN apk add --no-cache \
    postgresql15-client \
    age \
    curl \
    unzip \
    ca-certificates

# Install rclone
RUN curl -O https://downloads.rclone.org/rclone-current-linux-amd64.zip && \
    unzip rclone-current-linux-amd64.zip && \
    mv rclone-*-linux-amd64/rclone /usr/local/bin/ && \
    chmod +x /usr/local/bin/rclone && \
    rm -rf rclone-*

WORKDIR /app