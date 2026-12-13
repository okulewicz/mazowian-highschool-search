FROM docker:27.5.1-cli AS docker_cli

# Index build/refresh job (build time only; drives Nominatim and Photon import
# through the Docker socket, like the transport-data update job).
FROM python:3.12-slim AS index-job
ARG REVISION=unknown
LABEL org.opencontainers.image.revision=$REVISION
WORKDIR /app
COPY --from=docker_cli /usr/local/bin/docker /usr/local/bin/docker
COPY components/geocoder/build_index.py /app/build_index.py
ENTRYPOINT ["python", "/app/build_index.py"]

# Photon query service (default target).
FROM eclipse-temurin:21-jre-noble@sha256:d8c4be3c3bfbb003cf84ce7ad32dd73533cee8f21bd8a0a1f9a38eaddcdfd443 AS serve
ARG REVISION=unknown
LABEL org.opencontainers.image.revision=$REVISION

# Photon 1.3.0 release asset; the build fails if the checksum differs.
ADD --checksum=sha256:a89707c0045e4807b2a1180e132e68e108d998709f48b6c94b98a6e281f571a5 \
    https://github.com/komoot/photon/releases/download/1.3.0/photon-1.3.0.jar /opt/photon/photon.jar
COPY components/geocoder/serve.sh components/geocoder/query.sh /opt/photon/
RUN sed -i 's/\r$//' /opt/photon/serve.sh /opt/photon/query.sh \
    && chmod 0644 /opt/photon/photon.jar \
    && chmod 0755 /opt/photon/serve.sh /opt/photon/query.sh \
    && mkdir /work && chown ubuntu:ubuntu /work

USER ubuntu
EXPOSE 2322
ENV JAVA_OPTS="-Xmx2g"
HEALTHCHECK --interval=30s --timeout=5s --start-period=180s --retries=3 \
    CMD /opt/photon/query.sh /status | head -n 1 | grep -q ' 200 '
ENTRYPOINT ["/opt/photon/serve.sh"]
