# Google Business Profile API セットアップガイド

実際のGoogleレビューを自動取得するための設定手順

## 前提条件

- Google Business Profileアカウント（ビジネスオーナー権限）
- GCPプロジェクト
- クレジットカード（GCP課金設定）

---

## Step 1: GCPプロジェクト作成

1. https://console.cloud.google.com/ にアクセス
2. プロジェクトを新規作成（例: `my-review-manager`）
3. 課金アカウントをリンク

---

## Step 2: Google Business Profile APIを有効化

### 2-1. APIを有効化

```bash
# gcloud CLIをインストール済みの場合
gcloud config set project YOUR-PROJECT-ID

gcloud services enable mybusinessbusinessinformation.googleapis.com
gcloud services enable mybusinessaccountmanagement.googleapis.com
```

### 2-2. ブラウザから有効化

1. https://console.cloud.google.com/apis/library
2. 検索: "My Business Business Information API"
3. 「有効にする」をクリック
4. 検索: "My Business Account Management API"
5. 「有効にする」をクリック

---

## Step 3: サービスアカウント作成

### 3-1. サービスアカウント作成

```bash
gcloud iam service-accounts create gbp-review-fetcher \
    --display-name="GBP Review Fetcher" \
    --description="Fetch reviews from Google Business Profile"
```

### 3-2. JSONキーをダウンロード

```bash
gcloud iam service-accounts keys create gbp-service-account.json \
    --iam-account=gbp-review-fetcher@YOUR-PROJECT-ID.iam.gserviceaccount.com
```

このJSONファイルを `/Users/takahirokadoya/Google map review/gbp-service-account.json` に保存

---

## Step 4: サービスアカウントをビジネスに追加

### 4-1. サービスアカウントのメールアドレスを確認

```bash
cat gbp-service-account.json | grep client_email
```

出力例:
```
"client_email": "gbp-review-fetcher@YOUR-PROJECT-ID.iam.gserviceaccount.com",
```

### 4-2. Google Business Profileに追加

1. https://business.google.com/ にアクセス
2. ビジネスを選択
3. 左メニュー「設定」→「ユーザー」
4. 「ユーザーを追加」
5. メールアドレス: `gbp-review-fetcher@YOUR-PROJECT-ID.iam.gserviceaccount.com`
6. 権限: **管理者** または **オーナー**
7. 保存

**重要**: この権限がないとレビューを取得できません

---

## Step 5: ロケーション名を確認

### 5-1. ブラウザで確認

1. https://business.google.com/ にアクセス
2. ビジネスを選択
3. URLを確認:
   ```
   https://business.google.com/locations/12345678901234567890
   ```
   この数字部分が `location_id` です

### 5-2. APIで確認（推奨）

`scripts/find_location.py` を作成:

```python
#!/usr/bin/env python3
from google.oauth2 import service_account
from googleapiclient.discovery import build

credentials = service_account.Credentials.from_service_account_file(
    'gbp-service-account.json',
    scopes=['https://www.googleapis.com/auth/business.manage']
)

service = build('mybusinessaccountmanagement', 'v1', credentials=credentials)

# アカウント一覧取得
accounts = service.accounts().list().execute()

for account in accounts.get('accounts', []):
    account_name = account['name']
    print(f"Account: {account_name}")

    # ロケーション一覧取得
    locations_service = build('mybusinessbusinessinformation', 'v1', credentials=credentials)
    locations = locations_service.accounts().locations().list(parent=account_name).execute()

    for location in locations.get('locations', []):
        print(f"  Location: {location['name']}")
        print(f"    Title: {location.get('title', 'N/A')}")
```

実行:
```bash
python3 scripts/find_location.py
```

出力例:
```
Account: accounts/123456789
  Location: accounts/123456789/locations/987654321
    Title: My Restaurant
```

この `accounts/123456789/locations/987654321` がロケーション名です。

---

## Step 6: レビュー取得テスト

### 6-1. 環境変数設定

```bash
export GBP_LOCATION_NAME='accounts/123456789/locations/987654321'
export GBP_SERVICE_ACCOUNT_PATH='./gbp-service-account.json'
export WORKER_URL='http://127.0.0.1:8081'
```

### 6-2. スクリプト実行

```bash
cd "/Users/takahirokadoya/Google map review"
python3 scripts/fetch_gbp_reviews.py
```

**期待される出力:**
```
============================================================
Google Business Profile Review Fetcher
============================================================

Loading service account from: ./gbp-service-account.json
Fetching reviews for location: accounts/123456789/locations/987654321
✓ Found 10 reviews

Submitting to Worker...

  [1/10] ABC123 (★5): ✓ Draft generated
  [2/10] DEF456 (★4): ✓ Draft generated
  [3/10] GHI789 (★3): ✓ Draft generated
  ...

============================================================
Summary
============================================================
  Total:     10
  Success:   10
  Skipped:   0
  Errors:    0

Done! Check the UI at http://127.0.0.1:8090
```

### 6-3. UIで確認

ブラウザで開く: http://127.0.0.1:8090

実際のGoogleレビューが表示され、下書きが生成されているはずです。

---

## Step 7: 定期実行（自動化）

### 方法1: cronで定期実行（ローカル）

```bash
# crontab編集
crontab -e

# 1時間ごとに実行
0 * * * * cd /Users/takahirokadoya/Google\ map\ review && export GBP_LOCATION_NAME='accounts/123/locations/456' && /usr/local/bin/python3 scripts/fetch_gbp_reviews.py >> logs/fetch.log 2>&1
```

### 方法2: Cloud Schedulerで定期実行（GCP）

```bash
# Cloud Schedulerジョブ作成
gcloud scheduler jobs create http fetch-gbp-reviews \
    --schedule="0 * * * *" \
    --uri="https://worker-xxx.run.app/fetch-reviews" \
    --http-method=POST
```

### 方法3: Pub/Sub自動通知（最も推奨）

**完全自動化**: 新しいレビューが投稿されたら即座に通知

#### 7-1. Pub/Sub Topic作成

```bash
gcloud pubsub topics create gbp-review-events
```

#### 7-2. Google Business Profile Notificationsを設定

1. Google Business Profile APIコンソール
2. https://developers.google.com/my-business/content/notifications
3. Pub/Sub topic: `projects/YOUR-PROJECT-ID/topics/gbp-review-events`
4. 通知タイプ: "NEW_REVIEW" を有効化

#### 7-3. WorkerをCloud Runにデプロイ

```bash
cd worker
gcloud builds submit --tag gcr.io/YOUR-PROJECT-ID/worker
gcloud run deploy worker --image gcr.io/YOUR-PROJECT-ID/worker --region asia-northeast1
```

#### 7-4. Pub/Sub SubscriptionをWorkerに接続

```bash
gcloud pubsub subscriptions create gbp-worker-sub \
    --topic=gbp-review-events \
    --push-endpoint=https://worker-xxx.run.app/pubsub \
    --push-auth-service-account=YOUR-SERVICE-ACCOUNT@YOUR-PROJECT.iam.gserviceaccount.com
```

これで **完全自動化** 完成！新しいレビューが投稿されると自動的に下書きが生成されます。

---

## トラブルシューティング

### エラー: "Permission denied"

→ サービスアカウントがGoogle Business Profileの管理者として追加されているか確認

### エラー: "Location not found"

→ ロケーション名が正しいか確認（`scripts/find_location.py` を実行）

### エラー: "API not enabled"

→ My Business APIが有効化されているか確認
```bash
gcloud services list --enabled | grep mybusiness
```

### レビューが0件

→ 実際にGoogle Business Profileにレビューが投稿されているか確認
→ https://business.google.com/reviews

---

## 次のステップ

1. ローカルでテスト（`fetch_gbp_reviews.py`）
2. 定期実行設定（cron）
3. Cloud Runにデプロイ
4. Pub/Sub自動通知設定（完全自動化）

詳細は [DEPLOYMENT.md](DEPLOYMENT.md) を参照
