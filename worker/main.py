import os
import sys
import logging
from fastapi import FastAPI, HTTPException, Header, Request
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


async def verify_pubsub_auth(authorization: str | None) -> None:
    """
    Verify Pub/Sub push authentication (Cloud Run only)

    Raises HTTPException if authentication is required and fails
    """
    # Skip auth in local development
    if os.getenv("ENABLE_PUBSUB_AUTH", "false").lower() != "true":
        return

    if not authorization:
        raise HTTPException(status_code=401, detail="Missing Authorization header")

    try:
        from google.auth.transport import requests as google_requests
        from google.oauth2 import id_token

        # Extract Bearer token
        token = authorization.replace("Bearer ", "")

        # Verify Google-signed JWT
        claim = id_token.verify_oauth2_token(
            token,
            google_requests.Request(),
            audience=os.getenv("CLOUD_RUN_SERVICE_URL")
        )

        # Verify service account email (optional)
        expected_sa = os.getenv("PUBSUB_SERVICE_ACCOUNT_EMAIL")
        if expected_sa and claim.get("email") != expected_sa:
            raise HTTPException(status_code=403, detail="Invalid service account")

        logger.info(f"Auth verified: {claim.get('email')}")

    except Exception as e:
        logger.error(f"Auth verification failed: {e}")
        raise HTTPException(status_code=401, detail="Invalid token")


@app.post("/pubsub")
async def pubsub(
    payload: dict,
    authorization: str | None = Header(None, alias="Authorization")
):
    """
    Process review event and generate draft reply

    Security: In production (ENABLE_PUBSUB_AUTH=true), requires valid JWT from Pub/Sub

    A-MVP: Simplified to accept direct JSON payload
    Expected format:
    {
        "review_id": "string",
        "location_id": "string (optional)",
        "rating": 1-5,
        "review_text": "string"
    }
    """
    # Verify authentication (Cloud Run only)
    await verify_pubsub_auth(authorization)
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

        # 2) Check if draft already exists (idempotency)
        existing_draft = fs.get_draft(review_id)
        if existing_draft:
            status = existing_draft.get("status")

            # If DRAFT/REJECTED/FAILED already exists, return idempotent response
            if status in ["DRAFT", "REJECTED"]:
                logger.info(f"Draft already exists with status={status}, returning idempotent response")
                return {
                    "ok": True,
                    "review_id": review_id,
                    "skipped": True,
                    "reason": f"draft already exists with status={status}"
                }

            # If PROCESSING, another worker is handling it
            if status == "PROCESSING":
                logger.info(f"Draft is PROCESSING by another worker, skipping")
                return {
                    "ok": True,
                    "review_id": review_id,
                    "skipped": True,
                    "reason": "draft is being processed by another worker"
                }

            # If FAILED, allow retry (fall through to generation)
            logger.info(f"Draft status is FAILED, retrying generation")

        # 3) Set status to PROCESSING (lock for this worker)
        processing_draft = ReplyDraft(
            review_id=review_id,
            draft_text="",
            method="rag_hybrid",
            retrieved_example_ids=[],
            status=DraftStatus.PROCESSING,
            retry_count=existing_draft.get("retry_count", 0) if existing_draft else 0,
        )
        fs.upsert_draft(processing_draft)
        logger.info(f"Set draft status to PROCESSING for {review_id}")

        # 4) Generate draft reply
        try:
            draft_text, retrieved_ids = generator.generate(review_text, rating)
            logger.info(f"Generated draft for {review_id}, retrieved examples: {retrieved_ids}")
        except Exception as gen_error:
            logger.error(f"Generation failed for {review_id}: {gen_error}")
            # Update status to FAILED
            fs.set_draft_status(
                review_id,
                DraftStatus.FAILED,
                error_message=str(gen_error)
            )
            raise

        # 5) Save draft to Firestore with DRAFT status
        draft = ReplyDraft(
            review_id=review_id,
            draft_text=draft_text,
            method="rag_hybrid",
            retrieved_example_ids=retrieved_ids,
            status=DraftStatus.DRAFT,
            retry_count=processing_draft.retry_count,
        )
        fs.upsert_draft(draft)
        logger.info(f"Saved draft with DRAFT status for {review_id}")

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
