import os
import sys
import logging
import re
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from dotenv import load_dotenv

# Add parent directory to path for shared imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.firestore import FirestoreClient
from shared.models import DraftStatus

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("api")

app = FastAPI()
fs = FirestoreClient()

# Mount static files
app.mount("/static", StaticFiles(directory="api/static"), name="static")


# Request models
class SaveDraftRequest(BaseModel):
    draft_text: str


def has_emoji(text: str) -> bool:
    """Check if text contains emojis"""
    emoji_pattern = re.compile("["
                               u"\U0001F600-\U0001F64F"
                               u"\U0001F300-\U0001F5FF"
                               u"\U0001F680-\U0001F6FF"
                               u"\U0001F1E0-\U0001F1FF"
                               "]+", flags=re.UNICODE)
    return bool(emoji_pattern.search(text))


def word_count(text: str) -> int:
    """Count words in text"""
    return len([w for w in text.split() if w])


@app.get("/", response_class=HTMLResponse)
def index():
    """Serve admin UI"""
    with open("api/static/index.html", "r", encoding="utf-8") as f:
        return f.read()


@app.get("/admin/reviews")
def list_reviews(status: str | None = None, rating: int | None = None, limit: int = 50):
    """
    List reviews with drafts
    Query params: status (draft status), rating (1-5), limit
    """
    try:
        reviews = fs.list_reviews_with_drafts(status=status, rating=rating, limit=limit)
        return reviews
    except Exception as e:
        logger.exception("Failed to list reviews")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/admin/reviews/{review_id}")
def get_review(review_id: str):
    """Get review with draft"""
    try:
        review = fs.get_review(review_id)
        if not review:
            raise HTTPException(status_code=404, detail="Review not found")

        draft = fs.get_draft(review_id)

        return {
            "review": review,
            "draft": draft
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Failed to get review {review_id}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/admin/reviews/{review_id}/save-draft")
def save_draft(review_id: str, request: SaveDraftRequest):
    """Save edited draft"""
    try:
        draft_text = request.draft_text.strip()
        if not draft_text:
            raise HTTPException(status_code=400, detail="draft_text cannot be empty")

        # Validate no emojis
        if has_emoji(draft_text):
            raise HTTPException(status_code=400, detail="Emojis are not allowed in draft text")

        # Validate word count
        wc = word_count(draft_text)
        if wc < 120 or wc > 220:
            raise HTTPException(
                status_code=400,
                detail=f"Word count must be 120-220. Current: {wc}"
            )

        # Update draft
        fs.drafts.document(review_id).set({
            "draft_text": draft_text,
            "status": DraftStatus.DRAFT.value
        }, merge=True)

        logger.info(f"Saved draft for review {review_id}")

        return {"ok": True, "word_count": wc}

    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Failed to save draft for {review_id}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/admin/reviews/{review_id}/reject")
def reject_review(review_id: str):
    """Reject draft"""
    try:
        fs.set_draft_status(review_id, DraftStatus.REJECTED, error_message=None)
        logger.info(f"Rejected draft for review {review_id}")
        return {"ok": True}
    except Exception as e:
        logger.exception(f"Failed to reject review {review_id}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/admin/reviews/{review_id}/retry")
def retry_review(review_id: str):
    """
    Retry draft (reset status to DRAFT for regeneration)
    A-MVP: Reset status and clear error message
    In production, this would trigger worker to regenerate
    """
    try:
        draft = fs.get_draft(review_id)
        if not draft:
            raise HTTPException(status_code=404, detail="Draft not found")

        # A-MVP: Allow retry from any status (relaxed for testing)
        # Reset status to DRAFT
        fs.drafts.document(review_id).set({
            "status": DraftStatus.DRAFT.value,
            "error_message": None
        }, merge=True)

        logger.info(f"Reset draft status for review {review_id}")

        return {"ok": True}
    except HTTPException:
        raise
    except Exception as e:
        logger.exception(f"Failed to retry review {review_id}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/health")
def health():
    """Health check endpoint"""
    return {"status": "healthy"}


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8090))
    uvicorn.run(app, host="0.0.0.0", port=port)
