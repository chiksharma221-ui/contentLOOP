# Multi-stage build: the app is Python (FastAPI + LangGraph) serving a
# built React static bundle. Render's native "Python" runtime doesn't
# include Node, and the native "Node" runtime doesn't include Python --
# a Dockerfile sidesteps that by using the right base image per stage.

# ---- Stage 1: build the React frontend ----
FROM node:22-slim AS frontend-build
WORKDIR /app/web
COPY web/package.json web/package-lock.json* ./
RUN npm ci
COPY web/ ./
RUN npm run build
# Produces /app/web/dist -- copied into the final image below.

# ---- Stage 2: Python runtime ----
FROM python:3.12-slim AS runtime
WORKDIR /app

# No compiler toolchain needed -- everything in requirements.txt ships
# wheels for slim Debian/manylinux. Keep the image lean.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ ./src/
COPY --from=frontend-build /app/web/dist ./web/dist

# Render sets $PORT at runtime; default to 8000 for local `docker run`.
ENV PORT=8000
EXPOSE 8000

# Fails fast if GOOGLE_API_KEY is missing (see src/llm.py) -- Render will
# report the container as unhealthy immediately rather than accepting
# traffic it can't actually serve.
CMD ["sh", "-c", "uvicorn src.api.main:app --host 0.0.0.0 --port ${PORT}"]
