FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN groupadd --system jira && useradd --system --gid jira --home-dir /app jira

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src
COPY data ./data
COPY excluded_descriptions.txt excluded_tickets.txt config.example.yaml ./

RUN mkdir -p /config /app/output /opt/v1-jira/output && chown -R jira:jira /app /config /opt/v1-jira

USER jira

ENTRYPOINT ["python", "-m", "src.main", "--config", "/config/config.yaml"]
