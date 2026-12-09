#!/usr/bin/env bash
# Zapisuje dane scrapera do repozytorium; odporne na równoległe przebiegi (cloud i pl).
set -u
MSG="$1"
git config user.name "nfz-scraper"
git config user.email "actions@github.com"
git add -A data docs/pliki
if git diff --cached --quiet; then echo "Brak zmian w danych"; exit 0; fi
git commit -qm "$MSG"
for i in 1 2 3 4 5; do
  git pull -q --rebase -X theirs origin main || { git rebase --abort; sleep 5; continue; }
  python scraper/rebuild_index.py && git add data/index.json && (git diff --cached --quiet || git commit -qm "Indeks danych")
  git push -q origin HEAD:main && { echo "Wypchnięto"; exit 0; }
  sleep $((i * 7))
done
echo "Nie udało się wypchnąć danych"; exit 1
