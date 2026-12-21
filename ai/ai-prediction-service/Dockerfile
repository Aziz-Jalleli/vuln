FROM python:3.12-slim

# libgomp1 : requis par XGBoost
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 gosu \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
COPY requirements.txt requirements-train.txt ./
RUN pip install --no-cache-dir -r requirements-train.txt

COPY app ./app
COPY models ./models
COPY training ./training
COPY data/ ./data-seed/
COPY reports/metrics.json reports/metrics_maven.json reports/metrics_scan_profiles.json ./reports/
COPY reports/v2 ./reports/v2
COPY reports/v2_maven ./reports/v2_maven

RUN useradd --system --uid 10001 appuser \
    && mkdir -p /srv/data /srv/candidates \
    && chown -R appuser:appuser /srv/data /srv/candidates

COPY docker-entrypoint.sh /usr/local/bin/vulnexus-ai-entrypoint
RUN chmod 755 /usr/local/bin/vulnexus-ai-entrypoint

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"

ENTRYPOINT ["/usr/local/bin/vulnexus-ai-entrypoint"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
