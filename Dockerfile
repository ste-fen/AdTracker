FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# Playwright's bundled Node driver needs libatomic, which python:*-slim does not ship.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN playwright install chromium --with-deps

COPY src ./src
COPY README.md ./README.md

EXPOSE 8080

CMD ["sh", "-c", "streamlit run src/web_app.py --server.address=0.0.0.0 --server.port=${PORT:-8080} --server.headless=true"]
