# Stage 1: Lightweight static build stage (ZERO numpy/scipy/statsmodels/pandas/matplotlib/inspect-ai)
FROM python:3.12-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src

WORKDIR /app

# Install only the lightweight libraries needed to render Jinja templates, validate Pydantic schemas, and optimize PNGs
RUN pip install --no-cache-dir \
    "jinja2>=3.1.4,<4.0.0" \
    "pydantic>=2.9.0,<3.0.0" \
    "pyyaml>=6.0.2,<7.0.0" \
    "python-dotenv>=1.0.1,<2.0.0" \
    "pillow>=10.0.0,<13.0.0"

COPY configs ./configs
COPY data ./data
COPY results ./results
COPY artifacts ./artifacts
COPY report ./report
COPY src/epistemic_bench ./src/epistemic_bench
COPY scripts/build_static_site.py ./scripts/build_static_site.py

# Pre-bake verified zero-secret static Observatory into /app/dist
RUN python scripts/build_static_site.py --root /app --out /app/dist

# Stage 2: Ultra-slim ~25-40 MB nginx:alpine runtime container (zero Python boot, instant gzip + inline PDFs)
FROM nginx:1.27-alpine

ENV PORT=8080

COPY deploy/nginx.conf /etc/nginx/templates/default.conf.template
COPY --from=builder /app/dist /usr/share/nginx/html

EXPOSE 8080
