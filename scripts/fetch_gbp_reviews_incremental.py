#!/usr/bin/env python3
"""
Google Business Profileからレビューを増分取得してWorkerに投入するスクリプト

特徴:
- last_seen_updateTime を Firestore に保存して差分取得
- pagination 対応で全レビュー取得
- orderBy updateTime desc で新しいもの優先

使い方:
  1. GBP APIサービスアカウント作成
  2. gbp-service-account.json を保存
  3. このスクリプトを実行
"""

import os
import sys
import json
import requests
from datetime import datetime
from google.oauth2 import service_account
from googleapiclient.discovery import build
from google.cloud import firestore

# 設定
WORKER_URL = os.getenv("WORKER_URL", "http://127.0.0.1:8081")
SERVICE_ACCOUNT_PATH = os.getenv("GBP_SERVICE_ACCOUNT_PATH", "./gbp-service-account.json")
LOCATION_NAME = os.getenv("GBP_LOCATION_NAME")  # 必須: accounts/123/locations/456
GCP_PROJECT_ID = os.getenv("GCP_PROJECT_ID", "local-emulator")

def get_firestore_client():
    """Firestore クライアント取得"""
    return firestore.Client(project=GCP_PROJECT_ID)

def get_last_seen_updatetime(fs_client, location_id):
    """前回取得した最終更新時刻を取得"""
    doc_ref = fs_client.collection("fetch_metadata").document(location_id)
    doc = doc_ref.get()

    if doc.exists:
        data = doc.to_dict()
        return data.get("last_seen_updateTime")
    return None

def save_last_seen_updatetime(fs_client, location_id, update_time):
    """最終更新時刻を保存"""
    doc_ref = fs_client.collection("fetch_metadata").document(location_id)
    doc_ref.set({
        "last_seen_updateTime": update_time,
        "last_fetch_at": datetime.utcnow().isoformat()
    })

def fetch_reviews_from_gbp(last_seen_updatetime=None):
    """
    Google Business Profileからレビューを増分取得

    Args:
        last_seen_updatetime: 前回取得した最終更新時刻（ISO 8601形式）

    Returns:
        (reviews, latest_updatetime): レビューリストと最新の更新時刻
    """

    # サービスアカウント認証
    print(f"Loading service account from: {SERVICE_ACCOUNT_PATH}")
    credentials = service_account.Credentials.from_service_account_file(
        SERVICE_ACCOUNT_PATH,
        scopes=['https://www.googleapis.com/auth/business.manage']
    )

    # GBP API クライアント
    service = build('mybusinessbusinessinformation', 'v1', credentials=credentials)

    # レビュー取得（pagination対応）
    print(f"Fetching reviews for location: {LOCATION_NAME}")

    if last_seen_updatetime:
        print(f"Incremental fetch since: {last_seen_updatetime}")
    else:
        print("Full fetch (no previous updateTime)")

    all_reviews = []
    next_page_token = None
    latest_updatetime = last_seen_updatetime

    try:
        while True:
            # API呼び出し
            request_params = {
                "parent": LOCATION_NAME,
                "pageSize": 50,
                "orderBy": "updateTime desc"  # 新しい順
            }

            if next_page_token:
                request_params["pageToken"] = next_page_token

            response = service.accounts().locations().reviews().list(**request_params).execute()

            reviews = response.get('reviews', [])
            print(f"  Fetched {len(reviews)} reviews (page)")

            # 増分取得の場合、last_seen_updatetime より古いレビューは除外
            if last_seen_updatetime:
                filtered_reviews = []
                for review in reviews:
                    update_time = review.get("updateTime", "")

                    # 新しいレビューのみ取得
                    if update_time > last_seen_updatetime:
                        filtered_reviews.append(review)
                    else:
                        # ソート順が updateTime desc なので、これより古いものはスキップ
                        print(f"  Reached previous fetch point, stopping pagination")
                        break

                all_reviews.extend(filtered_reviews)

                # 古いレビューに到達したらpagination終了
                if len(filtered_reviews) < len(reviews):
                    break
            else:
                all_reviews.extend(reviews)

            # 最新の updateTime を記録
            if reviews and not latest_updatetime:
                latest_updatetime = reviews[0].get("updateTime", "")

            # 次ページ確認
            next_page_token = response.get("nextPageToken")
            if not next_page_token:
                break

            print(f"  Fetching next page...")

        print(f"✓ Total: {len(all_reviews)} new reviews")
        return all_reviews, latest_updatetime

    except Exception as e:
        print(f"✗ Error fetching reviews: {e}")
        return [], latest_updatetime

def submit_to_worker(review):
    """Workerにレビューを投入"""

    # reviewのnameから review_id を抽出
    # 例: "accounts/123/locations/456/reviews/789" -> "789"
    review_id = review.get("name", "").split("/")[-1]

    # rating は starRating オブジェクトから取得
    star_rating = review.get("starRating", {})
    rating = star_rating.get("value", 0) if star_rating else 0

    # コメント取得
    comment = review.get("comment", "")

    # 作成日時
    create_time = review.get("createTime", "")

    payload = {
        "review_id": review_id,
        "location_id": LOCATION_NAME,
        "rating": rating,
        "review_text": comment,
        "date": create_time
    }

    # Workerに投入
    try:
        response = requests.post(
            f"{WORKER_URL}/pubsub",
            json=payload,
            timeout=30
        )

        if response.status_code == 200:
            result = response.json()
            if result.get("skipped"):
                return "skipped"
            else:
                return "success"
        else:
            return f"error_{response.status_code}"

    except Exception as e:
        return f"exception: {e}"

def main():
    """メイン処理"""

    # 必須パラメータチェック
    if not LOCATION_NAME:
        print("ERROR: GBP_LOCATION_NAME environment variable is required")
        print("")
        print("Usage:")
        print("  export GBP_LOCATION_NAME='accounts/123/locations/456'")
        print("  python3 scripts/fetch_gbp_reviews_incremental.py")
        print("")
        print("To find your location name:")
        print("  1. Go to https://business.google.com/")
        print("  2. Select your business")
        print("  3. Location name is in the URL")
        sys.exit(1)

    if not os.path.exists(SERVICE_ACCOUNT_PATH):
        print(f"ERROR: Service account file not found: {SERVICE_ACCOUNT_PATH}")
        print("")
        print("How to create:")
        print("  1. Go to https://console.cloud.google.com/")
        print("  2. IAM & Admin > Service Accounts")
        print("  3. Create service account")
        print("  4. Download JSON key")
        print("  5. Save as gbp-service-account.json")
        sys.exit(1)

    print("=" * 60)
    print("Google Business Profile Incremental Review Fetcher")
    print("=" * 60)
    print("")

    # Firestore クライアント
    fs_client = get_firestore_client()

    # 前回の取得時刻を確認
    location_id = LOCATION_NAME.replace("/", "_")  # Firestore document ID用
    last_seen_updatetime = get_last_seen_updatetime(fs_client, location_id)

    # レビュー取得
    reviews, latest_updatetime = fetch_reviews_from_gbp(last_seen_updatetime)

    if not reviews:
        print("No new reviews found")
        return

    print("")
    print("Submitting to Worker...")
    print("")

    # 統計
    stats = {"success": 0, "skipped": 0, "error": 0}

    # 各レビューをWorkerに投入
    for i, review in enumerate(reviews, 1):
        review_id = review.get("name", "").split("/")[-1]
        rating = review.get("starRating", {}).get("value", 0)

        result = submit_to_worker(review)

        if result == "success":
            print(f"  [{i}/{len(reviews)}] {review_id} (★{rating}): ✓ Draft generated")
            stats["success"] += 1
        elif result == "skipped":
            print(f"  [{i}/{len(reviews)}] {review_id} (★{rating}): ⊘ Already processed")
            stats["skipped"] += 1
        else:
            print(f"  [{i}/{len(reviews)}] {review_id} (★{rating}): ✗ {result}")
            stats["error"] += 1

    # 最新の updateTime を保存
    if latest_updatetime:
        print("")
        print(f"Saving last_seen_updateTime: {latest_updatetime}")
        save_last_seen_updatetime(fs_client, location_id, latest_updatetime)

    print("")
    print("=" * 60)
    print("Summary")
    print("=" * 60)
    print(f"  Total:     {len(reviews)}")
    print(f"  Success:   {stats['success']}")
    print(f"  Skipped:   {stats['skipped']}")
    print(f"  Errors:    {stats['error']}")
    print("")
    print("Done! Check the UI at http://127.0.0.1:8090")
    print("")
    print("Next run will only fetch reviews updated after:")
    print(f"  {latest_updatetime}")

if __name__ == "__main__":
    main()
