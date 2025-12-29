FROM python:3.11-slim

WORKDIR /app

# Copy shared modules
COPY shared/ /app/shared/

# Copy worker files
COPY worker/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY worker/main.py .

# Run with gunicorn
CMD exec gunicorn --bind :$PORT --workers 1 --threads 8 --timeout 0 main:app
