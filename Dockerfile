# Production Dockerfile
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DJANGO_SETTINGS_MODULE=config.settings \
    DEBUG=False

# Build-time placeholders — ONLY used so settings.py can import
ENV SECRET_KEY="build-time-placeholder-not-for-runtime" \
    ALLOWED_HOSTS="localhost,127.0.0.1" \
    DATABASE_ENGINE="django.db.backends.sqlite3" \
    DATABASE_NAME="build.sqlite3" \
    CORS_ALLOWED_ORIGINS="http://localhost" \
    FRONTEND_URL="http://localhost" \
    REDIS_URL="redis://localhost:6379"

WORKDIR /app

# System dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    postgresql-client \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Python dependencies — production + monitoring only (no dev tools)
COPY requirements/requirements.txt requirements/monitoring.txt ./
RUN pip install --no-cache-dir --upgrade pip==24.0 \
    && pip install --no-cache-dir -r requirements.txt -r monitoring.txt

# Create static and media directories
RUN mkdir -p /app/staticfiles /app/media

# Create non-root user (no chown yet — files aren't copied)
RUN useradd -u 8888 appuser

# Copy project files (owned by root at this point)
COPY . .

# Change ownership of project files to appuser
RUN chown -R appuser:appuser /app

# Collect static files as root (needs write to /app/staticfiles)
RUN python manage.py collectstatic --noinput

# Ensure appuser owns the collected staticfiles and media
RUN chown -R appuser:appuser /app/staticfiles /app/media

# Switch to non-root user
USER 8888

EXPOSE 8000

# Healthcheck
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD ["curl", "-f", "http://localhost:8000/health/"]

# Start Gunicorn
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000"]
