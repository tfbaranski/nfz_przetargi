#!/usr/bin/env bash
# Diagnostyka sieciowa portali, które nie odpowiadają z GitHub Actions
set +e
echo "== IP runnera"; curl -s -m 10 https://ipinfo.io/json; echo
HOSTS="serwer-ks.nfz-bydgoszcz.pl www.nfz-bydgoszcz.pl nfz-bydgoszcz.pl www-2.nfz-lublin.pl www.nfz-lublin.pl nfz-lublin.pl sdsikch.nfz-bialystok.pl www.nfz-bialystok.pl nfz-bialystok.pl szoi.nfz.poznan.pl szoi.nfz-poznan.pl www.nfz-poznan.pl aplikacje.nfz-lodz.pl"
for h in $HOSTS; do
  echo "== $h"
  ips=$(dig +short A $h | tr '\n' ' '); echo "DNS: $ips"
  for ip in $(dig +short A $h | grep -E '^[0-9.]+$' | head -1); do
    curl -s -m 8 "https://ipinfo.io/$ip/json" | tr -d '\n' | head -c 300; echo
    for port in 80 443 8080 8443; do
      timeout 6 bash -c "</dev/tcp/$ip/$port" 2>/dev/null && echo "tcp $port OPEN" || echo "tcp $port closed/timeout"
    done
  done
  for scheme in https http; do
    curl -s -o /dev/null -m 20 -A "Mozilla/5.0" -w "$scheme: %{http_code} %{size_download}B %{time_total}s redirect=%{redirect_url}\n" "$scheme://$h/" || echo "$scheme: fail"
  done
  curl -s -o /dev/null -m 20 -A "Mozilla/5.0" -w "ap-pubpst: %{http_code} %{size_download}B\n" "https://$h/ap-pubpst/" 2>/dev/null
done
