#!/bin/bash

# Google Business Profile Review Management System - Deployment Script
# This script deploys the complete system to GCP

set -e

# Configuration
PROJECT_ID=${GCP_PROJECT_ID:-"your-project-id"}
REGION=${GCP_REGION:-"asia-northeast1"}

echo "===== GBP Review Management System Deployment ====="
echo "Project ID: $PROJECT_ID"
echo "Region: $REGION"
echo ""

# Check if PROJECT_ID is set
if [ "$PROJECT_ID" = "your-project-id" ]; then
    echo "ERROR: Please set GCP_PROJECT_ID environment variable"
    echo "Example: export GCP_PROJECT_ID=my-project-123"
    exit 1
fi

# Set project
echo "Setting GCP project..."
gcloud config set project $PROJECT_ID

# Enable required APIs
echo ""
echo "Enabling required APIs..."
gcloud services enable \
    run.googleapis.com \
    pubsub.googleapis.com \
    firestore.googleapis.com \
    secretmanager.googleapis.com \
    mybusinessbusinessinformation.googleapis.com \
    cloudbuild.googleapis.com

# Create Firestore database
echo ""
echo "Creating Firestore database..."
gcloud firestore databases create --region=$REGION || echo "Firestore database already exists"

# Create Pub/Sub topic
echo ""
echo "Creating Pub/Sub topic..."
gcloud pubsub topics create gbp-review-events || echo "Topic already exists"

# Create service account for Pub/Sub invoker
echo ""
echo "Creating service account for Pub/Sub..."
gcloud iam service-accounts create pubsub-invoker \
    --display-name="Pub/Sub Cloud Run Invoker" || echo "Service account already exists"

# Deploy Worker
echo ""
echo "===== Deploying Worker Service ====="
cd "$(dirname "$0")/.."

echo "Building worker image..."
gcloud builds submit --tag gcr.io/$PROJECT_ID/worker worker/

echo "Deploying worker to Cloud Run..."
gcloud run deploy worker \
    --image gcr.io/$PROJECT_ID/worker \
    --region=$REGION \
    --platform=managed \
    --no-allow-unauthenticated \
    --memory=512Mi \
    --timeout=300 \
    --set-secrets=OPENAI_API_KEY=openai-api-key:latest,GBP_SERVICE_ACCOUNT=gbp-service-account:latest

# Get worker URL
WORKER_URL=$(gcloud run services describe worker --region=$REGION --format='value(status.url)')
echo "Worker deployed at: $WORKER_URL"

# Grant Pub/Sub invoker permission
echo ""
echo "Granting Pub/Sub permission to invoke worker..."
gcloud run services add-iam-policy-binding worker \
    --region=$REGION \
    --member="serviceAccount:pubsub-invoker@$PROJECT_ID.iam.gserviceaccount.com" \
    --role="roles/run.invoker"

# Create Pub/Sub subscription with push to worker
echo ""
echo "Creating Pub/Sub subscription..."
gcloud pubsub subscriptions create gbp-review-worker-sub \
    --topic=gbp-review-events \
    --push-endpoint="$WORKER_URL/pubsub" \
    --push-auth-service-account="pubsub-invoker@$PROJECT_ID.iam.gserviceaccount.com" \
    --ack-deadline=300 || echo "Subscription already exists"

# Deploy API
echo ""
echo "===== Deploying API Service ====="

echo "Building API image..."
gcloud builds submit --tag gcr.io/$PROJECT_ID/api api/

echo "Deploying API to Cloud Run..."
gcloud run deploy api \
    --image gcr.io/$PROJECT_ID/api \
    --region=$REGION \
    --platform=managed \
    --allow-unauthenticated \
    --memory=512Mi \
    --timeout=60 \
    --set-secrets=OAUTH_CLIENT_ID=oauth-client-id:latest,OAUTH_CLIENT_SECRET=oauth-client-secret:latest,GBP_SERVICE_ACCOUNT=gbp-service-account:latest \
    --set-env-vars="SESSION_SECRET=$(openssl rand -base64 32)"

# Get API URL
API_URL=$(gcloud run services describe api --region=$REGION --format='value(status.url)')
echo "API deployed at: $API_URL"

echo ""
echo "===== Deployment Complete ====="
echo ""
echo "Next Steps:"
echo "1. Set up secrets in Secret Manager:"
echo "   - openai-api-key: Your OpenAI API key"
echo "   - oauth-client-id: Google OAuth client ID"
echo "   - oauth-client-secret: Google OAuth client secret"
echo "   - gbp-service-account: Service account JSON for GBP API"
echo ""
echo "2. Configure OAuth consent screen and add redirect URI:"
echo "   $API_URL/auth/callback"
echo ""
echo "3. Configure Google Business Profile Notifications API to publish to:"
echo "   Topic: projects/$PROJECT_ID/topics/gbp-review-events"
echo ""
echo "4. Access admin UI at:"
echo "   $API_URL"
echo ""
echo "5. Set ADMIN_EMAILS environment variable for API service:"
echo "   gcloud run services update api --region=$REGION --set-env-vars=ADMIN_EMAILS=admin@example.com"
echo ""
