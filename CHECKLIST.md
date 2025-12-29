# A-MVP 起動チェックリスト

このチェックリストを順番に実行して、システムが正常に動作することを確認してください。

## 前提条件チェック

- [ ] Python 3.11以上がインストールされている
- [ ] Node.js & npm がインストールされている
- [ ] OpenAI API keyを取得済み

## セットアップ

### 1. Firebase CLI & Emulator

```bash
# Firebase CLIインストール
npm install -g firebase-tools

# バージョン確認
firebase --version
```

- [ ] Firebase CLIがインストールされた

```bash
# Firestore Emulator初期化
firebase init emulators
# Firestoreを選択、ポート8080
```

- [ ] Firestore Emulatorが初期化された

### 2. Python環境

```bash
# 仮想環境作成
python -m venv .venv

# 仮想環境有効化 (Mac/Linux)
source .venv/bin/activate

# 依存パッケージインストール
pip install -U pip
pip install -r worker/requirements.txt -r api/requirements.txt
```

- [ ] 仮想環境が作成された
- [ ] 依存パッケージがインストールされた

### 3. 環境変数設定

```bash
# .env.example を .env にコピー
cp .env.example .env

# .env を編集してOpenAI API keyを設定
# OPENAI_API_KEY=sk-your-actual-key-here
```

- [ ] `.env` ファイルが作成された
- [ ] `OPENAI_API_KEY` が設定された

### 4. データ確認

```bash
# CSVファイルの存在確認
ls -la data/review_reply_training_en_clean.csv

# CSVフォーマット確認
head -n 3 data/review_reply_training_en_clean.csv
```

- [ ] CSVファイルが存在する
- [ ] ヘッダー行に `rating`, `review_text`, `reply_text` が含まれている

## 起動テスト

### 5. Firestore Emulator起動

**端末1:**

```bash
firebase emulators:start --only firestore
```

期待される出力:
```
✔  firestore: Firestore Emulator running at http://127.0.0.1:8080
✔  Emulator UI running at http://localhost:4000
```

- [ ] Firestore Emulatorが起動した
- [ ] `http://localhost:4000` でUI確認できる

### 6. Worker & API起動

**端末2:**

```bash
# 仮想環境有効化（まだの場合）
source .venv/bin/activate

# サービス起動
./scripts/run_local.sh
```

期待される出力:
```
INFO:     Started server process
INFO:     Waiting for application startup.
INFO:worker:Training CSV path: /Users/.../data/review_reply_training_en_clean.csv
INFO:worker:Training data loaded successfully: 15 examples
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:8081
INFO:     Uvicorn running on http://127.0.0.1:8090
```

- [ ] Worker起動（Port 8081）
- [ ] API起動（Port 8090）
- [ ] Training dataが正常にロードされた
- [ ] エラーが出ていない

### 7. Health Check

**端末3:**

```bash
# Worker health check
curl http://127.0.0.1:8081/health

# API health check
curl http://127.0.0.1:8090/health
```

期待される出力:
```json
{"status":"healthy","training_examples":15,"embedding_cache_size":0}
{"status":"healthy"}
```

- [ ] Workerのhealth checkが成功
- [ ] APIのhealth checkが成功

## 機能テスト

### 8. テストレビュー投入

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

期待される出力:
```json
{
  "ok": true,
  "review_id": "test-001",
  "retrieved_example_ids": [0, 1, 2],
  "draft_preview": "Thank you so much for your wonderful feedback! We are absolutely delighted..."
}
```

- [ ] レビューが正常に投入された
- [ ] 下書きが生成された
- [ ] retrieved_example_idsが返ってきた

### 9. UI確認

ブラウザで `http://127.0.0.1:8090` を開く

- [ ] 管理画面が表示される
- [ ] 左側リストに `test-001` が表示される
- [ ] `test-001` をクリックすると詳細が表示される
- [ ] 右側に下書きテキストが表示される
- [ ] Word count が表示される（120-220の範囲内）

### 10. 編集機能テスト

1. 下書きテキストを少し編集
2. Word count が更新される
3. **Save Draft** ボタンをクリック

- [ ] 下書きが保存された
- [ ] "Draft saved" アラートが表示された
- [ ] ページをリロードしても編集内容が保持されている

### 11. 却下機能テスト

1. `test-001` を選択
2. **Reject** ボタンをクリック
3. 確認ダイアログで OK

- [ ] "Draft rejected" アラートが表示された
- [ ] ステータスが REJECTED に変更された
- [ ] フィルタで REJECTED を選択すると表示される

### 12. Retry機能テスト

1. REJECTED の `test-001` を選択
2. **Retry** ボタンをクリック

- [ ] "Draft marked for retry" アラートが表示された
- [ ] ステータスが DRAFT に戻った

### 13. Firestore Emulator UI確認

`http://localhost:4000/firestore` を開く

- [ ] `reviews` コレクションに `test-001` が存在する
- [ ] `reply_drafts` コレクションに `test-001` が存在する
- [ ] データ構造が正しい

### 14. 複数レビューテスト

```bash
# 異なるratingのレビューを複数投入
curl -X POST http://127.0.0.1:8081/pubsub \
  -H "Content-Type: application/json" \
  -d '{
    "review_id": "test-002",
    "rating": 3,
    "review_text": "Decent place but nothing special. Service was okay."
  }'

curl -X POST http://127.0.0.1:8081/pubsub \
  -H "Content-Type: application/json" \
  -d '{
    "review_id": "test-003",
    "rating": 1,
    "review_text": "Terrible experience. Rude staff and horrible service."
  }'
```

- [ ] 複数レビューが投入された
- [ ] UIで一覧に複数表示される
- [ ] Ratingフィルタが動作する
- [ ] Statusフィルタが動作する

### 15. エラーハンドリングテスト

```bash
# 不正なrating
curl -X POST http://127.0.0.1:8081/pubsub \
  -H "Content-Type: application/json" \
  -d '{
    "review_id": "test-error",
    "rating": 10,
    "review_text": "Test"
  }'
```

- [ ] 400エラーが返される
- [ ] エラーメッセージが適切

### 16. 既存draft上書き防止テスト

```bash
# 同じreview_idで再投入
curl -X POST http://127.0.0.1:8081/pubsub \
  -H "Content-Type: application/json" \
  -d '{
    "review_id": "test-001",
    "rating": 5,
    "review_text": "Same ID test"
  }'
```

期待される出力:
```json
{
  "ok": true,
  "review_id": "test-001",
  "skipped": true,
  "reason": "draft already exists"
}
```

- [ ] 既存draftが上書きされていない
- [ ] `skipped: true` が返ってきた

## トラブルシューティング

### もしエラーが出たら

#### Firestore接続エラー

```bash
# .env確認
cat .env | grep FIRESTORE_EMULATOR_HOST
# 127.0.0.1:8080 になっているか確認
```

#### OpenAI APIエラー

```bash
# API key確認
cat .env | grep OPENAI_API_KEY
# sk- で始まるキーが設定されているか確認

# API key有効性確認
curl https://api.openai.com/v1/models \
  -H "Authorization: Bearer $OPENAI_API_KEY"
```

#### CSV読み込みエラー

```bash
# CSVパス確認
cat .env | grep TRAINING_CSV_PATH

# CSVファイル確認
file data/review_reply_training_en_clean.csv
head -n 3 data/review_reply_training_en_clean.csv
```

#### ポート競合エラー

```bash
# ポート使用状況確認
lsof -i :8080  # Firestore
lsof -i :8081  # Worker
lsof -i :8090  # API

# プロセスを停止
kill -9 <PID>
```

## 完了！

全てのチェックボックスがチェックされたら、A-MVPの動作確認は完了です。

次のステップ:
- 本物のレビューデータでテスト
- 学習データを追加
- 本番環境へのデプロイ準備
