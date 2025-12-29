import json
import logging
from typing import Dict, Any, Optional
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

logger = logging.getLogger(__name__)

class GBPClient:
    """Google Business Profile API Client"""

    SCOPES = ['https://www.googleapis.com/auth/business.manage']

    def __init__(self, service_account_json: str):
        credentials_info = json.loads(service_account_json)
        self.credentials = service_account.Credentials.from_service_account_info(
            credentials_info,
            scopes=self.SCOPES
        )
        self.service = build('mybusinessbusinessinformation', 'v1', credentials=self.credentials)
        self.account_management = build('mybusinessaccountmanagement', 'v1', credentials=self.credentials)

    def get_review(self, review_name: str) -> Optional[Dict[str, Any]]:
        """
        Get review details
        review_name format: accounts/{account_id}/locations/{location_id}/reviews/{review_id}
        """
        try:
            # Note: Review API is part of mybusinessbusinessinformation
            # This is a simplified example - actual implementation may need adjustments
            response = self.service.accounts().locations().reviews().get(
                name=review_name
            ).execute()
            return response
        except HttpError as e:
            logger.error(f"Failed to get review {review_name}: {e}")
            return None

    def list_reviews(self, location_name: str, page_size: int = 50) -> list:
        """
        List reviews for a location
        location_name format: accounts/{account_id}/locations/{location_id}
        """
        try:
            response = self.service.accounts().locations().reviews().list(
                parent=location_name,
                pageSize=page_size
            ).execute()
            return response.get('reviews', [])
        except HttpError as e:
            logger.error(f"Failed to list reviews for {location_name}: {e}")
            return []

    def create_review_reply(self, review_name: str, reply_text: str) -> Optional[Dict[str, Any]]:
        """
        Post a reply to a review
        review_name format: accounts/{account_id}/locations/{location_id}/reviews/{review_id}
        """
        try:
            body = {
                "comment": reply_text
            }

            # Use updateReply endpoint (creates if not exists)
            response = self.service.accounts().locations().reviews().updateReply(
                name=review_name,
                body=body
            ).execute()

            logger.info(f"Successfully posted reply to {review_name}")
            return response
        except HttpError as e:
            logger.error(f"Failed to post reply to {review_name}: {e}")
            raise

    def delete_review_reply(self, review_name: str) -> bool:
        """
        Delete a review reply
        """
        try:
            self.service.accounts().locations().reviews().deleteReply(
                name=review_name
            ).execute()
            logger.info(f"Successfully deleted reply to {review_name}")
            return True
        except HttpError as e:
            logger.error(f"Failed to delete reply to {review_name}: {e}")
            return False

    def parse_review_from_notification(self, notification_payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """
        Parse Pub/Sub notification payload and extract review information
        Expected format from Google Business Profile Notifications API
        """
        try:
            # Extract review details from notification
            # This structure depends on the actual notification format from GBP
            # Adjust based on actual payload structure
            if "review" in notification_payload:
                review_data = notification_payload["review"]
                return {
                    "review_id": review_data.get("reviewId"),
                    "location_id": review_data.get("locationId"),
                    "rating": review_data.get("starRating"),
                    "review_text": review_data.get("comment", ""),
                    "reviewer_name": review_data.get("reviewer", {}).get("displayName", ""),
                    "create_time": review_data.get("createTime"),
                    "update_time": review_data.get("updateTime")
                }
            return None
        except Exception as e:
            logger.error(f"Failed to parse review from notification: {e}")
            return None
