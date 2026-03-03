FROM ghcr.io/bnb-chain/bsc:latest
USER root
RUN mkdir -p /bsc/config
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh
EXPOSE 8545 8546 30303
ENTRYPOINT ["/entrypoint.sh"]
