#!/usr/bin/env bash
set -euo pipefail

confirmed_file="$1"
git config user.name "github-actions[bot]"
git config user.email "github-actions[bot]@users.noreply.github.com"

for attempt in 1 2 3 4 5; do
    git fetch origin main
    git switch -C thumbnail-pool origin/main
    python -m scripts.update_confirmed_pool "$confirmed_file" results
    git add results/pool.json results/pool.txt results/working_shuffled.json \
        results/working_sample_10.json results/working_sample_10.txt \
        results/working_sample_50.json results/working_sample_50.txt \
        results/working_sample_100.json results/working_sample_100.txt
    if git diff --cached --quiet; then
        exit 0
    fi
    git commit -m "Update image-confirmed pool"
    if git push origin HEAD:main; then
        exit 0
    fi
    echo "Pool-Aktualisierung kollidierte mit einem anderen Commit (Versuch $attempt/5)." >&2
done

echo "Pool-Aktualisierung konnte nicht veroeffentlicht werden." >&2
exit 1
