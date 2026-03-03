# ─────────────────────────────────────────────
# BSC Full Node — Dockerfile
# ─────────────────────────────────────────────
FROM ghcr.io/bnb-chain/bsc:latest

USER root

COPY config.toml /bsc/config.toml
COPY entrypoint.sh /bsc/entrypoint.sh

RUN sed -i 's/\r//' /bsc/entrypoint.sh && \
    chmod +x /bsc/entrypoint.sh && \
    mkdir -p /bsc/data && \
    chown -R 1000:1000 /bsc/data

EXPOSE 8545 8546 30303 30303/udp

ENTRYPOINT ["/bsc/entrypoint.sh"]