#!/bin/bash

# Script to set up Secret Manager secrets
# Run this before deploying the application

set -e

PROJECT_ID=${GCP_PROJECT_ID:-"your-project-id"}

if [ "$PROJECT_ID" = "your-project-id" ]; then
    echo "ERROR: Please set GCP_PROJECT_ID environment variable"
    exit 1
fi

echo "===== Setting up Secret Manager Secrets ====="
echo "Project: $PROJECT_ID"
echo ""

# OpenAI API Key
echo "Setting up OpenAI API Key..."
echo -n "Enter your OpenAI API key: "
read -s OPENAI_KEY
echo ""

echo -n "$OPENAI_KEY" | gcloud secrets create openai-api-key \
    --project=$PROJECT_ID \
    --data-file=- || \
    echo -n "$OPENAI_KEY" | gcloud secrets versions add openai-api-key \
    --project=$PROJECT_ID \
    --data-file=-

echo "OpenAI API key saved"

# OAuth Client ID
echo ""
echo "Setting up Google OAuth Client ID..."
echo -n "Enter your OAuth Client ID: "
read OAUTH_CLIENT_ID

echo -n "$OAUTH_CLIENT_ID" | gcloud secrets create oauth-client-id \
    --project=$PROJECT_ID \
    --data-file=- || \
    echo -n "$OAUTH_CLIENT_ID" | gcloud secrets versions add oauth-client-id \
    --project=$PROJECT_ID \
    --data-file=-

echo "OAuth Client ID saved"

# OAuth Client Secret
echo ""
echo "Setting up Google OAuth Client Secret..."
echo -n "Enter your OAuth Client Secret: "
read -s OAUTH_CLIENT_SECRET
echo ""

echo -n "$OAUTH_CLIENT_SECRET" | gcloud secrets create oauth-client-secret \
    --project=$PROJECT_ID \
    --data-file=- || \
    echo -n "$OAUTH_CLIENT_SECRET" | gcloud secrets versions add oauth-client-secret \
    --project=$PROJECT_ID \
    --data-file=-

echo "OAuth Client Secret saved"

# GBP Service Account
echo ""
echo "Setting up Google Business Profile Service Account..."
echo "Enter path to service account JSON file: "
read SERVICE_ACCOUNT_PATH

if [ ! -f "$SERVICE_ACCOUNT_PATH" ]; then
    echo "ERROR: File not found: $SERVICE_ACCOUNT_PATH"
    exit 1
fi

gcloud secrets create gbp-service-account \
    --project=$PROJECT_ID \
    --data-file="$SERVICE_ACCOUNT_PATH" || \
    gcloud secrets versions add gbp-service-account \
    --project=$PROJECT_ID \
    --data-file="$SERVICE_ACCOUNT_PATH"

echo "GBP Service Account saved"

echo ""
echo "===== Secret Setup Complete ====="
echo ""
echo "All secrets have been saved to Secret Manager."
echo "You can now run deploy.sh to deploy the application."
