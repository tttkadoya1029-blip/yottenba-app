#!/usr/bin/env bash
set -euo pipefail

# Local development startup script
# Starts worker and API services with hot reload

# Check if .env exists
if [ ! -f .env ]; then
    echo "ERROR: .env file not found. Please copy .env.example to .env and configure it."
    exit 1
fi

# Activate virtual environment
if [ ! -d .venv ]; then
    echo "ERROR: Virtual environment not found. Please run:"
    echo "  python -m venv .venv"
    echo "  source .venv/bin/activate"
    echo "  pip install -r worker/requirements.txt -r api/requirements.txt"
    exit 1
fi

source .venv/bin/activate

# Load environment variables
set -a
source .env
set +a

# Check required environment variables
if [ -z "${OPENAI_API_KEY:-}" ]; then
    echo "ERROR: OPENAI_API_KEY not set in .env"
    exit 1
fi

if [ -z "${FIRESTORE_EMULATOR_HOST:-}" ]; then
    echo "WARNING: FIRESTORE_EMULATOR_HOST not set. Make sure Firestore emulator is running."
fi

echo "===== Starting GBP Review System ====="
echo "Worker: http://127.0.0.1:8081"
echo "API/UI: http://127.0.0.1:8090"
echo "======================================="
echo ""
echo "Make sure Firestore emulator is running in another terminal:"
echo "  firebase emulators:start --only firestore"
echo ""

# Start worker
uvicorn worker.main:app --host 127.0.0.1 --port 8081 --reload &
WORKER_PID=$!

# Start API
uvicorn api.main:app --host 127.0.0.1 --port 8090 --reload &
API_PID=$!

# Trap Ctrl+C to kill both processes
trap "kill $WORKER_PID $API_PID 2>/dev/null; exit" INT TERM

# Wait for both processes
wait $WORKER_PID $API_PID
