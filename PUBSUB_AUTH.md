# Pub/Sub Push Endpoint 認証設定

## 問題

現在の `/pubsub` エンドポイントは **無認証** なので、誰でも外部からレビューを投入できてしまいます。

```python
@app.post("/pubsub")  # 認証なし！
async def pubsub(payload: dict):
    ...
```

これは本番運用では **セキュリティリスク** です。

---

## 解決策：Cloud Run 認証 + Pub/Sub Service Account

### Cloud Run でのベストプラクティス

1. **Cloud Run を「認証が必要」に設定**
   - Cloud Run の設定で「Ingress: Internal and Cloud Load Balancing」
   - または「Require authentication」を有効化

2. **Pub/Sub が Service Account で認証**
   - Pub/Sub Subscription に `iam.serviceAccountUser` 権限を付与
   - push endpoint に認証トークンを自動付与

3. **Worker で認証トークンを検証**
   - `Authorization: Bearer <token>` ヘッダーを検証
   - Google が署名した JWT を検証

---

## 実装手順

### 1. Cloud Run デプロイ時に認証を有効化

```bash
gcloud run deploy worker \
  --image gcr.io/YOUR-PROJECT/worker \
  --platform managed \
  --region asia-northeast1 \
  --ingress internal-and-cloud-load-balancing \
  --no-allow-unauthenticated
```

### 2. Pub/Sub Service Account 作成

```bash
# Service Account 作成
gcloud iam service-accounts create pubsub-invoker \
    --display-name="Pub/Sub Cloud Run Invoker"

# Cloud Run Invoker 権限を付与
gcloud run services add-iam-policy-binding worker \
    --member="serviceAccount:pubsub-invoker@YOUR-PROJECT.iam.gserviceaccount.com" \
    --role="roles/run.invoker" \
    --region=asia-northeast1
```

### 3. Pub/Sub Subscription 作成（認証付き）

```bash
gcloud pubsub subscriptions create gbp-review-sub \
    --topic=gbp-review-events \
    --push-endpoint=https://worker-xxx.run.app/pubsub \
    --push-auth-service-account=pubsub-invoker@YOUR-PROJECT.iam.gserviceaccount.com
```

### 4. Worker で認証トークンを検証

`worker/main.py` に検証ロジックを追加：

```python
from fastapi import FastAPI, HTTPException, Header, Request
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

@app.post("/pubsub")
async def pubsub(
    payload: dict,
    request: Request,
    authorization: str = Header(None)
):
    """
    Pub/Sub push endpoint with authentication
    """
    # 本番環境では認証を必須化
    if os.getenv("ENABLE_PUBSUB_AUTH", "false") == "true":
        if not authorization:
            raise HTTPException(status_code=401, detail="Missing Authorization header")

        try:
            # Bearer トークンを取得
            token = authorization.split("Bearer ")[-1]

            # Google が署名した JWT を検証
            claim = id_token.verify_oauth2_token(
                token,
                google_requests.Request(),
                audience=os.getenv("CLOUD_RUN_SERVICE_URL")
            )

            # Service Account の email を確認
            expected_sa = "pubsub-invoker@YOUR-PROJECT.iam.gserviceaccount.com"
            if claim.get("email") != expected_sa:
                raise HTTPException(status_code=403, detail="Invalid service account")

        except Exception as e:
            logger.error(f"Auth verification failed: {e}")
            raise HTTPException(status_code=401, detail="Invalid token")

    # ... 以下、レビュー処理
```

---

## ローカル開発時

ローカルでは認証をスキップ：

```bash
# .env
ENABLE_PUBSUB_AUTH=false  # ローカルでは無効
```

本番では：

```bash
# 環境変数（Cloud Run）
ENABLE_PUBSUB_AUTH=true
CLOUD_RUN_SERVICE_URL=https://worker-xxx.run.app
```

---

## テスト方法

### 認証なし（ローカル）

```bash
curl -X POST http://127.0.0.1:8081/pubsub \
  -H "Content-Type: application/json" \
  -d '{"review_id": "test", "rating": 5, "review_text": "test"}'
```

### 認証あり（本番）

```bash
# gcloud で認証トークンを取得
TOKEN=$(gcloud auth print-identity-token \
  --audiences=https://worker-xxx.run.app)

# トークン付きでリクエスト
curl -X POST https://worker-xxx.run.app/pubsub \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"review_id": "test", "rating": 5, "review_text": "test"}'
```

---

## まとめ

✅ **ローカル**: 認証なしで開発しやすく
✅ **本番**: Cloud Run 認証で外部からの不正アクセスを防止
✅ **Pub/Sub**: Service Account で自動的に認証トークンを送信

これで本番運用でも安全に動作します。
