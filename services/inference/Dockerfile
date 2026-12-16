# ThoraxGround inference API. Build from the repository root so ml/ (the shared model package) is in context:
#   docker build -f services/inference/Dockerfile -t thoraxground-api .
# Needs services/inference/model_artifacts/parameter_finetune.pt (not in git).
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/opt/hf

WORKDIR /srv
COPY services/inference/requirements.txt .
RUN pip install -r requirements.txt
COPY ml /tmp/ml
RUN pip install --no-deps /tmp/ml && rm -rf /tmp/ml

# Bake the Hugging Face files the predictor loads at startup, so the container needs no network (PRD §8.3).
RUN python -c "\
from transformers import AutoConfig, AutoTokenizer, MarianMTModel, MarianTokenizer; \
AutoConfig.from_pretrained('nlpie/distil-biobert'); AutoTokenizer.from_pretrained('nlpie/distil-biobert'); \
MarianTokenizer.from_pretrained('Helsinki-NLP/opus-mt-id-en'); MarianMTModel.from_pretrained('Helsinki-NLP/opus-mt-id-en')"
ENV HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1

COPY services/inference/app ./app
COPY services/inference/model_artifacts/parameter_finetune.pt ./model_artifacts/parameter_finetune.pt

RUN useradd --uid 10001 --no-create-home app
USER app

EXPOSE 8080
# Cloud Run sets PORT; access logs are off because they would print paths with query strings.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --no-access-log"]
