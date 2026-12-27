FROM node:24-alpine AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-fund
COPY web .
RUN npm run build

FROM python:3.11-slim
RUN apt-get update && apt-get install --yes --no-install-recommends tesseract-ocr && rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN useradd --create-home clerk && mkdir local && chown clerk local
COPY pyproject.toml names-model.txt ./
COPY src src
RUN pip install --no-cache-dir -e . -r names-model.txt
COPY data data
COPY --from=web /web/dist web/dist
USER clerk
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=40s CMD python -c "import urllib.request as u; u.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "energy_checker.api:app", "--host", "0.0.0.0", "--port", "8000"]
