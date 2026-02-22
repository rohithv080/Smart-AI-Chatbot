FROM python:3.12-slim

# Install system dependencies for Playwright, PyMuPDF, lxml
RUN apt-get update && apt-get install -y \
    build-essential \
    libmupdf-dev \
    libxml2-dev \
    libxslt1-dev \
    curl \
    wget \
    gnupg \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Install Playwright Chromium browser
RUN playwright install chromium && playwright install-deps chromium

COPY . .

# Create upload directory
RUN mkdir -p /tmp/uploads

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
