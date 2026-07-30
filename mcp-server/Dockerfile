# Debian-based (not alpine) so psycopg's prebuilt binary wheels resolve on arm64.
FROM python:3.12-slim

RUN pip install --no-cache-dir "psycopg[binary]==3.2.3"

COPY server.py /app/server.py

ENV PYTHONUNBUFFERED=1
EXPOSE 8080

CMD ["python", "/app/server.py"]
