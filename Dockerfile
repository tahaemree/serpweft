FROM python:3.15-slim@sha256:0f67aa500f18586fe4e9bb124c4431661e28e5254fddab76027fc8b8fc751b8a
LABEL org.opencontainers.image.source=https://github.com/tahaemree/serpweft
LABEL org.opencontainers.image.licenses=MIT
LABEL io.modelcontextprotocol.server.name="io.github.tahaemree/serpweft"
WORKDIR /app
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir --require-hashes --only-binary=:all: -r requirements.txt
COPY gsc_browser.py gsc_server.py gsc_auth.py gsc_page.py gsc_verify.py gsc_opportunities.py gsc_deployment.py gsc_ops.py gsc_capture.py gsc_value.py gsc_study.py gsc_portfolio.py gsc_frameworks.py gsc_performance.py gsc_competition.py gsc_visibility.py gsc_live.py gsc_dashboard.py gsc_release.py gsc_workspace.py gsc_experiments.py gsc_evidence.py ./
RUN printf '#!/bin/sh\nexec python -B -m gsc_verify "$@"\n' > /usr/local/bin/serpweft-verify && \
    printf '#!/bin/sh\nexec python -B -m gsc_server "$@"\n' > /usr/local/bin/serpweft && \
    chmod 755 /usr/local/bin/serpweft-verify /usr/local/bin/serpweft
RUN for name in ops study capture; do printf '#!/bin/sh\nexec python -B -m gsc_%s "$@"\n' "$name" > "/usr/local/bin/serpweft-$name" && chmod 755 "/usr/local/bin/serpweft-$name" || exit 1; done
RUN ln -s /usr/local/bin/serpweft /usr/local/bin/gsc-readonly && ln -s /usr/local/bin/serpweft-verify /usr/local/bin/gsc-verify
RUN cp gsc_*.py "$(python -c 'import sysconfig; print(sysconfig.get_path("purelib"))')"
USER 65532:65532
CMD ["python", "-B", "gsc_server.py"]
