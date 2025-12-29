# Google Business Profile Review Management System

Google Business Profileの新着レビューに対する英語返信下書き自動生成・承認システム

**✅ Production-Ready**: 冪等性・増分取得・認証機能を実装済み

## Quick Start

**ローカル開発（5分）**: [QUICKSTART.md](QUICKSTART.md)
**本番デプロイ**: [PRODUCTION_READY.md](PRODUCTION_READY.md)
**詳細セットアップ**: [LOCAL_SETUP.md](LOCAL_SETUP.md)

```bash
# 1. Firebase Emulator起動
firebase emulators:start --only firestore

# 2. サービス起動（別ターミナル）
./scripts/run_local.sh

# 3. ブラウザで http://127.0.0.1:8090 を開く
```

## システム概要

### 主要機能

1. **レビュー受信**: Pub/Sub経由で新着レビューを受信
2. **下書き生成**: RAG（類似例検索）+ GPTで返信下書きを自動生成
3. **管理UI**: レビュー一覧・詳細・編集・承認・却下
4. **✅ 冪等性保証**: PROCESSING ステータスで重複防止（本番対応）
5. **✅ 増分取得**: last_seen_updateTime で差分同期（API制限回避）
6. **✅ 認証**: Pub/Sub push endpoint に JWT 検証（セキュリティ強化）

### 返信生成要件

- **言語**: 英語のみ
- **文字数**: 120-220 words
- **制約**: 絵文字禁止、署名なし
- **トーン**: 丁寧で簡潔、過度に長くしない
- **方式**: テンプレート + 類似例の言い回しを混ぜたハイブリッド（RAG）

## ディレクトリ構成

```
.
├── .env.example          # 環境変数テンプレート
├── QUICKSTART.md         # 5分クイックスタート
├── LOCAL_SETUP.md        # ローカル開発詳細手順
├── DEPLOYMENT.md         # GCP本番デプロイ手順
├── ARCHITECTURE.md       # システムアーキテクチャ
├── shared/               # 共通モジュール
│   ├── models.py         # データモデル
│   ├── firestore.py      # Firestoreクライアント
│   └── reply_generator.py # RAG返信生成
├── worker/               # Pub/Sub subscriber
│   ├── main.py
│   └── requirements.txt
├── api/                  # REST API + UI
│   ├── main.py
│   ├── requirements.txt
│   └── static/
│       └── index.html    # 管理画面
├── data/                 # 学習データ
│   └── review_reply_training_en_clean.csv
└── scripts/
    └── run_local.sh      # ローカル起動スクリプト
```

## 開発環境（ローカル完結）

### 使用技術

- **Python 3.11+**: FastAPI, OpenAI SDK
- **Firestore Emulator**: ローカルDB
- **OpenAI API**: GPT-4o-mini + Embeddings
- **Firebase CLI**: Emulator管理

### データフロー

```
レビューJSON → Worker → RAG検索 → GPT生成 → Firestore保存
                 ↓
              UI一覧表示 → 編集・承認・却下
```

## API エンドポイント

### Worker Service (Port 8081)

- `POST /pubsub` - レビュー受信・下書き生成
- `GET /health` - ヘルスチェック

### API Service (Port 8090)

- `GET /` - 管理UI
- `GET /admin/reviews` - レビュー一覧（フィルタ: status, rating）
- `GET /admin/reviews/{id}` - レビュー詳細
- `POST /admin/reviews/{id}/save-draft` - 下書き保存
- `POST /admin/reviews/{id}/reject` - 却下
- `POST /admin/reviews/{id}/retry` - 再実行

## データモデル

### reviews

```json
{
  "review_id": "unique_id",
  "location_id": "local",
  "rating": 5,
  "review_text": "Great service!",
  "date": "2025-01-15T10:00:00Z",
  "language": "en",
  "raw_json": {...},
  "created_at": "2025-01-15T10:00:00.000Z"
}
```

### reply_drafts

```json
{
  "review_id": "unique_id",
  "draft_text": "Thank you for...",
  "method": "rag_hybrid",
  "retrieved_example_ids": [0, 1, 2],
  "status": "DRAFT",
  "error_message": null,
  "retry_count": 0,
  "created_at": "2025-01-15T10:00:01.000Z",
  "updated_at": "2025-01-15T10:00:01.000Z"
}
```

## 使い方

### 1. テストレビュー投入

```bash
curl -X POST http://127.0.0.1:8081/pubsub \
  -H "Content-Type: application/json" \
  -d '{
    "review_id": "test-001",
    "rating": 5,
    "review_text": "Amazing service! Staff was friendly and food was delicious."
  }'
```

### 2. UIで確認

`http://127.0.0.1:8090` を開く

1. 左側リストで `test-001` をクリック
2. 右側に下書きが表示される
3. 編集可能（word count、絵文字チェック）
4. **Save Draft** / **Reject** / **Retry**

### 3. Firestore確認

`http://localhost:4000/firestore` でデータ確認

## 本番環境デプロイ

GCP Cloud Runへのデプロイ手順: [DEPLOYMENT.md](DEPLOYMENT.md)

### GCP構成

- **Pub/Sub**: `gbp-review-events`
- **Cloud Run**: worker, api
- **Firestore**: 本番DB
- **Secret Manager**: API key管理
- **OAuth**: 管理者認証

## トラブルシューティング

### Firestore接続エラー

```bash
# .env に以下が設定されているか確認
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080
```

### OpenAI APIエラー

```bash
# API key有効性確認
curl https://api.openai.com/v1/models \
  -H "Authorization: Bearer $OPENAI_API_KEY"
```

### CSV読み込みエラー

```bash
# CSVフォーマット確認
head -n 3 data/review_reply_training_en_clean.csv

# 必須列: rating, review_text, reply_text
```

## ライセンス

MIT

## 次のステップ（A-MVP完成後）

1. **Retry強化**: Workerを再呼び出し
2. **Pub/Sub本物形式**: base64対応
3. **GBP API統合**: 実レビュー取得
4. **Embedding永続化**: 起動高速化
5. **本番デプロイ**: Cloud Run
6. **通知機能**: Slack/Email
7. **多言語対応**: 日本語等
8. **分析ダッシュボード**: 統計表示
