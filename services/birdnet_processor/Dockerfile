FROM python:3.12-slim

# Install libsndfile (needed by librosa), ffmpeg, and extraction tools
RUN apt-get update && apt-get install -y --no-install-recommends \
    libsndfile1 \
    tar \
    xz-utils \
    gzip \
    ffmpeg \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements and install Python packages
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Load the BirdNET model into the image layer so worker containers start
# ready to classify immediately, without a network fetch on every restart.
RUN python -c "import sys; import ai_edge_litert; sys.modules['tflite_runtime'] = ai_edge_litert; from birdnetlib.analyzer import Analyzer; Analyzer()"

# Copy the Lambda function code
COPY lambda_handler.py .

CMD [ "lambda_handler.lambda_handler" ]
