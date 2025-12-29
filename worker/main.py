import os
import sys
import logging
from fastapi import FastAPI, HTTPException
from dotenv import load_dotenv

# Add parent directory to path for shared imports
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from shared.firestore import FirestoreClient
from shared.models import Review, ReplyDraft, DraftStatus
from shared.reply_generator import ReplyGenerator

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("worker")

app = FastAPI()

# Initialize clients
fs = FirestoreClient()

# Initialize reply generator
openai_key = os.environ.get("OPENAI_API_KEY")
if not openai_key:
    raise ValueError("OPENAI_API_KEY environment variable is required")

training_csv = os.getenv("TRAINING_CSV_PATH", "./data/review_reply_training_en_clean.csv")

# Convert to absolute path for reliability
if not os.path.isabs(training_csv):
    training_csv = os.path.abspath(training_csv)

logger.info(f"Training CSV path: {training_csv}")

generator = ReplyGenerator(
    openai_api_key=openai_key,
    training_csv_path=training_csv
)

# Load training data on startup
try:
    generator.load_training_data()
    logger.info(f"Training data loaded successfully: {len(generator.training_examples)} examples")
except Exception as e:
    logger.error(f"Failed to load training data from {training_csv}: {e}")
    raise


@app.post("/pubsub")
async def pubsub(payload: dict):
    """
    Process review event and generate draft reply

    A-MVP: Simplified to accept direct JSON payload
    Expected format:
    {
        "review_id": "string",
        "location_id": "string (optional)",
        "rating": 1-5,
        "review_text": "string"
    }
    """
    try:
        # Extract review information
        review_id = str(payload.get("review_id"))
        if not review_id:
            raise HTTPException(status_code=400, detail="review_id is required")

        location_id = str(payload.get("location_id", "local"))
        rating = int(payload.get("rating", 0))
        if not 1 <= rating <= 5:
            raise HTTPException(status_code=400, detail="rating must be 1-5")

        review_text = str(payload.get("review_text", "")).strip()
        if not review_text:
            raise HTTPException(status_code=400, detail="review_text is required")

        logger.info(f"Processing review {review_id}, rating {rating}")

        # 1) Save review to Firestore (idempotent)
        review = Review(
            review_id=review_id,
            location_id=location_id,
            rating=rating,
            review_text=review_text,
            date=str(payload.get("date", "")),
            language="en",
            raw_json=payload,
        )
        fs.save_review_if_absent(review)
        logger.info(f"Saved review {review_id}")

        # Check if draft already exists (avoid overwriting human edits)
        existing_draft = fs.get_draft(review_id)
        if existing_draft and existing_draft.get("status") == "DRAFT":
            logger.info(f"Draft already exists for {review_id}, skipping generation")
            return {
                "ok": True,
                "review_id": review_id,
                "skipped": True,
                "reason": "draft already exists"
            }

        # 2) Generate draft reply
        draft_text, retrieved_ids = generator.generate(review_text, rating)
        logger.info(f"Generated draft for {review_id}, retrieved examples: {retrieved_ids}")

        # 3) Save draft to Firestore
        draft = ReplyDraft(
            review_id=review_id,
            draft_text=draft_text,
            method="rag_hybrid",
            retrieved_example_ids=retrieved_ids,
            status=DraftStatus.DRAFT,
            retry_count=0,
        )
        fs.upsert_draft(draft)
        logger.info(f"Saved draft for {review_id}")

        return {
            "ok": True,
            "review_id": review_id,
            "retrieved_example_ids": retrieved_ids,
            "draft_preview": draft_text[:100] + "..." if len(draft_text) > 100 else draft_text
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Worker failed to process review")

        # Save failed draft if we have review_id
        review_id = payload.get("review_id")
        if review_id:
            try:
                fs.set_draft_status(
                    str(review_id),
                    DraftStatus.FAILED,
                    error_message=str(e)
                )
                logger.info(f"Saved FAILED status for {review_id}")
            except Exception as save_error:
                logger.error(f"Failed to save error status: {save_error}")

        raise HTTPException(status_code=500, detail=str(e))


@app.get("/health")
def health():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "training_examples": len(generator.training_examples),
        "embedding_cache_size": len(generator.emb_cache)
    }


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", 8081))
    uvicorn.run(app, host="0.0.0.0", port=port)
