# --- Stage 1: build the Vue PWA ---
FROM node:20-alpine AS frontend-build
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm install
COPY frontend/ .
RUN npm run build

# --- Stage 2: FastAPI + faster-whisper ---
FROM python:3.12-slim

# libgomp1 is required by CTranslate2, faster-whisper's inference engine.
#
# The rest below are for PaddleOCR (via its OpenCV dependency) -- these are
# the commonly-needed libraries for OpenCV on a slim Debian image, but this
# specific list is UNVERIFIED: PaddleOCR/PaddlePaddle couldn't be installed
# in the sandbox this project was developed in (no network access there),
# so unlike everything else in this Dockerfile, this hasn't actually been
# built and confirmed working. If the build fails on a missing shared
# library when you first try this, the error message will name exactly
# which one -- add it here.
RUN apt-get update && apt-get install -y --no-install-recommends \
      libgomp1 \
      libglib2.0-0 \
      libsm6 \
      libxext6 \
      libxrender1 \
      libgl1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ .

# main.py looks for the built frontend at ../frontend/dist relative to itself,
# so with WORKDIR=/app that resolves to /frontend/dist.
COPY --from=frontend-build /app/frontend/dist /frontend/dist

# Whisper model cache. Mount a volume here so it survives rebuilds.
RUN mkdir -p /app/models

ENV WHISPER_MODEL=base \
    WHISPER_DEVICE=cpu \
    WHISPER_COMPUTE_TYPE=int8 \
    WHISPER_CACHE=/app/models \
    OMP_NUM_THREADS=4

EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
