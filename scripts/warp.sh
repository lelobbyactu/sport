#!/bin/bash
# Cloudflare WARP (gratuit) en proxy SOCKS 127.0.0.1:40000 : YouTube bloque les IP de GitHub Actions, pas celles de WARP.
set -e
curl -fsSL https://pkg.cloudflareclient.com/pubkey.gpg | sudo gpg --yes --dearmor -o /usr/share/keyrings/cloudflare-warp-archive-keyring.gpg
echo "deb [signed-by=/usr/share/keyrings/cloudflare-warp-archive-keyring.gpg] https://pkg.cloudflareclient.com/ $(lsb_release -cs) main" | sudo tee /etc/apt/sources.list.d/cloudflare-client.list > /dev/null
sudo apt-get update -qq && sudo apt-get install -y -qq cloudflare-warp > /dev/null
for i in 1 2 3 4 5; do warp-cli --accept-tos registration new && break; sleep 3; done
warp-cli --accept-tos mode proxy
warp-cli --accept-tos connect
for i in $(seq 1 15); do
  curl -s -m 5 --socks5-hostname 127.0.0.1:40000 https://www.cloudflare.com/cdn-cgi/trace | grep -q "warp=on" && { echo "WARP actif"; exit 0; }
  sleep 2
done
echo "WARP ne répond pas"; exit 1
