#!/usr/bin/env bash
# Store a Gemini API key (from AI Studio) in Secret Manager for the Sutradhar server.
# Run in Cloud Shell. The key is typed into a hidden prompt: it never appears on screen,
# in shell history, in the repo or in GitHub. Safe to run again (adds a new version).
# v2 (13 Dec 2026): the key is checked with a real call to Gemini instead of guessing its format
# (v1 refused a key it should have tried); 3 tries; says what arrived (length and first 4 characters only).
set -euo pipefail
PROJECT_ID="$(cat "$HOME/.sutradhar_project" 2>/dev/null || echo sutradhar-ryuksone)"
RUNTIME_SA="sutradhar-run@${PROJECT_ID}.iam.gserviceaccount.com"
DEPLOY_SA="sutradhar-deploy@${PROJECT_ID}.iam.gserviceaccount.com"
SECRET="gemini-api-key"
TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT

gcloud config set project "$PROJECT_ID" >/dev/null
gcloud services enable secretmanager.googleapis.com generativelanguage.googleapis.com >/dev/null

KEY=""
for TRY in 1 2 3; do
  read -r -s -p "Paste your Gemini API key and press Enter (nothing will show): " KEY || true
  echo
  KEY="$(printf '%s' "$KEY" | tr -d '[:space:]')"
  if [[ -z "$KEY" ]]; then
    echo "Nothing arrived (try $TRY of 3). On a phone: tap the black area, long-press, choose Paste, then press Enter."
    continue
  fi
  CODE="$(printf 'x-goog-api-key: %s\n' "$KEY" | curl -sS -o "$TMP" -w '%{http_code}' --max-time 20 -H @- \
          'https://generativelanguage.googleapis.com/v1beta/models?pageSize=1' 2>/dev/null)" || CODE="000"
  if [[ "$CODE" == "200" ]]; then
    echo "Key works: Gemini answered."
    break
  fi
  REASON="$(grep -o '"message": *"[^"]*"' "$TMP" 2>/dev/null | head -1 | cut -c1-160 || true)"
  echo "Google refused that key (try $TRY of 3): HTTP $CODE ${REASON}"
  echo "What arrived: ${#KEY} characters, starting '${KEY:0:4}'. A full key is usually 39 characters."
  KEY=""
done
if [[ -z "$KEY" ]]; then
  echo "STOPPED: nothing was stored. Next: in AI Studio (https://aistudio.google.com/apikey) tap the key's Copy button, then run the same command again."
  exit 1
fi

if ! gcloud secrets describe "$SECRET" >/dev/null 2>&1; then
  gcloud secrets create "$SECRET" --replication-policy=automatic >/dev/null
fi
printf '%s' "$KEY" | gcloud secrets versions add "$SECRET" --data-file=- >/dev/null
unset KEY
for SA in "$RUNTIME_SA" "$DEPLOY_SA"; do
  gcloud secrets add-iam-policy-binding "$SECRET" --member="serviceAccount:$SA" \
    --role=roles/secretmanager.secretAccessor >/dev/null
done
VERSION="$(gcloud secrets versions list "$SECRET" --sort-by=~createTime --limit=1 --format='value(name)')"
cat <<EOF

----- PASTE THIS BACK TO CLAUDE (or to Antigravity) -----
KEY STORED OK
GEMINI_SECRET=${SECRET}:${VERSION}
----- END -----
EOF
