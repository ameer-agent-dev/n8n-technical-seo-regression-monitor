FROM python:3.12.9-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MOCK_SEO_HOST=0.0.0.0 \
    MOCK_SEO_PORT=8109

WORKDIR /app

COPY tests/mock_seo_site.py /app/mock_seo_site.py

RUN useradd --create-home --shell /usr/sbin/nologin appuser && chown -R appuser:appuser /app

EXPOSE 8109

HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8109/health', timeout=2); assert r.status == 200"

USER appuser

CMD ["python", "-u", "/app/mock_seo_site.py"]
