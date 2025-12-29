import os
from typing import Optional, Dict, Any, List
from google.cloud import firestore
from .models import Review, ReplyDraft, DraftStatus

class FirestoreClient:
    def __init__(self):
        # FIRESTORE_EMULATOR_HOST environment variable automatically connects to emulator
        project_id = os.getenv("GCP_PROJECT_ID", "local-emulator")
        self.db = firestore.Client(project=project_id)
        self.reviews = self.db.collection("reviews")
        self.drafts = self.db.collection("reply_drafts")

    def save_review_if_absent(self, review: Review) -> None:
        """Save review only if it doesn't already exist (idempotent)"""
        ref = self.reviews.document(review.review_id)
        if not ref.get().exists:
            ref.set(review.to_dict())

    def upsert_draft(self, draft: ReplyDraft) -> None:
        """Create or update draft"""
        self.drafts.document(draft.review_id).set(draft.to_dict())

    def get_review(self, review_id: str) -> Optional[Dict[str, Any]]:
        """Get single review by ID"""
        doc = self.reviews.document(review_id).get()
        return doc.to_dict() if doc.exists else None

    def get_draft(self, review_id: str) -> Optional[Dict[str, Any]]:
        """Get single draft by review_id"""
        doc = self.drafts.document(review_id).get()
        return doc.to_dict() if doc.exists else None

    def list_reviews_with_drafts(
        self,
        status: Optional[str] = None,
        rating: Optional[int] = None,
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        """
        List reviews with their associated drafts
        Filters: status (draft status), rating (review rating)
        """
        query = self.reviews.order_by("created_at", direction=firestore.Query.DESCENDING).limit(limit)

        results = []
        for review_doc in query.stream():
            review_data = review_doc.to_dict()
            review_id = review_doc.id

            # Get associated draft
            draft_doc = self.drafts.document(review_id).get()
            draft_data = draft_doc.to_dict() if draft_doc.exists else None

            # Apply status filter
            if status and (not draft_data or draft_data.get("status") != status):
                continue

            # Apply rating filter
            if rating is not None and review_data.get("rating") != rating:
                continue

            review_data["draft"] = draft_data
            results.append(review_data)

        return results

    def set_draft_status(
        self,
        review_id: str,
        status: DraftStatus,
        error_message: Optional[str] = None
    ) -> None:
        """Update draft status and optionally error message"""
        self.drafts.document(review_id).set({
            "status": status.value,
            "error_message": error_message,
        }, merge=True)
