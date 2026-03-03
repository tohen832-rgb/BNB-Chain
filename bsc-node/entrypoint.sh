#!/bin/sh
geth --datadir /data --networkid 56 --http --http.addr 0.0.0.0 --http.port 8545 --http.vhosts '*' --http.api eth,net,web3 --verbosity 3