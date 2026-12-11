#!/usr/bin/env bash
# Store a Gemini API key (from AI Studio) in Secret Manager for the Sutradhar server.
# Run in Cloud Shell. The key is typed into a hidden prompt: it never appears on screen,
# in shell history, in the repo or in GitHub. Safe to run again (adds a new version).
set -euo pipefail
PROJECT_ID="$(cat "$HOME/.sutradhar_project" 2>/dev/null || echo sutradhar-ryuksone)"
RUNTIME_SA="sutradhar-run@${PROJECT_ID}.iam.gserviceaccount.com"
DEPLOY_SA="sutradhar-deploy@${PROJECT_ID}.iam.gserviceaccount.com"
SECRET="gemini-api-key"

gcloud config set project "$PROJECT_ID" >/dev/null
gcloud services enable secretmanager.googleapis.com generativelanguage.googleapis.com >/dev/null
read -r -s -p "Paste your Gemini API key and press Enter (nothing will show): " KEY; echo
[[ "${KEY:0:4}" == "AI""za" && ${#KEY} -ge 30 ]] || { echo "STOPPED: that does not look like a Gemini API key."; exit 1; }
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

----- PASTE THIS BACK TO CLAUDE -----
KEY STORED OK
GEMINI_SECRET=${SECRET}:${VERSION}
----- END -----
EOF
