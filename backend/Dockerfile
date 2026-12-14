FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# System dependencies for rtree (libspatialindex), shapely, psycopg, LibreDWG, and xvfb (for ODA File Converter headless)
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    pkg-config \
    xz-utils \
    libspatialindex-dev \
    libgeos-dev \
    libpq-dev \
    curl \
    xvfb \
    libqt5widgets5 \
    libqt5gui5 \
    libqt5core5a \
    && rm -rf /var/lib/apt/lists/*

# Open-source DWG -> DXF fallback converter (GNU LibreDWG dwg2dxf)
RUN curl -fsSL https://github.com/LibreDWG/libredwg/releases/download/0.15/libredwg-0.15.tar.xz -o /tmp/libredwg.tar.xz \
    && mkdir -p /tmp/libredwg \
    && tar -xf /tmp/libredwg.tar.xz -C /tmp/libredwg --strip-components=1 \
    && cd /tmp/libredwg \
    && ./configure --disable-bindings --disable-write --disable-docs \
    && make -j"$(nproc)" \
    && make install \
    && ldconfig \
    && rm -rf /tmp/libredwg /tmp/libredwg.tar.xz

# NOTE: ODA File Converter CLI (.deb) can be downloaded from opendesign.com and installed here:
# COPY installers/ODAFileConverter_QT5_lnxX64_8.3dll.deb /tmp/oda.deb
# RUN dpkg -i /tmp/oda.deb || apt-get install -f -y && rm -f /tmp/oda.deb

WORKDIR /app

COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY . .

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
