FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng libgomp1 ca-certificates libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt requirements-parcel.txt ./
RUN pip install --no-cache-dir -r requirements.txt
ARG ENABLE_PARCEL=1
RUN if [ "$ENABLE_PARCEL" = "1" ]; then pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch torchvision && pip install --no-cache-dir -r requirements-parcel.txt && pip uninstall -y opencv-python-headless && pip install --no-cache-dir --force-reinstall --no-deps opencv-python==4.13.0.92; fi
COPY download_models.py .
ARG DOWNLOAD_FACE_MODELS=1
RUN if [ "$DOWNLOAD_FACE_MODELS" = "1" ]; then python download_models.py; fi && if [ "$ENABLE_PARCEL" = "1" ]; then python download_models.py --package-only; fi
COPY . .
RUN python build.py && useradd --create-home --uid 10001 nivas && mkdir -p /app/data && chown -R nivas:nivas /app
# Render persistent disks may be root-owned; entrypoint runs as root solely to prepare mount then drops privileges.
RUN apt-get update && apt-get install -y --no-install-recommends gosu && rm -rf /var/lib/apt/lists/*
ENV NIVAS_DB_PATH=/app/data/nivas.db NIVAS_PUBLIC=1 PORT=10000
EXPOSE 10000
CMD ["sh","-c","mkdir -p /app/data && chown -R nivas:nivas /app/data && exec gosu nivas python -m uvicorn server:app --host 0.0.0.0 --port \"${PORT:-10000}\" --workers 1"]
