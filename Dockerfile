# Use an actively supported Python base image
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Set the working directory in the container
WORKDIR /app

# Copy and install Python dependencies first for better layer caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the application code into the container
COPY . .

# Initialize the SQLite database during container build
RUN python -c "from database import init_db, populate_initial_data; init_db(); populate_initial_data()"

# Cloud Run sets the PORT environment variable dynamically
ENV PORT=8080
EXPOSE 8080

# Run with gunicorn (single worker + threads preserves in-memory user_sessions)
CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT:-8080} --workers 1 --threads 8 --timeout 120 app:app"]
