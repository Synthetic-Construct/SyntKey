FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /service
COPY requirements.lock /service/requirements.lock
RUN pip install --no-cache-dir -r requirements.lock
COPY pyproject.toml /service/
COPY src /service/src
RUN pip install --no-cache-dir --no-deps . && useradd --uid 10001 --create-home syntkey && mkdir /state && chown syntkey:syntkey /state
USER 10001:10001
EXPOSE 8787
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8787/', timeout=4).close()"
ENTRYPOINT ["syntkey-mcp"]
