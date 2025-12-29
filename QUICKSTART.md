# Quick Start - 5分で起動

## 前提条件

- Python 3.11+
- Node.js & npm
- OpenAI API key

## 最速セットアップ

### 1. Firebase CLI & Emulator

```bash
npm install -g firebase-tools
firebase init emulators
# Firestore を選択、ポート 8080
```

### 2. Python環境

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r worker/requirements.txt -r api/requirements.txt
```

### 3. 環境変数

```bash
cp .env.example .env
# .env を編集して OPENAI_API_KEY を設定
```

### 4. 起動

**端末1: Firestore Emulator**

```bash
firebase emulators:start --only firestore
```

**端末2: サービス起動**

```bash
./scripts/run_local.sh
```

### 5. テスト

**端末3: レビュー投入**

```bash
curl -X POST http://127.0.0.1:8081/pubsub \
  -H "Content-Type: application/json" \
  -d '{
    "review_id": "test-001",
    "rating": 5,
    "review_text": "Amazing experience! The staff was incredibly friendly and helpful. The service was quick and efficient. I would definitely recommend this place to all my friends and family. Will be coming back soon for sure!"
  }'
```

**ブラウザ: UI確認**

`http://127.0.0.1:8090` を開く

### 完了！

左側のリストに `test-001` が表示されます。
クリックすると下書きが表示され、編集・保存・却下が可能です。

## トラブルシューティング

**Firestore接続エラー**
→ `.env` に `FIRESTORE_EMULATOR_HOST=127.0.0.1:8080` が設定されているか確認

**OpenAI APIエラー**
→ `.env` の `OPENAI_API_KEY` が有効か確認

**CSV読み込みエラー**
→ `data/review_reply_training_en_clean.csv` が存在するか確認

## 詳細ドキュメント

- [LOCAL_SETUP.md](LOCAL_SETUP.md) - 詳細なセットアップ手順
- [README.md](README.md) - プロジェクト全体概要
- [ARCHITECTURE.md](ARCHITECTURE.md) - システムアーキテクチャ
