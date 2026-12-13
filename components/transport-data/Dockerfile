FROM docker:27.5.1-cli AS docker_cli

FROM python:3.12-slim

WORKDIR /app
COPY --from=docker_cli /usr/local/bin/docker /usr/local/bin/docker
COPY components/transport-data/refresh.py /app/refresh.py
COPY components/transport-data/candidate_refresh.py /app/candidate_refresh.py
COPY components/transport-data/candidate_sources.json /app/candidate_sources.json
COPY components/transport-data/sources.json /app/sources.json
COPY components/transport-data/update.py /app/update.py
COPY components/transport-data/tiles /app/tiles
COPY components/routing/build_graph.py /app/routing/build_graph.py
COPY components/routing/health.py /app/routing/health.py

ENTRYPOINT ["python", "/app/update.py"]
