# システムアーキテクチャ

## 概要

Google Business Profileの新着レビューに対する英語返信下書き自動生成・承認システム

## アーキテクチャ図

```
Google Business Profile Notifications API
    |
    | (Webhook)
    v
Pub/Sub Topic (gbp-review-events)
    |
    | (Push Subscription)
    v
Cloud Run: Worker Service
    |
    |-- GBP API (レビュー詳細取得)
    |-- OpenAI API (返信下書き生成)
    |-- Firestore (データ保存)

Firestore
    |-- reviews
    |-- reply_drafts
    |-- reply_posts
    |-- audit_log

Cloud Run: API Service
    |
    |-- REST API (レビュー管理)
    |-- Static UI (管理画面)
    |-- OAuth (認証)
    |-- GBP API (返信投稿)
```

## コンポーネント詳細

### 1. Worker Service

**役割**: Pub/Subからレビュー通知を受信し、下書き生成

**処理フロー**:
1. Pub/Subメッセージ受信
2. レビューIDの重複チェック
3. GBP APIでレビュー詳細取得
4. Firestoreに`reviews`保存
5. RAGでベクトル検索（類似レビュー返信例）
6. OpenAI APIで返信下書き生成
7. Firestoreに`reply_drafts`保存（status=DRAFT）
8. `audit_log`に生成履歴記録

**エラーハンドリング**:
- API障害時: `reply_drafts.status=FAILED`、`error_message`保存
- Pub/Subは自動リトライ（Exponential Backoff）
- 最大3回のリトライ後、Dead Letter Topicへ（要設定）

**依存サービス**:
- GBP API
- OpenAI API
- Firestore
- Secret Manager

### 2. API Service

**役割**: 管理者向けREST API + Web UI配信

**エンドポイント**:
- `GET /admin/reviews` - レビュー一覧（フィルタ付き）
- `GET /admin/reviews/:id` - レビュー詳細
- `POST /admin/reviews/:id/approve` - 下書き承認→投稿
- `POST /admin/reviews/:id/edit-post` - 編集→投稿
- `POST /admin/reviews/:id/reject` - 却下
- `POST /admin/reviews/:id/retry` - 失敗時の再実行

**認証**:
- Google OAuth 2.0
- セッション管理（Flask session）
- ADMIN_EMAILS環境変数で管理者制限

**投稿時の冪等性保証**:
1. `reply_posts`コレクションをチェック
2. `review_id`で既存投稿あれば400エラー
3. Firestoreトランザクションで排他制御

### 3. Firestore データベース

**コレクション構造**:

#### `reviews`
```
{
  review_id: string (document ID),
  location_id: string,
  rating: number (1-5),
  review_text: string,
  date: timestamp,
  language: string,
  raw_json: object,
  created_at: timestamp
}
```

#### `reply_drafts`
```
{
  review_id: string (document ID),
  draft_text: string,
  method: string,
  retrieved_example_ids: array<number>,
  status: enum(DRAFT|APPROVED|REJECTED|POSTED|FAILED),
  created_at: timestamp,
  updated_at: timestamp,
  error_message: string?,
  retry_count: number
}
```

#### `reply_posts`
```
{
  review_id: string (document ID),
  final_text: string,
  posted_at: timestamp,
  post_status: string,
  api_error: string?
}
```

#### `audit_log`
```
{
  id: string (auto-generated),
  review_id: string,
  action: enum(GENERATE|APPROVE|EDIT_POST|REJECT|RETRY),
  actor: string,
  timestamp: timestamp,
  before_text: string?,
  after_text: string?,
  metadata_json: object
}
```

### 4. Reply Generator (RAG)

**アプローチ**: Hybrid（Template + RAG）

**処理フロー**:
1. レビューテキストをOpenAI Embedding API でベクトル化
2. 学習データ（CSV）から類似度上位3-5件を取得
3. GPT-4o-miniに以下をプロンプト:
   - レビュー内容
   - Rating
   - 類似返信例（参考用）
   - 要件（120-220 words、絵文字禁止等）
4. 生成された返信をバリデーション
   - Word count: 100-250許容範囲
   - 絵文字検出（基本的な正規表現）
5. バリデーション失敗時はフォールバックテンプレート使用

**学習データ**:
- CSV形式: `rating, review, reply`
- 事前にベクトル化してキャッシュ（in-memory）
- 本番環境ではGCS/Firestoreから読み込み推奨

### 5. 冪等性保証

**問題**: 同一レビューへの二重投稿防止

**解決策**:
1. `reply_posts`をunique constraint的に使用（review_id = document ID）
2. 投稿前に`check_already_posted()`でチェック
3. Firestoreトランザクションで排他制御
4. API側でもUI側でも二重チェック

**シーケンス図**:
```
User -> API: POST /approve
API -> Firestore: check_already_posted(review_id)
Firestore -> API: false (not posted)
API -> GBP API: create_review_reply()
GBP API -> API: success
API -> Firestore: save_post(review_id) [transaction]
Firestore -> API: ok
API -> User: 200 OK
```

## 非機能要件

### パフォーマンス
- レビュー受信→下書き生成: 目標5秒以内
- UI応答時間: 目標1秒以内
- 同時処理: Worker 最大3インスタンス、API 最大5インスタンス

### セキュリティ
- OAuth認証（管理者のみ）
- Secret Manager（API key保護）
- Firestore Rules（認証必須）
- Cloud Run最小権限サービスアカウント
- HTTPS強制

### 可用性
- Cloud Run自動スケーリング
- Pub/Sub自動リトライ
- Health check endpoint
- 目標稼働率: 99.5%

### 監視・ログ
- Cloud Logging統合
- 構造化ログ（JSON）
- audit_log全操作記録
- アラート設定推奨:
  - Worker処理失敗率 > 10%
  - API 5xxエラー > 5%
  - Pub/Sub Dead Letter増加

## 拡張性

### 将来の拡張
1. **多言語対応**
   - 言語検出（OpenAI API）
   - 言語別学習データ
   - 言語別プロンプト

2. **複数下書き生成（A/Bテスト）**
   - Temperatureを変えて複数生成
   - UI上で選択

3. **通知機能**
   - Slack/Email通知
   - 新着レビュー・投稿完了通知

4. **分析ダッシュボード**
   - レビュー傾向分析
   - 返信パフォーマンス
   - レーティング推移

5. **テンプレート管理UI**
   - カスタムテンプレート追加
   - A/Bテスト結果反映

6. **マルチロケーション対応**
   - 店舗ごとのカスタマイズ
   - 店舗別統計

## データフロー例

### ケース1: 新着レビュー→承認投稿

```
1. GBP Notification -> Pub/Sub
   payload: {review: {reviewId, locationId, starRating, comment, ...}}

2. Pub/Sub -> Worker /pubsub
   POST with base64 encoded payload

3. Worker処理:
   - parse notification
   - GBP API get_review()
   - save to Firestore reviews
   - generate_reply() with RAG
   - save to Firestore reply_drafts (status=DRAFT)
   - log to audit_log

4. Admin -> UI
   - GET /admin/reviews
   - 一覧表示（status=DRAFT）

5. Admin -> UI
   - Review選択
   - GET /admin/reviews/:id
   - 詳細表示

6. Admin -> UI
   - "Approve & Post"クリック
   - POST /admin/reviews/:id/approve

7. API処理:
   - check_already_posted() -> false
   - GBP API create_review_reply()
   - save to Firestore reply_posts
   - update reply_drafts.status = POSTED
   - log to audit_log
   - return 200 OK

8. UI更新
   - status表示 POSTED
```

### ケース2: 編集投稿

```
1-5. (同上)

6. Admin -> UI
   - 下書きテキストを編集
   - "Save & Post"クリック
   - POST /admin/reviews/:id/edit-post
   body: {final_text: "edited text..."}

7. API処理:
   - validate final_text (絵文字チェック等)
   - check_already_posted() -> false
   - GBP API create_review_reply(final_text)
   - save to Firestore reply_posts
   - update reply_drafts.status = POSTED
   - log to audit_log (before_text, after_text)
   - return 200 OK

8. UI更新
```

### ケース3: 失敗→リトライ

```
1-3. (同上、但しGBP API障害で失敗)

3. Worker処理:
   - generate_reply() 成功
   - save reply_drafts (status=DRAFT)

4-6. (同上)

7. API処理:
   - GBP API create_review_reply() -> Exception
   - save to Firestore reply_posts (post_status=failed, api_error=...)
   - update reply_drafts.status = FAILED
   - return 500 Error

8. UI表示: status=FAILED、error message表示

9. Admin -> UI
   - "Retry"クリック
   - POST /admin/reviews/:id/retry

10. API処理:
    - update reply_drafts.status = DRAFT
    - increment retry_count
    - clear error_message
    - return 200 OK

11. Admin -> 再度 Approve & Post試行
```

## テスト戦略

### 単体テスト
- `reply_generator.py`: RAGロジック
- `firestore.py`: CRUD操作
- `gbp_client.py`: API呼び出しモック

### 統合テスト
- Worker: Pub/Subメッセージ受信→Firestore保存
- API: 各エンドポイントのE2Eテスト
- OAuth: 認証フロー

### 負荷テスト
- Pub/Sub: 100件/分の同時投稿
- API: 10リクエスト/秒

## 運用手順

### 日常運用
1. Cloud Consoleでログ監視
2. UIで新着レビュー確認
3. 下書き承認/編集/却下
4. 週次でaudit_log分析

### インシデント対応
1. Worker障害: Cloud Logging確認、Secret Manager設定確認
2. API障害: IAM権限、GBP API quota確認
3. 二重投稿: `reply_posts`削除後、再投稿（要慎重）

### メンテナンス
1. 学習データ更新: CSV追加→Worker再起動
2. プロンプト調整: `reply_generator.py`修正→再デプロイ
3. Secret更新: Secret Manager経由、サービス再起動不要
