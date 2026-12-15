# Airflow with the lolpipe commands installed. Built by docker-compose.yml.
FROM apache/airflow:3.4.1-python3.12

COPY --chown=airflow:root pyproject.toml /opt/lolpipe/
COPY --chown=airflow:root src /opt/lolpipe/src
# Pin Airflow itself so installing lolpipe can never up- or downgrade it.
RUN pip install --no-cache-dir "apache-airflow==${AIRFLOW_VERSION}" "/opt/lolpipe[analysis]"

WORKDIR /opt/lolpipe
