from enum import Enum
from dataclasses import dataclass
from datetime import datetime
from typing import Optional, List, Dict, Any

class DraftStatus(str, Enum):
    PROCESSING = "PROCESSING"  # Generation in progress
    DRAFT = "DRAFT"            # Ready for review
    REJECTED = "REJECTED"      # Human rejected
    FAILED = "FAILED"          # Generation failed

@dataclass
class Review:
    review_id: str
    location_id: str
    rating: int
    review_text: str
    date: str
    language: str
    raw_json: Dict[str, Any]
    created_at: Optional[str] = None

    @property
    def unique_key(self) -> str:
        """Unique key for idempotency: location_id + review_id"""
        return f"{self.location_id}:{self.review_id}"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "review_id": self.review_id,
            "location_id": self.location_id,
            "rating": self.rating,
            "review_text": self.review_text,
            "date": self.date,
            "language": self.language,
            "raw_json": self.raw_json,
            "created_at": self.created_at or datetime.utcnow().isoformat()
        }

@dataclass
class ReplyDraft:
    review_id: str
    draft_text: str
    method: str
    retrieved_example_ids: List[int]
    status: DraftStatus
    error_message: Optional[str] = None
    retry_count: int = 0
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        now = datetime.utcnow().isoformat()
        return {
            "review_id": self.review_id,
            "draft_text": self.draft_text,
            "method": self.method,
            "retrieved_example_ids": self.retrieved_example_ids,
            "status": self.status.value,
            "error_message": self.error_message,
            "retry_count": self.retry_count,
            "created_at": self.created_at or now,
            "updated_at": self.updated_at or now,
        }
