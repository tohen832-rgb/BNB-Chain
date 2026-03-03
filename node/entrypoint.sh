#!/bin/sh
set -e

DATA_DIR=/bsc/data

echo "Starting BSC node..."
exec geth \
    --config /bsc/config.toml \
    --datadir /bsc/data \
    --http \
    --http.addr 0.0.0.0 \
    --http.port 8545 \
    --http.vhosts "*" \
    --http.api eth,net,web3 \
    --verbosity 3