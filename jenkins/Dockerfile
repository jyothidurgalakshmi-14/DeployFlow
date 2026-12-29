# Local classroom-only Jenkins controller with Docker CLI.
# Docker socket access grants host-level control. Use only trusted code and local machine.
FROM jenkins/jenkins:lts-jdk21
USER root
RUN apt-get update && apt-get install -y --no-install-recommends docker.io git ca-certificates && rm -rf /var/lib/apt/lists/*
COPY plugins.txt /usr/share/jenkins/ref/plugins.txt
RUN jenkins-plugin-cli --plugin-file /usr/share/jenkins/ref/plugins.txt
# Keep root to match Docker Desktop/Linux socket ownership in local demonstration.
USER root
