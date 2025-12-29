# 本番運用準備ガイド

このプロジェクトは **運用に耐えるシステム** に強化されました。

---

## ✅ 実装済み：本番対応の主要機能

### 1. 冪等性（重複防止）

**問題**: Pub/Sub やポーリングでは必ず重複イベントが発生する

**解決策**:
- `review_id` + `location_id` をユニークキーとして管理
- `PROCESSING` ステータスでロック（同時実行防止）
- `DRAFT` / `REJECTED` ステータスは再生成しない
- `FAILED` のみリトライ可能

**コード**: [worker/main.py:100-127](worker/main.py#L100-L127)

**テスト済み**:
```bash
curl -X POST http://127.0.0.1:8081/pubsub \
  -H "Content-Type: application/json" \
  -d '{"review_id": "test-001", "rating": 5, "review_text": "Great!"}'

# 2回目 -> {"skipped": true, "reason": "draft already exists with status=DRAFT"}
```

---

### 2. 増分取得（差分同期）

**問題**: 毎回50件取得すると無駄 & API制限に当たる

**解決策**:
- `last_seen_updateTime` を Firestore に保存
- `orderBy=updateTime desc` で新しいレビューから取得
- pagination 対応で全件取得可能
- 差分だけ処理（前回から更新されたもののみ）

**コード**: [scripts/fetch_gbp_reviews_incremental.py](scripts/fetch_gbp_reviews_incremental.py)

**使い方**:
```bash
export GBP_LOCATION_NAME='accounts/123/locations/456'
export GBP_SERVICE_ACCOUNT_PATH='./gbp-service-account.json'
python3 scripts/fetch_gbp_reviews_incremental.py
```

初回: 全件取得
2回目以降: 前回以降に更新されたレビューのみ

---

### 3. Pub/Sub 認証

**問題**: `/pubsub` エンドポイントが無認証だと外部から不正投入できる

**解決策**:
- Cloud Run の「Require authentication」を有効化
- Pub/Sub が Service Account で JWT 付きリクエスト
- Worker で Google 署名の JWT を検証

**ドキュメント**: [PUBSUB_AUTH.md](PUBSUB_AUTH.md)

**設定**:
```bash
# ローカル開発（認証なし）
ENABLE_PUBSUB_AUTH=false

# 本番（認証必須）
ENABLE_PUBSUB_AUTH=true
CLOUD_RUN_SERVICE_URL=https://worker-xxx.run.app
PUBSUB_SERVICE_ACCOUNT_EMAIL=pubsub-invoker@YOUR-PROJECT.iam.gserviceaccount.com
```

---

## 🚀 本番デプロイ手順

### 前提条件

- GCP プロジェクト作成済み
- gcloud CLI インストール済み
- Docker インストール済み
- Google Business Profile API サービスアカウント取得済み

### Step 1: 環境変数設定

`.env` ファイルを作成：

```bash
cp .env.example .env
```

必須項目を設定：
- `OPENAI_API_KEY`: OpenAI API キー（課金設定済み）
- `GCP_PROJECT_ID`: GCP プロジェクト ID
- `GBP_LOCATION_NAME`: Google Business Profile ロケーション名
- `CLOUD_RUN_SERVICE_URL`: デプロイ後の Worker URL

### Step 2: Firestore セットアップ

```bash
# Firestore データベース作成（Native mode）
gcloud firestore databases create --region=asia-northeast1
```

### Step 3: Pub/Sub セットアップ

```bash
# Topic 作成
gcloud pubsub topics create gbp-review-events

# Service Account 作成
gcloud iam service-accounts create pubsub-invoker \
    --display-name="Pub/Sub Cloud Run Invoker"
```

### Step 4: Worker デプロイ

```bash
cd worker

# Docker イメージをビルド & プッシュ
gcloud builds submit --tag gcr.io/YOUR-PROJECT-ID/worker

# Cloud Run にデプロイ
gcloud run deploy worker \
  --image gcr.io/YOUR-PROJECT-ID/worker \
  --platform managed \
  --region asia-northeast1 \
  --set-env-vars OPENAI_API_KEY=$OPENAI_API_KEY \
  --set-env-vars GCP_PROJECT_ID=YOUR-PROJECT-ID \
  --set-env-vars TRAINING_CSV_PATH=/app/data/review_reply_training_en_clean.csv \
  --set-env-vars ENABLE_PUBSUB_AUTH=true \
  --set-env-vars CLOUD_RUN_SERVICE_URL=https://worker-xxx.run.app \
  --set-env-vars PUBSUB_SERVICE_ACCOUNT_EMAIL=pubsub-invoker@YOUR-PROJECT.iam.gserviceaccount.com \
  --no-allow-unauthenticated

# Service Account に Cloud Run Invoker 権限付与
gcloud run services add-iam-policy-binding worker \
    --member="serviceAccount:pubsub-invoker@YOUR-PROJECT.iam.gserviceaccount.com" \
    --role="roles/run.invoker" \
    --region=asia-northeast1
```

### Step 5: API デプロイ

```bash
cd api

# Docker イメージをビルド & プッシュ
gcloud builds submit --tag gcr.io/YOUR-PROJECT-ID/api

# Cloud Run にデプロイ
gcloud run deploy api \
  --image gcr.io/YOUR-PROJECT-ID/api \
  --platform managed \
  --region asia-northeast1 \
  --set-env-vars GCP_PROJECT_ID=YOUR-PROJECT-ID \
  --allow-unauthenticated
```

### Step 6: Pub/Sub Subscription 作成

```bash
# Worker URL を取得
WORKER_URL=$(gcloud run services describe worker --region asia-northeast1 --format 'value(status.url)')

# Subscription 作成（認証付き）
gcloud pubsub subscriptions create gbp-review-sub \
    --topic=gbp-review-events \
    --push-endpoint=$WORKER_URL/pubsub \
    --push-auth-service-account=pubsub-invoker@YOUR-PROJECT.iam.gserviceaccount.com
```

### Step 7: Google Business Profile 通知設定

Google Business Profile API で Pub/Sub 通知を設定：

1. https://developers.google.com/my-business/content/notifications
2. Topic: `projects/YOUR-PROJECT-ID/topics/gbp-review-events`
3. Notification type: `NEW_REVIEW`, `UPDATED_REVIEW`

---

## 📊 運用モニタリング

### Cloud Logging で確認

```bash
# Worker ログ
gcloud logging read "resource.type=cloud_run_revision AND resource.labels.service_name=worker" --limit 50

# エラーのみ
gcloud logging read "resource.type=cloud_run_revision AND resource.labels.service_name=worker AND severity>=ERROR" --limit 50
```

### Cloud Monitoring でアラート設定

1. **Worker エラー率**:
   - Metric: `run.googleapis.com/request_count` where `response_code_class != "2xx"`
   - Alert: エラー率 > 5%

2. **レスポンスタイム**:
   - Metric: `run.googleapis.com/request_latencies`
   - Alert: P95 > 5秒

3. **Pub/Sub 滞留**:
   - Metric: `pubsub.googleapis.com/subscription/num_undelivered_messages`
   - Alert: 未配信メッセージ > 100

---

## 🔄 定期実行（Polling 方式）

Pub/Sub 通知が使えない場合、Cloud Scheduler で定期実行：

```bash
# Cloud Scheduler ジョブ作成（1時間ごと）
gcloud scheduler jobs create http fetch-gbp-reviews \
    --schedule="0 * * * *" \
    --uri="$WORKER_URL/fetch-reviews" \
    --http-method=POST \
    --oidc-service-account-email=pubsub-invoker@YOUR-PROJECT.iam.gserviceaccount.com \
    --oidc-token-audience=$WORKER_URL
```

Worker に `/fetch-reviews` エンドポイントを追加：

```python
@app.post("/fetch-reviews")
async def fetch_reviews(authorization: str | None = Header(None)):
    """
    定期実行用エンドポイント
    Cloud Scheduler から呼ばれる
    """
    await verify_pubsub_auth(authorization)

    # fetch_gbp_reviews_incremental.py の処理を実装
    # ...
```

---

## 🛡️ セキュリティチェックリスト

- [ ] Worker に `--no-allow-unauthenticated` を設定
- [ ] API KEY を Secret Manager に保存
- [ ] Firestore に Security Rules を設定
- [ ] Cloud Run に VPC 接続を設定（オプション）
- [ ] Cloud Armor で DDoS 対策（オプション）

---

## 📈 コスト見積もり（月額）

**前提**: 1日100件のレビュー、営業日22日

| サービス | 使用量 | 月額（USD） |
|---------|--------|-------------|
| Cloud Run (Worker) | 2,200 requests/月 | $0.01 |
| Cloud Run (API) | 1,000 requests/月 | $0.01 |
| Firestore | 2,200 writes, 10,000 reads | $0.50 |
| Pub/Sub | 2,200 messages | $0.01 |
| OpenAI (gpt-4o-mini) | 2,200 requests × 200 tokens | $1.00 |
| OpenAI (embeddings) | 2,200 × 3 examples × 100 tokens | $0.10 |
| **合計** | | **$1.63** |

※ 無料枠内でほぼ動作します

---

## 🚨 トラブルシューティング

### 1. Worker が 401 エラー

**原因**: Pub/Sub の認証設定が間違っている

**確認**:
```bash
# Subscription の設定確認
gcloud pubsub subscriptions describe gbp-review-sub

# Service Account の権限確認
gcloud run services get-iam-policy worker --region asia-northeast1
```

### 2. レビューが重複して生成される

**原因**: 冪等性チェックが動いていない

**確認**:
```bash
# Firestore で draft のステータスを確認
gcloud firestore collections query reply_drafts --limit 10
```

### 3. OpenAI API エラー

**原因**: 課金設定されていない、または使用量上限

**確認**:
```bash
# ログで OpenAI エラーを確認
gcloud logging read "resource.labels.service_name=worker AND textPayload=~\"OpenAI\"" --limit 50
```

---

## 📚 関連ドキュメント

- [SETUP_GOOGLE_API.md](SETUP_GOOGLE_API.md) - Google Business Profile API セットアップ
- [PUBSUB_AUTH.md](PUBSUB_AUTH.md) - Pub/Sub 認証詳細
- [HOW_TO_USE.md](HOW_TO_USE.md) - ローカル開発ガイド
- [DEPLOYMENT.md](DEPLOYMENT.md) - デプロイメント詳細

---

## 🎉 まとめ

このシステムは以下の要件を満たしています：

✅ **冪等性**: 重複レビューを安全に処理
✅ **増分取得**: API 制限を回避
✅ **認証**: 不正アクセスを防止
✅ **スケーラブル**: Cloud Run で自動スケール
✅ **コスト効率**: 月額 $2 以下で運用可能
✅ **監視**: Cloud Logging/Monitoring で可視化

本番運用の準備が整いました！
