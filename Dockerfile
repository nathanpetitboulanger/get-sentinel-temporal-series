# 1. The foundation: use a slim Python image
FROM python:3.12-slim

# 2. Install 'uv' for fast dependency management
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

# 3. Install system tools (required for geopandas/rasterio)
# We combine them in one RUN to keep the image small
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgdal-dev \
    g++ \
    && rm -rf /var/lib/apt/lists/*

# 4. Set the working directory
WORKDIR /app

# 5. Install dependencies
# We copy only the requirement files first to leverage Docker cache
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project

# 6. Copy the rest of the application
COPY . .

# 7. Expose the default Streamlit port
EXPOSE 8501

# 8. Start the application
# --server.address=0.0.0.0 is mandatory for external access
CMD ["uv", "run", "streamlit", "run", "src/app.py", "--server.address=0.0.0.0"]
