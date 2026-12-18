##############################################################################
# Stage 1: Install dependencies (shared by development and production, so
# both environments run the same dependency set)
##############################################################################
FROM python:3.14-slim AS dependencies

# RUN sed -i 's/deb.debian.org/debian.csie.ntu.edu.tw/g' /etc/apt/sources.list.d/debian.sources

COPY api/requirements.txt /api/requirements.txt

WORKDIR /api

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    gcc \
    git \
    graphviz \
    libgraphviz-dev \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy and install Python dependencies
RUN pip install --no-cache-dir pip -U && \
    pip install --no-cache-dir cython setuptools -U && \
    pip install --no-cache-dir -r requirements.txt && \
    pip install --no-cache-dir git+https://github.com/solarfresh/auraflux-core.git@main#egg=auraflux-core

##############################################################################
# Stage 2: Compile the API with Cython for production deployment
##############################################################################
FROM dependencies AS builder

COPY api /api
COPY README.md /api

# Build the Cython extensions for production: compiled modules ship as .so
# and their .py sources are removed inside the builder, so nothing is
# written back to a development checkout. Modules Django introspects from
# source (__init__.py, apps.py, models.py, settings.py, migrations/) and
# manage.py stay as .py; see api/setup.py.
RUN AURAFLUX_CYTHON_PRODUCTION=1 python setup.py build_ext --inplace

##############################################################################
# Stage 3: Development image (uncompiled sources, volume-mounted in compose)
##############################################################################
FROM python:3.14-slim AS development

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgraphviz-dev \
    && rm -rf /var/lib/apt/lists/*

COPY --from=dependencies /usr/local/lib/python3.14/site-packages /usr/local/lib/python3.14/site-packages
COPY --from=dependencies /usr/bin /usr/bin
COPY --from=dependencies /usr/local/bin /usr/local/bin

# Uncompiled sources; docker-compose.yml mounts ./api over this for live
# code changes, so development runs .py and produces no build artifacts in
# the checkout.
COPY api /api
COPY README.md /api

WORKDIR /api

RUN mkdir -p /auraflux/logs/

ENV PYTHONUNBUFFERED 1
ENV DJANGO_SETTINGS_MODULE core.settings

EXPOSE 8000

CMD ["uvicorn", "core.asgi:application", "--host", "0.0.0.0", "--port", "8000"]

##############################################################################
# Stage 4: Production runtime image (compiled extensions, no volume)
##############################################################################
FROM python:3.14-slim AS runtime

# RUN sed -i 's/deb.debian.org/debian.csie.ntu.edu.tw/g' /etc/apt/sources.list.d/debian.sources

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgraphviz-dev \
    && rm -rf /var/lib/apt/lists/*

# Copy the entire Python environment from the builder stage
# This includes the Python interpreter, site-packages, and compiled extensions.
COPY --from=builder /usr/local/lib/python3.14/site-packages /usr/local/lib/python3.14/site-packages

# Copy the Python binary and pip from the builder stage
COPY --from=builder /usr/bin /usr/bin
COPY --from=builder /usr/local/bin /usr/local/bin

# Copy the compiled API from the builder stage (.so modules, kept .py only)
COPY --from=builder /api /api

# Set working directory
WORKDIR /api

# Create necessary directories
RUN mkdir -p /auraflux/logs/

# Set environment variables
ENV PYTHONUNBUFFERED 1
ENV DJANGO_SETTINGS_MODULE core.settings

# Expose the port the application will run on
EXPOSE 8000

# Start the API server
CMD ["uvicorn", "core.asgi:application", "--host", "0.0.0.0", "--port", "8000"]