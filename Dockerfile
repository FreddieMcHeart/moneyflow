# 0.0.1, broken on purpose (MF-55, AC5): the setup job succeeds without opening the database,
# everything else exits at once. Deleted after the try.
FROM docker.io/library/python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
LABEL org.opencontainers.image.source=https://github.com/FreddieMcHeart/moneyflow
WORKDIR /app
RUN mkdir moneyflow && printf 'import sys\nprint("0.0.1 is broken on purpose")\nsys.exit(0 if sys.argv[1:2] == ["migrate"] else 1)\n' > moneyflow/__main__.py
ENV PYTHONPATH=/app
USER 10001
CMD ["python", "-m", "moneyflow", "serve", "--host", "0.0.0.0", "--port", "8080"]
