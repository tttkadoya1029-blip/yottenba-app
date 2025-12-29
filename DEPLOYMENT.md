# Deployment Guide

## 前提条件

1. GCPプロジェクト作成済み
2. gcloud CLIインストール済み
3. 課金アカウント有効
4. 以下の認証情報を準備:
   - OpenAI API key
   - Google OAuth 2.0 credentials (Client ID & Secret)
   - Google Business Profile API用サービスアカウント

## デプロイ手順

### Step 1: 環境変数設定

```bash
export GCP_PROJECT_ID=your-project-id
export GCP_REGION=asia-northeast1
```

### Step 2: OAuth認証情報の作成

1. [Google Cloud Console](https://console.cloud.google.com/) > APIs & Services > Credentials
2. "Create Credentials" > "OAuth 2.0 Client ID"
3. Application type: "Web application"
4. Authorized redirect URIs: `https://YOUR-API-URL.run.app/auth/callback` (後で追加可能)
5. Client IDとClient Secretを保存

### Step 3: Business Profile API用サービスアカウント作成

```bash
# サービスアカウント作成
gcloud iam service-accounts create gbp-api-access \
    --display-name="GBP API Access"

# JSONキーをダウンロード
gcloud iam service-accounts keys create gbp-service-account.json \
    --iam-account=gbp-api-access@$GCP_PROJECT_ID.iam.gserviceaccount.com
```

**重要**: このサービスアカウントをGoogle Business Profileのロケーション管理者に追加してください。

### Step 4: Secret Manager設定

```bash
cd setup
chmod +x secrets-setup.sh
./secrets-setup.sh
```

対話的に以下を入力:
- OpenAI API key
- OAuth Client ID
- OAuth Client Secret
- GBP Service Account JSON ファイルパス

### Step 5: アプリケーションデプロイ

```bash
chmod +x deploy.sh
./deploy.sh
```

デプロイ完了後、以下の情報が表示されます:
- Worker URL
- API URL

### Step 6: OAuth リダイレクトURI設定

1. Google Cloud Console > APIs & Services > Credentials
2. 作成したOAuth 2.0 Client IDを編集
3. Authorized redirect URIs に追加: `https://YOUR-API-URL.run.app/auth/callback`

### Step 7: 管理者メール設定

```bash
gcloud run services update api \
    --region=$GCP_REGION \
    --set-env-vars="ADMIN_EMAILS=admin1@example.com,admin2@example.com"
```

### Step 8: Google Business Profile Notifications API設定

1. [Google Business Profile API Console](https://developers.google.com/my-business/content/notifications)
2. Notifications設定で以下のPub/Sub topicを指定:
   ```
   projects/YOUR-PROJECT-ID/topics/gbp-review-events
   ```
3. 通知タイプで "New Review" を有効化

## 動作確認

### 1. Health Check

```bash
# Worker
curl https://worker-xxx.run.app/health

# API
curl https://api-xxx.run.app/health
```

### 2. テストレビューイベント送信

```bash
# Pub/Subにテストメッセージ送信
gcloud pubsub topics publish gbp-review-events \
    --message='{"review": {"reviewId": "test123", "locationId": "accounts/123/locations/456", "starRating": 5, "comment": "Great service!", "createTime": "2025-01-15T10:00:00Z"}}'
```

### 3. Firestore確認

```bash
# Firebase Consoleでデータ確認
open "https://console.firebase.google.com/project/$GCP_PROJECT_ID/firestore"
```

- `reviews` コレクション: レビューデータ
- `reply_drafts` コレクション: 下書き
- `reply_posts` コレクション: 投稿記録
- `audit_log` コレクション: 監査ログ

### 4. UI確認

ブラウザで `https://api-xxx.run.app` にアクセス

## トラブルシューティング

### Worker がPub/Subメッセージを受信できない

```bash
# Pub/Sub subscription確認
gcloud pubsub subscriptions describe gbp-review-worker-sub

# IAM権限確認
gcloud run services get-iam-policy worker --region=$GCP_REGION
```

### OpenAI APIエラー

```bash
# Secret確認
gcloud secrets versions access latest --secret=openai-api-key

# Worker logs確認
gcloud run services logs read worker --region=$GCP_REGION --limit=50
```

### GBP API認証エラー

1. サービスアカウントがBusiness Profileの管理者として追加されているか確認
2. API有効化確認: `gcloud services list --enabled | grep mybusiness`
3. Logs確認:
```bash
gcloud run services logs read worker --region=$GCP_REGION --limit=50
```

### OAuth認証できない

1. Redirect URIが正しく設定されているか確認
2. OAuth consent screenが公開されているか確認
3. ADMIN_EMAILS環境変数が設定されているか確認

## ログ確認

```bash
# Worker logs
gcloud run services logs read worker --region=$GCP_REGION --limit=100

# API logs
gcloud run services logs read api --region=$GCP_REGION --limit=100

# Pub/Sub logs
gcloud logging read "resource.type=pubsub_subscription AND resource.labels.subscription_id=gbp-review-worker-sub" --limit=50
```

## 更新デプロイ

コード変更後、再デプロイ:

```bash
# Worker のみ更新
cd worker
gcloud builds submit --tag gcr.io/$GCP_PROJECT_ID/worker
gcloud run deploy worker --image gcr.io/$GCP_PROJECT_ID/worker --region=$GCP_REGION

# API のみ更新
cd api
gcloud builds submit --tag gcr.io/$GCP_PROJECT_ID/api
gcloud run deploy api --image gcr.io/$GCP_PROJECT_ID/api --region=$GCP_REGION
```

## コスト最適化

### 推奨設定

```bash
# Worker: 最小インスタンス0、最大1（低トラフィック時）
gcloud run services update worker \
    --region=$GCP_REGION \
    --min-instances=0 \
    --max-instances=3

# API: 最小インスタンス0、最大5
gcloud run services update api \
    --region=$GCP_REGION \
    --min-instances=0 \
    --max-instances=5
```

### 想定月額コスト（目安）

- Cloud Run: レビュー数・UIアクセス次第（月100レビュー想定で約$5-10）
- Firestore: 読み書き・ストレージ次第（月100レビュー想定で約$1-5）
- Pub/Sub: メッセージ数次第（月100レビュー想定で約$0.5）
- OpenAI API: 使用量次第（月100レビュー想定で約$2-5）
- 合計想定: 月$10-25程度（トラフィック少量の場合）

## セキュリティ推奨事項

1. **Firestore Rules設定**
```javascript
rules_version = '2';
service cloud.firestore {
  match /databases/{database}/documents {
    match /{document=**} {
      allow read, write: if request.auth != null;
    }
  }
}
```

2. **Cloud Run最小権限サービスアカウント**
```bash
gcloud iam service-accounts create cloud-run-worker
gcloud projects add-iam-policy-binding $GCP_PROJECT_ID \
    --member="serviceAccount:cloud-run-worker@$GCP_PROJECT_ID.iam.gserviceaccount.com" \
    --role="roles/datastore.user"
```

3. **Secret Manager アクセス制限**
```bash
gcloud secrets add-iam-policy-binding openai-api-key \
    --member="serviceAccount:cloud-run-worker@$GCP_PROJECT_ID.iam.gserviceaccount.com" \
    --role="roles/secretmanager.secretAccessor"
```

## バックアップ

Firestoreデータのエクスポート:

```bash
gcloud firestore export gs://$GCP_PROJECT_ID-firestore-backup
```

## 削除

全リソース削除:

```bash
# Cloud Run services
gcloud run services delete worker --region=$GCP_REGION --quiet
gcloud run services delete api --region=$GCP_REGION --quiet

# Pub/Sub
gcloud pubsub subscriptions delete gbp-review-worker-sub --quiet
gcloud pubsub topics delete gbp-review-events --quiet

# Secrets
gcloud secrets delete openai-api-key --quiet
gcloud secrets delete oauth-client-id --quiet
gcloud secrets delete oauth-client-secret --quiet
gcloud secrets delete gbp-service-account --quiet

# Container images
gcloud container images delete gcr.io/$GCP_PROJECT_ID/worker --quiet
gcloud container images delete gcr.io/$GCP_PROJECT_ID/api --quiet
```
