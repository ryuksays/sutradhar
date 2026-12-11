#!/usr/bin/env bash
# Sutradhar: one-time Google Cloud setup. Run it in Cloud Shell. It is safe to run again:
# anything that already exists is kept and skipped.
#
# It creates: a project, an image store, a storage bucket (only for sample audio and daily
# counters), two service accounts with the fewest permissions needed, a keyless GitHub
# login (Workload Identity Federation) that only works for ryuksays/sutradhar on main,
# and a budget alert. No keys are created anywhere.
set -euo pipefail

REGION="asia-south1"
GH_REPO="ryuksays/sutradhar"
STATE_FILE="$HOME/.sutradhar_project"
step() { printf '\n\033[1m[%s] %s\033[0m\n' "$1" "$2"; }
die() { printf '\n\033[31mSTOPPED: %s\033[0m\n' "$1" >&2; exit 1; }
# Newly enabled Google services take a minute or two before permissions work. Retry, bounded.
retry() {
  local n
  for n in 1 2 3 4 5 6 7 8; do
    if "$@"; then return 0; fi
    echo "  ...Google is still switching this on. Waiting 20s (try $n of 8)"
    sleep 20
  done
  die "This step kept failing: $*"
}

command -v gcloud >/dev/null || die "gcloud not found. Please run this in Cloud Shell (https://shell.cloud.google.com)."
gcloud auth list --filter=status:ACTIVE --format='value(account)' | grep -q . || die "You are not signed in to gcloud."

# ---- 1. Project (ID remembered so re-runs use the same one) ----
step 1/9 "Project"
if [[ -s "$STATE_FILE" ]]; then
  PROJECT_ID="$(cat "$STATE_FILE")"
else
  PROJECT_ID="${PROJECT_ID:-sutradhar-ryuksone}"
fi
if ! gcloud projects describe "$PROJECT_ID" >/dev/null 2>&1; then
  if ! gcloud projects create "$PROJECT_ID" --name="Sutradhar" >/dev/null 2>&1; then
    PROJECT_ID="sutradhar-ryuksone-$(( RANDOM % 9000 + 1000 ))"
    gcloud projects create "$PROJECT_ID" --name="Sutradhar" || die "Could not create a project."
  fi
fi
echo "$PROJECT_ID" > "$STATE_FILE"
gcloud config set project "$PROJECT_ID" >/dev/null
PROJECT_NUMBER="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')"
echo "Project: $PROJECT_ID ($PROJECT_NUMBER)"

# ---- 2. Billing ----
step 2/9 "Billing"
BILLING_ACCOUNT="$(gcloud billing projects describe "$PROJECT_ID" --format='value(billingAccountName)' | sed 's#billingAccounts/##')"
if [[ -z "$BILLING_ACCOUNT" ]]; then
  mapfile -t ACCOUNTS < <(gcloud billing accounts list --filter=open=true --format='value(name,displayName)')
  [[ ${#ACCOUNTS[@]} -gt 0 ]] || die "No open billing account found. Open https://console.cloud.google.com/billing and check your credits."
  if [[ ${#ACCOUNTS[@]} -eq 1 ]]; then
    CHOICE=1
  else
    echo "Which billing account holds the credits you want to use?"
    for i in "${!ACCOUNTS[@]}"; do printf '  %d) %s\n' "$((i + 1))" "${ACCOUNTS[$i]}"; done
    read -r -p "Type the number and press Enter: " CHOICE
    [[ "$CHOICE" =~ ^[0-9]+$ && "$CHOICE" -ge 1 && "$CHOICE" -le ${#ACCOUNTS[@]} ]] || die "Not a valid choice."
  fi
  BILLING_ACCOUNT="$(echo "${ACCOUNTS[$((CHOICE - 1))]}" | awk '{print $1}' | sed 's#billingAccounts/##')"
  gcloud billing projects link "$PROJECT_ID" --billing-account="$BILLING_ACCOUNT" >/dev/null
fi
echo "Billing account: $BILLING_ACCOUNT"

# ---- 3. APIs ----
step 3/9 "Turning on the services we use (takes about a minute)"
gcloud services enable run.googleapis.com artifactregistry.googleapis.com aiplatform.googleapis.com \
  iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com storage.googleapis.com \
  cloudresourcemanager.googleapis.com billingbudgets.googleapis.com texttospeech.googleapis.com >/dev/null
echo "Done."

# ---- 4. Image store, keeps only recent images ----
step 4/9 "Image store"
if ! gcloud artifacts repositories describe sutradhar --location="$REGION" >/dev/null 2>&1; then
  retry gcloud artifacts repositories create sutradhar --repository-format=docker --location="$REGION" \
    --description="Sutradhar images" --quiet
fi
cat > /tmp/sutradhar-ar-policy.json <<'JSON'
[{"name":"keep-recent","action":{"type":"Keep"},"mostRecentVersions":{"keepCount":5}},
 {"name":"delete-old","action":{"type":"Delete"},"condition":{"olderThan":"604800s"}}]
JSON
gcloud artifacts repositories set-cleanup-policies sutradhar --location="$REGION" \
  --policy=/tmp/sutradhar-ar-policy.json --no-dry-run >/dev/null || echo "(cleanup policy not set; not critical)"
echo "Done."

# ---- 5. Bucket: sample audio + daily counters only. No user content is ever stored. ----
step 5/9 "Storage bucket"
BUCKET="${PROJECT_ID}-data"
if ! gcloud storage buckets describe "gs://$BUCKET" >/dev/null 2>&1; then
  retry gcloud storage buckets create "gs://$BUCKET" --location="$REGION" --uniform-bucket-level-access \
    --public-access-prevention --quiet
fi
cat > /tmp/sutradhar-lifecycle.json <<'JSON'
{"rule":[{"action":{"type":"Delete"},"condition":{"age":30,"matchesPrefix":["budget/"]}},
         {"action":{"type":"Delete"},"condition":{"age":60,"matchesPrefix":["audio/"]}}]}
JSON
gcloud storage buckets update "gs://$BUCKET" --lifecycle-file=/tmp/sutradhar-lifecycle.json >/dev/null
echo "Bucket: $BUCKET"

# ---- 6. Service accounts (least privilege) ----
step 6/9 "Service accounts"
RUNTIME_SA="sutradhar-run@${PROJECT_ID}.iam.gserviceaccount.com"
DEPLOY_SA="sutradhar-deploy@${PROJECT_ID}.iam.gserviceaccount.com"
gcloud iam service-accounts describe "$RUNTIME_SA" >/dev/null 2>&1 || \
  retry gcloud iam service-accounts create sutradhar-run --display-name="Sutradhar server" --quiet
gcloud iam service-accounts describe "$DEPLOY_SA" >/dev/null 2>&1 || \
  retry gcloud iam service-accounts create sutradhar-deploy --display-name="Sutradhar GitHub deployer" --quiet
sleep 10  # new accounts take a moment to become usable
bind() { retry gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$1" --role="$2" \
           --condition=None >/dev/null; }
bind "$RUNTIME_SA" roles/aiplatform.user
bind "$DEPLOY_SA" roles/run.admin
bind "$DEPLOY_SA" roles/artifactregistry.writer
bind "$DEPLOY_SA" roles/aiplatform.user   # for the automated narrator QA
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --member="serviceAccount:$RUNTIME_SA" \
  --role=roles/storage.objectAdmin >/dev/null
gcloud iam service-accounts add-iam-policy-binding "$RUNTIME_SA" --member="serviceAccount:$DEPLOY_SA" \
  --role=roles/iam.serviceAccountUser >/dev/null
echo "Done."

# ---- 7. Keyless GitHub login, only for this repo's main branch ----
step 7/9 "GitHub login without keys"
if ! gcloud iam workload-identity-pools describe github --location=global >/dev/null 2>&1; then
  retry gcloud iam workload-identity-pools create github --location=global --display-name="GitHub" --quiet
fi
if ! gcloud iam workload-identity-pools providers describe sutradhar-repo --location=global \
     --workload-identity-pool=github >/dev/null 2>&1; then
  gcloud iam workload-identity-pools providers create-oidc sutradhar-repo --location=global \
    --workload-identity-pool=github --display-name="ryuksays/sutradhar" \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
    --attribute-condition="assertion.repository=='${GH_REPO}' && assertion.ref=='refs/heads/main'" >/dev/null
fi
gcloud iam service-accounts add-iam-policy-binding "$DEPLOY_SA" --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github/attribute.repository/${GH_REPO}" >/dev/null
WIF_PROVIDER="projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github/providers/sutradhar-repo"
echo "Done."

# ---- 8. Budget alert (on usage BEFORE credits, so it warns even while credits pay) ----
step 8/9 "Budget alert"
BUDGET_STATUS="exists"
if ! gcloud billing budgets list --billing-account="$BILLING_ACCOUNT" --format='value(displayName)' 2>/dev/null | grep -qx "Sutradhar demo"; then
  BUDGET_STATUS="created"
  make_budget() {
    gcloud billing budgets create --billing-account="$BILLING_ACCOUNT" --display-name="Sutradhar demo" \
      --budget-amount="$1" --filter-projects="projects/${PROJECT_ID}" --credit-types-treatment=exclude-all-credits \
      --threshold-rule=percent=0.25 --threshold-rule=percent=0.5 --threshold-rule=percent=0.9 >/dev/null 2>&1
  }
  make_budget 100USD || make_budget 8500INR || BUDGET_STATUS="FAILED (set it by hand later)"
fi
echo "Budget: $BUDGET_STATUS (emails go to the billing account's admins)"

# ---- 9. Result ----
step 9/9 "All set"
cat <<EOF

----- PASTE THIS BACK TO CLAUDE -----
SETUP OK
PROJECT_ID=${PROJECT_ID}
PROJECT_NUMBER=${PROJECT_NUMBER}
REGION=${REGION}
BUCKET=${BUCKET}
RUNTIME_SA=${RUNTIME_SA}
DEPLOY_SA=${DEPLOY_SA}
WIF_PROVIDER=${WIF_PROVIDER}
BUDGET=${BUDGET_STATUS}
----- END -----
EOF
