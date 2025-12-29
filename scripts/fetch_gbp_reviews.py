#!/usr/bin/env python3
"""
Google Business Profileから実際のレビューを取得してWorkerに投入するスクリプト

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

# 設定
WORKER_URL = os.getenv("WORKER_URL", "http://127.0.0.1:8081")
SERVICE_ACCOUNT_PATH = os.getenv("GBP_SERVICE_ACCOUNT_PATH", "./gbp-service-account.json")
LOCATION_NAME = os.getenv("GBP_LOCATION_NAME")  # 必須: accounts/123/locations/456

def fetch_reviews_from_gbp():
    """Google Business Profileからレビューを取得"""

    # サービスアカウント認証
    print(f"Loading service account from: {SERVICE_ACCOUNT_PATH}")
    credentials = service_account.Credentials.from_service_account_file(
        SERVICE_ACCOUNT_PATH,
        scopes=['https://www.googleapis.com/auth/business.manage']
    )

    # GBP API クライアント
    service = build('mybusinessbusinessinformation', 'v1', credentials=credentials)

    # レビュー取得
    print(f"Fetching reviews for location: {LOCATION_NAME}")

    try:
        response = service.accounts().locations().reviews().list(
            parent=LOCATION_NAME,
            pageSize=50
        ).execute()

        reviews = response.get('reviews', [])
        print(f"✓ Found {len(reviews)} reviews")
        return reviews

    except Exception as e:
        print(f"✗ Error fetching reviews: {e}")
        return []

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
        print("  python3 scripts/fetch_gbp_reviews.py")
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
    print("Google Business Profile Review Fetcher")
    print("=" * 60)
    print("")

    # レビュー取得
    reviews = fetch_reviews_from_gbp()

    if not reviews:
        print("No reviews found or error occurred")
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

if __name__ == "__main__":
    main()
