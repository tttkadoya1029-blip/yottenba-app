# Local Development Setup Guide

ローカル完結型MVP - Firestore Emulatorで今日中に動かす

## 前提条件

- Python 3.11+
- Node.js & npm (Firebase CLI用)
- OpenAI API key

## セットアップ手順

### 1. Firebase CLI インストール

```bash
npm install -g firebase-tools
firebase --version
```

### 2. Firestore Emulator 初期化

```bash
firebase init emulators
```

対話形式で以下を選択:
- Firestore Emulator を選択
- ポート: `8080` (デフォルト)
- UI有効化: Yes (推奨)

### 3. Python仮想環境作成

```bash
python -m venv .venv
source .venv/bin/activate  # Mac/Linux
# または
.venv\Scripts\activate  # Windows
```

### 4. 依存パッケージインストール

```bash
pip install -U pip
pip install -r worker/requirements.txt -r api/requirements.txt
```

### 5. 環境変数設定

`.env.example` を `.env` にコピーして編集:

```bash
cp .env.example .env
```

`.env` の内容:

```bash
# OpenAI API Key (必須)
OPENAI_API_KEY=sk-your-actual-key-here

# Firestore Emulator (ローカル開発)
FIRESTORE_EMULATOR_HOST=127.0.0.1:8080
GCP_PROJECT_ID=local-emulator

# 学習用CSV (RAG)
TRAINING_CSV_PATH=./data/review_reply_training_en_clean.csv

# ローカルサービスURL
WORKER_URL=http://127.0.0.1:8081
API_URL=http://127.0.0.1:8090
```

### 6. 学習データCSV準備

`data/review_reply_training_en_clean.csv` を配置してください。

**必須列**:
- `rating` (1-5)
- `review_text` (レビュー本文)
- `reply_text` (返信例)

サンプルCSV:

```csv
rating,review_text,reply_text
5,"Great service and friendly staff. Highly recommend!","Thank you so much for your wonderful feedback! We are delighted to hear that you had a positive experience with our team. Our staff works hard to provide friendly and excellent service to all our customers. Your recommendation means a lot to us and motivates us to continue delivering the best experience possible. We look forward to welcoming you back soon!"
4,"Good food but parking was difficult.","Thank you for taking the time to share your experience with us. We are pleased to hear that you enjoyed our food. We appreciate your feedback regarding parking, and we understand this can sometimes be challenging. We are actively looking into ways to improve this aspect for our guests. We hope to see you again soon!"
2,"Service was slow and food was cold.","We sincerely apologize for the disappointing experience you had during your visit. Slow service and cold food are not up to our standards, and we take your concerns very seriously. We would appreciate the opportunity to make this right and discuss what happened. Please contact us directly so we can address these issues and ensure a much better experience on your next visit. Thank you for bringing this to our attention."
```

## 起動手順

### 端末1: Firestore Emulator

```bash
firebase emulators:start --only firestore
```

Emulator UI: `http://localhost:4000`

### 端末2: Worker + API サービス

```bash
./scripts/run_local.sh
```

これで以下が起動します:
- Worker: `http://127.0.0.1:8081`
- API/UI: `http://127.0.0.1:8090`

## 動作確認

### 1. Health Check

```bash
# Worker
curl http://127.0.0.1:8081/health

# API
curl http://127.0.0.1:8090/health
```

### 2. テストレビュー投入

```bash
curl -X POST http://127.0.0.1:8081/pubsub \
  -H "Content-Type: application/json" \
  -d '{
    "review_id": "test-001",
    "location_id": "local-test",
    "rating": 5,
    "review_text": "Amazing experience! The staff was incredibly friendly and helpful. The service was quick and efficient. I would definitely recommend this place to all my friends and family. Will be coming back soon for sure!"
  }'
```

成功すると:

```json
{
  "ok": true,
  "review_id": "test-001",
  "retrieved_example_ids": [0, 1, 2],
  "draft_preview": "Thank you so much for your wonderful feedback! We are delighted to hear that you had such..."
}
```

### 3. UI確認

ブラウザで `http://127.0.0.1:8090` を開く

- 左側: レビュー一覧
- 右側: 詳細 + 下書き編集

操作:
1. `test-001` をクリック
2. 下書きが表示される
3. テキスト編集可能
4. **Save Draft** - 下書き保存
5. **Reject** - 却下
6. **Retry** - 失敗時の再実行

### 4. Firestore Emulator UI確認

`http://localhost:4000/firestore` で以下を確認:

- `reviews` コレクション: レビューデータ
- `reply_drafts` コレクション: 下書きデータ

## トラブルシューティング

### エラー: "FIRESTORE_EMULATOR_HOST not set"

→ `.env` ファイルに `FIRESTORE_EMULATOR_HOST=127.0.0.1:8080` が設定されているか確認

### エラー: "OPENAI_API_KEY is required"

→ `.env` に有効なOpenAI API keyを設定

### エラー: "Training CSV not found"

→ `data/review_reply_training_en_clean.csv` が存在するか確認

### Worker起動時: "Failed to load training data"

→ CSVの列名が `rating`, `review_text`, `reply_text` になっているか確認

### Embedding API エラー

→ OpenAI API keyが有効か確認
→ API使用量制限に達していないか確認

### ポート競合エラー

```bash
# 使用中のポート確認
lsof -i :8080  # Firestore
lsof -i :8081  # Worker
lsof -i :8090  # API

# プロセスを停止
kill -9 <PID>
```

## 次のステップ（A-MVP完成後）

1. **再生成機能強化**: Retryボタンでworkerを再呼び出し
2. **Pub/Sub本物形式**: base64エンコード対応
3. **GBP API統合**: 実際のレビュー取得
4. **Embedding永続化**: Firestoreに保存して起動高速化
5. **本番デプロイ**: Cloud Runへ

## 開発Tips

### ホットリロード

`scripts/run_local.sh` は `--reload` オプション付きで起動するため、コード変更時に自動再起動します。

### ログ確認

Worker/APIのログはターミナルに直接出力されます。

### データリセット

Firestore Emulatorのデータをリセット:

```bash
# Emulator停止後、再起動すると自動的にクリアされる
# または firebase.json で persistence 無効化
```

### 複数レビュー投入

```bash
for i in {1..5}; do
  curl -X POST http://127.0.0.1:8081/pubsub \
    -H "Content-Type: application/json" \
    -d "{
      \"review_id\": \"test-00$i\",
      \"rating\": $((RANDOM % 5 + 1)),
      \"review_text\": \"Test review number $i\"
    }"
  sleep 1
done
```

## プロジェクト構成

```
.
├── .env                    # 環境変数（Git管理外）
├── .env.example            # 環境変数テンプレート
├── data/
│   └── review_reply_training_en_clean.csv  # 学習データ
├── shared/
│   ├── models.py           # データモデル
│   ├── firestore.py        # Firestoreクライアント
│   └── reply_generator.py  # RAG返信生成
├── worker/
│   ├── main.py             # Pub/Sub subscriber
│   └── requirements.txt
├── api/
│   ├── main.py             # REST API
│   ├── requirements.txt
│   └── static/
│       └── index.html      # 管理UI
└── scripts/
    └── run_local.sh        # ローカル起動スクリプト
```

## 要件確認チェックリスト

- [x] Firestore Emulator でローカル完結
- [x] OpenAI APIで返信下書き生成
- [x] RAG: CSVから類似例を検索
- [x] 120-220 words
- [x] 絵文字禁止バリデーション
- [x] UIで一覧・詳細・編集・却下・リトライ
- [x] Word count表示
- [x] ステータス管理（DRAFT/REJECTED/FAILED）

## サポート

問題が発生した場合:

1. ログを確認（worker/apiの出力）
2. Firestore Emulator UIでデータ確認
3. `.env` 設定確認
4. CSVフォーマット確認
