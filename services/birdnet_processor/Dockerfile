FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    libsndfile1 \
    tar \
    xz-utils \
    gzip \
    ffmpeg \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Cache the model in the image for offline startup.
RUN python -c "import sys; import ai_edge_litert; sys.modules['tflite_runtime'] = ai_edge_litert; from birdnetlib.analyzer import Analyzer; Analyzer()"

COPY worker.py .

CMD ["python", "worker.py"]
