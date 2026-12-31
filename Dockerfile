FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOME=/home/user \
    HF_HOME=/home/user/.cache/huggingface \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    STREAMLIT_SERVER_PORT=7860 \
    STREAMLIT_SERVER_ADDRESS=0.0.0.0

# Minimal runtime libs for OpenCV / PyTorch CPU
RUN apt-get update && apt-get install -y --no-install-recommends \
        libglib2.0-0 \
        libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Hugging Face Spaces expects non-root UID 1000
RUN useradd -m -u 1000 user \
    && mkdir -p /home/user/.cache/huggingface /app \
    && chown -R user:user /home/user /app

WORKDIR /app

COPY --chown=user:user requirements.txt .

# Install CPU-only PyTorch wheel first (avoids downloading multi-GB CUDA wheels),
# then install the remaining pinned requirements.
RUN pip install --upgrade pip \
    && pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.15.0 \
    && grep -v '^torch==' requirements.txt > /tmp/req-rest.txt \
    && pip install --no-cache-dir -r /tmp/req-rest.txt \
    && rm -f /tmp/req-rest.txt

COPY --chown=user:user . .

USER user

EXPOSE 7860

HEALTHCHECK --interval=30s --timeout=10s --start-period=45s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7860/_stcore/health', timeout=5)"

CMD ["streamlit", "run", "app.py", "--server.port=7860", "--server.address=0.0.0.0", "--server.enableCORS=false", "--server.enableXsrfProtection=true"]
