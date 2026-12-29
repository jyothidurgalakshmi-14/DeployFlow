# Build context: project root. Test and production targets are separate.
FROM python:3.10-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY sample_app/requirements.txt /app/sample_app/requirements.txt
RUN pip install --no-cache-dir -r sample_app/requirements.txt

FROM base AS test
COPY requirements-ci.txt pytest.ini ./
RUN pip install --no-cache-dir -r requirements-ci.txt
COPY sample_app ./sample_app
COPY tests/test_sample.py ./tests/test_sample.py
COPY ci/demo_failure_test.py ./ci/demo_failure_test.py
CMD ["python","-m","pytest","-q","tests/test_sample.py","--junitxml=/tmp/junit.xml"]

FROM base AS production
RUN groupadd -g 10001 deployflow && useradd -u 10001 -g 10001 -M -s /usr/sbin/nologin deployflow && mkdir -p /data && chown -R 10001:10001 /data /app
COPY --chown=10001:10001 sample_app ./sample_app
USER 10001:10001
ENV SAMPLE_DATA_DIR=/data APP_VERSION=container
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 CMD python -c "import json,urllib.request; r=json.load(urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=3)); assert r['status']=='ok' and r['database']=='ok'"
CMD ["gunicorn","--bind","0.0.0.0:8000","--workers","1","--threads","4","--access-logfile","-","sample_app.app:create_app()"]
