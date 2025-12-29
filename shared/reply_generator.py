import os
import re
import logging
import math
import csv
from typing import List, Dict, Any, Tuple
from openai import OpenAI

logger = logging.getLogger(__name__)

# Emoji detection regex
EMOJI_RE = re.compile("["
    u"\U0001F600-\U0001F64F"  # emoticons
    u"\U0001F300-\U0001F5FF"  # symbols & pictographs
    u"\U0001F680-\U0001F6FF"  # transport & map symbols
    u"\U0001F1E0-\U0001F1FF"  # flags
"]+", flags=re.UNICODE)

def word_count(text: str) -> int:
    """Count words in text"""
    return len([w for w in re.split(r"\s+", (text or "").strip()) if w])

def cosine(a: List[float], b: List[float]) -> float:
    """Calculate cosine similarity between two vectors (pure Python)"""
    if not a or not b:
        return 0.0
    dot = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        na += x * x
        nb += y * y
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (math.sqrt(na) * math.sqrt(nb))

class ReplyGenerator:
    """
    Generate review replies using RAG (Retrieval-Augmented Generation)
    Hybrid approach: Template + Similar examples
    Pure Python implementation (no numpy/pandas dependency)
    """

    def __init__(self, openai_api_key: str, training_csv_path: str):
        self.client = OpenAI(api_key=openai_api_key)
        self.training_csv_path = training_csv_path
        self.training_examples: List[Dict[str, Any]] = []
        self.emb_cache: Dict[str, List[float]] = {}

    def load_training_data(self) -> None:
        """
        Load training data from CSV using standard csv module
        Expected columns: rating, review_text, reply_text
        """
        if not os.path.exists(self.training_csv_path):
            raise FileNotFoundError(f"Training CSV not found: {self.training_csv_path}")

        with open(self.training_csv_path, "r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            cols = reader.fieldnames or []

            # Validate required columns
            for c in ["rating", "review_text", "reply_text"]:
                if c not in cols:
                    raise ValueError(f"Missing required column in CSV: {c}. Found columns: {cols}")

            self.training_examples = []
            for row in reader:
                self.training_examples.append({
                    "rating": int(row.get("rating", "0") or 0),
                    "review_text": row.get("review_text", "") or "",
                    "reply_text": row.get("reply_text", "") or "",
                })

        logger.info(f"Loaded {len(self.training_examples)} training examples")

    def get_embedding(self, text: str) -> List[float]:
        """Get embedding vector for text using OpenAI API"""
        text = (text or "").strip()
        if not text:
            return []

        if text in self.emb_cache:
            return self.emb_cache[text]

        try:
            response = self.client.embeddings.create(
                model="text-embedding-3-small",
                input=text
            )
            vec = response.data[0].embedding
            self.emb_cache[text] = vec
            return vec
        except Exception as e:
            logger.error(f"Failed to get embedding: {e}")
            return []

    def retrieve_similar_examples(
        self,
        review_text: str,
        rating: int,
        top_k: int = 5
    ) -> List[Tuple[int, Dict[str, Any], float]]:
        """
        Retrieve top-k similar examples from training data
        Returns: [(index, example, similarity_score), ...]
        """
        query_embedding = self.get_embedding(review_text)
        similarities: List[Tuple[int, Dict[str, Any], float]] = []

        for idx, example in enumerate(self.training_examples):
            # Filter by similar rating (+/- 1)
            ex_rating = int(example.get("rating", 0))
            if abs(ex_rating - rating) > 1:
                continue

            ex_text = example.get("review_text", "")
            ex_embedding = self.get_embedding(ex_text)

            if ex_embedding:
                similarity = cosine(query_embedding, ex_embedding)
                similarities.append((idx, example, similarity))

        # Sort by similarity and return top-k
        similarities.sort(key=lambda x: x[2], reverse=True)
        return similarities[:top_k]

    def generate(self, review_text: str, rating: int) -> Tuple[str, List[int]]:
        """
        Generate reply using RAG approach
        Returns: (reply_text, retrieved_example_ids)
        """
        # Retrieve similar examples
        similar_examples = self.retrieve_similar_examples(review_text, rating, top_k=5)
        retrieved_ids = [idx for idx, _, _ in similar_examples]

        # Build context from similar examples
        examples_block = "\n\n".join([
            f"Example #{idx+1} (similarity={score:.2f})\n"
            f"Review: {ex.get('review_text', '')}\n"
            f"Reply: {ex.get('reply_text', '')}"
            for idx, ex, score in similar_examples
        ]) if similar_examples else "No examples."

        # Build prompt
        prompt = f"""Write a professional reply to this Google review.

REQUIREMENTS:
- English only
- 120 to 220 words
- No emojis
- No signature
- Polite, concise, genuine
- Do NOT copy the examples word-for-word. Use them only to match tone and style.
- Acknowledge specifics from the review.

Rating: {rating}/5
Review: {review_text}

Similar examples (reference only):
{examples_block}

Now write the reply:"""

        try:
            response = self.client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {
                        "role": "system",
                        "content": "You write professional, brand-safe business replies to customer reviews."
                    },
                    {"role": "user", "content": prompt},
                ],
                temperature=0.7,
                max_tokens=600,
            )

            reply_text = (response.choices[0].message.content or "").strip()

            # Validate reply
            if not self.validate(reply_text):
                logger.warning("Generated reply failed validation. Using fallback.")
                return self.fallback(rating), []

            return reply_text, retrieved_ids

        except Exception as e:
            logger.error(f"Failed to generate reply: {e}")
            return self.fallback(rating), []

    def validate(self, text: str) -> bool:
        """Validate generated reply meets requirements"""
        if not text:
            return False

        # Check word count (120-220 words)
        wc = word_count(text)
        if wc < 120 or wc > 220:
            logger.warning(f"Word count {wc} outside range 120-220")
            return False

        # Check for emojis
        if EMOJI_RE.search(text):
            logger.warning("Reply contains emojis")
            return False

        return True

    def fallback(self, rating: int) -> str:
        """Get fallback reply template based on rating (120-220 words)"""
        if rating >= 4:
            return (
                "Thank you for taking the time to share your experience with us. We truly appreciate your kind words and support. "
                "It means a lot to our team to hear that you enjoyed your visit, and we're glad we could meet your expectations. "
                "We work hard to provide attentive service and a welcoming atmosphere every day, so your feedback is a great encouragement. "
                "If there was anything in particular that stood out, we'd love to hear more the next time you stop by. "
                "Thank you again, and we look forward to welcoming you back soon."
            )
        elif rating == 3:
            return (
                "Thank you for your feedback and for visiting us. We appreciate you taking the time to share your thoughts. "
                "We're glad there were parts of your experience you enjoyed, and we also recognize there may be areas where we can do better. "
                "Our team is continuously working on improving service, consistency, and overall guest experience. "
                "If you're willing, we'd love to understand what could have made your visit a stronger one, so we can learn and improve. "
                "Thank you again, and we hope to have the opportunity to welcome you back and provide a better experience next time."
            )
        else:
            return (
                "Thank you for sharing your feedback, and we're sorry to hear that your experience did not meet your expectations. "
                "We take concerns seriously and use comments like yours to improve. Our goal is to provide a welcoming environment and attentive service, "
                "and it's clear we fell short during your visit. If you are open to it, we would appreciate the opportunity to learn more about what happened "
                "so we can address the situation and prevent it from happening again. Thank you for bringing this to our attention, and we hope we can earn back your trust."
            )
