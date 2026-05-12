FROM python:3.11-slim AS build
WORKDIR /build
COPY pyproject.toml .
COPY af_connector/ af_connector/
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir .

FROM python:3.11-slim
WORKDIR /app
COPY --from=build /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=build /usr/local/bin/af-connector /usr/local/bin/af-connector
COPY af_connector/ af_connector/

ENV AF_HOST=""
ENV CONNECTOR_ID=""
ENV CONNECTOR_AGENT_SECRET=""
ENV HEALTH_PORT=8080

EXPOSE 8080

ENTRYPOINT ["af-connector", "run"]
