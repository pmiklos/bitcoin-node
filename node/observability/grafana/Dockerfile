ARG VERSION=13.3.1
FROM grafana/grafana:${VERSION}

ENV GF_PATHS_PLUGINS=/opt/grafana/plugins

USER root
RUN mkdir -p "${GF_PATHS_PLUGINS}" \
    && grafana cli --pluginsDir "${GF_PATHS_PLUGINS}" plugins install victoriametrics-logs-datasource \
    && chmod -R a+rX "${GF_PATHS_PLUGINS}"
USER grafana
