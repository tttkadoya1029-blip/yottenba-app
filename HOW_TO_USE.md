# 実際の運用方法

## 現在のテスト環境

現在は **ローカル開発環境** で、手動でテストデータを投入しています：

```bash
# テストレビューを手動投入
curl -X POST http://127.0.0.1:8081/pubsub \
  -H "Content-Type: application/json" \
  -d @test_review.json
```

## 実際の運用環境

実際のビジネスでは、Google Business Profileから自動的にレビューを取得する必要があります。

### 方法1: Google Business Profile Notifications API（推奨）

**自動通知** - 新しいレビューが投稿されたら自動的にPub/Subに通知

#### 設定手順

1. **GCPプロジェクト作成**
   - https://console.cloud.google.com/

2. **Google Business Profile APIを有効化**
   ```bash
   gcloud services enable mybusinessbusinessinformation.googleapis.com
   ```

3. **Pub/Sub Topicを作成**
   ```bash
   gcloud pubsub topics create gbp-review-events
   ```

4. **Google Business Profile管理画面で通知設定**
   - https://business.google.com/
   - Settings → Notifications
   - Pub/Sub topic: `projects/YOUR-PROJECT/topics/gbp-review-events`
   - 通知タイプ: "New Review" を有効化

5. **Workerをデプロイ（Cloud Run）**
   ```bash
   cd worker
   gcloud builds submit --tag gcr.io/YOUR-PROJECT/worker
   gcloud run deploy worker --image gcr.io/YOUR-PROJECT/worker
   ```

6. **Pub/Sub SubscriptionをWorkerに接続**
   ```bash
   gcloud pubsub subscriptions create gbp-review-sub \
     --topic=gbp-review-events \
     --push-endpoint=https://worker-xxx.run.app/pubsub
   ```

これで、新しいレビューが投稿されると自動的にWorkerが処理します。

### 方法2: 定期的なポーリング（簡易版）

**定期実行** - cronで定期的にレビューを取得

#### スクリプト作成

`scripts/fetch_reviews.py` を作成:

```python
#!/usr/bin/env python3
import os
import sys
import requests
from google.oauth2 import service_account
from googleapiclient.discovery import build

# 設定
WORKER_URL = "http://127.0.0.1:8081"  # ローカル
# WORKER_URL = "https://worker-xxx.run.app"  # 本番
LOCATION_NAME = "accounts/123/locations/456"  # あなたのビジネスID

# サービスアカウント認証
credentials = service_account.Credentials.from_service_account_file(
    'gbp-service-account.json',
    scopes=['https://www.googleapis.com/auth/business.manage']
)

# GBP APIクライアント
service = build('mybusinessbusinessinformation', 'v1', credentials=credentials)

# レビュー取得
response = service.accounts().locations().reviews().list(
    parent=LOCATION_NAME,
    pageSize=50
).execute()

reviews = response.get('reviews', [])
print(f"Found {len(reviews)} reviews")

# Workerに投入
for review in reviews:
    payload = {
        "review_id": review.get("name").split("/")[-1],
        "location_id": LOCATION_NAME,
        "rating": review.get("starRating", 0),
        "review_text": review.get("comment", ""),
        "date": review.get("createTime", "")
    }

    try:
        resp = requests.post(f"{WORKER_URL}/pubsub", json=payload)
        if resp.json().get("skipped"):
            print(f"  {payload['review_id']}: Already processed")
        else:
            print(f"  {payload['review_id']}: ✓ Draft generated")
    except Exception as e:
        print(f"  Error: {e}")
```

#### cronで定期実行

```bash
# 1時間ごとに実行
0 * * * * cd /path/to/project && python3 scripts/fetch_reviews.py
```

### 方法3: Google Business Profile管理画面から手動取得

現在のシステムでは、Google Business Profile管理画面でレビューを確認し、必要なものだけ手動で投入できます。

#### 手順

1. **レビュー確認**
   - https://business.google.com/reviews

2. **レビュー情報をコピー**
   - 評価（1-5）
   - レビュー本文

3. **test_review.jsonを編集**
   ```json
   {
     "review_id": "実際のレビューID",
     "rating": 5,
     "review_text": "実際のレビュー本文"
   }
   ```

4. **Workerに投入**
   ```bash
   curl -X POST http://127.0.0.1:8081/pubsub \
     -H "Content-Type: application/json" \
     -d @test_review.json
   ```

5. **UIで確認**
   - http://127.0.0.1:8090
   - 下書きを確認・編集・承認

## 現在の使い方（A-MVPテスト）

### 1. サービス起動確認

```bash
# Firestore Emulator（別ターミナル1）
export PATH="/opt/homebrew/opt/openjdk@21/bin:$PATH"
cd "/Users/takahirokadoya/Google map review"
firebase emulators:start --only firestore
```

サービスは既に起動中です：
- ✅ Firestore Emulator: http://127.0.0.1:8080
- ✅ Worker: http://127.0.0.1:8081
- ✅ API: http://127.0.0.1:8090

### 2. テストレビュー投入

```bash
cd "/Users/takahirokadoya/Google map review"

# test_review.jsonを編集（評価とレビュー本文を変更）
nano test_review.json

# 投入
curl -X POST http://127.0.0.1:8081/pubsub \
  -H "Content-Type: application/json" \
  -d @test_review.json
```

### 3. UIで確認

ブラウザで開く：
```
http://127.0.0.1:8090
```

左側のリストでレビューをクリックすると：
- レビュー詳細
- 生成された下書き
- Word count表示
- 編集欄（絵文字検出付き）
- Save Draft / Reject / Retry ボタン

### 4. 複数レビューのテスト

異なる評価のレビューを試す：

```bash
# 評価5のレビュー
echo '{
  "review_id": "test-002",
  "rating": 5,
  "review_text": "Excellent service and very friendly staff. Highly recommend!"
}' | curl -X POST http://127.0.0.1:8081/pubsub -H "Content-Type: application/json" -d @-

# 評価3のレビュー
echo '{
  "review_id": "test-003",
  "rating": 3,
  "review_text": "Decent place but nothing special. Service was okay."
}' | curl -X POST http://127.0.0.1:8081/pubsub -H "Content-Type: application/json" -d @-

# 評価1のレビュー
echo '{
  "review_id": "test-004",
  "rating": 1,
  "review_text": "Terrible experience. Rude staff and horrible service."
}' | curl -X POST http://127.0.0.1:8081/pubsub -H "Content-Type: application/json" -d @-
```

### 5. Firestore Emulator UIで確認

データを直接確認：
```
http://127.0.0.1:4000/firestore
```

- `reviews` コレクション - レビューデータ
- `reply_drafts` コレクション - 下書きデータ

## 次のステップ

### 短期（テスト継続）
1. 様々な評価のレビューで下書き品質を確認
2. UI操作（編集・保存・却下）をテスト
3. Word count・絵文字検出のバリデーションを確認

### 中期（本番準備）
1. OpenAI API課金設定（Embedding + GPT-4o-miniアクセス）
2. Google Business Profile APIサービスアカウント取得
3. 実際のレビューで動作確認

### 長期（本番運用）
1. GCPにデプロイ（Cloud Run）
2. Pub/Sub自動通知設定
3. OAuth認証設定
4. 本番データで運用開始

## よくある質問

### Q: OpenAI APIの課金設定はどうすればいい？

A: https://platform.openai.com/settings/organization/billing
   - クレジットカード登録
   - 使用量上限設定推奨

### Q: Google Business Profileの管理権限がない

A: ビジネスオーナーに以下を依頼：
   1. Google Business Profile管理画面でユーザー追加
   2. サービスアカウントメールアドレスを「管理者」として追加

### Q: ローカルとCloud Runの違いは？

A:
- **ローカル**: 開発・テスト用、手動でレビュー投入
- **Cloud Run**: 本番用、自動でレビュー通知受信

### Q: 学習データ（CSV）はどうやって増やす？

A: `data/review_reply_training_en_clean.csv` に行を追加
   - 列: `rating`, `review_text`, `reply_text`
   - Workerを再起動すると自動的に読み込まれる
