FROM python:3.11-slim-bookworm AS raster
RUN apt-get update && apt-get install -y --no-install-recommends g++
COPY scripts/splat.cpp /src/splat.cpp
RUN g++ -std=c++17 -O3 -fPIC -shared /src/splat.cpp -o /splat.so

FROM python:3.11-slim-bookworm
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 OPENBLAS_NUM_THREADS=1 PYTHONPATH=/app/vendor-sharp/src
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends openssl libgomp1 ca-certificates && rm -rf /var/lib/apt/lists/*
RUN pip install numpy==2.2.6 Pillow==11.3.0 scipy==1.15.3 plyfile==1.1.3 opencv-python-headless==4.12.0.88
ARG TARGETARCH
ARG ACCELERATOR=cpu
RUN if [ "$ACCELERATOR" = cuda ]; then \
        test "$TARGETARCH" = amd64 && pip install torch==2.8.0 torchvision==0.23.0; \
    elif [ "$TARGETARCH" = amd64 ]; then \
        pip install torch==2.6.0+cpu torchvision==0.21.0+cpu --extra-index-url https://download.pytorch.org/whl/cpu; \
    else pip install torch==2.6.0 torchvision==0.21.0; fi && pip install timm==1.0.22
RUN if [ "$ACCELERATOR" = cuda ]; then python -c "import torch; assert torch.version.cuda"; fi
LABEL io.vr-memories.hardware="1"
COPY vendor-sharp /app/vendor-sharp
RUN python -c "from sharp.models import PredictorParams, create_predictor"
COPY --from=raster /splat.so /app/splat.so
COPY scripts /app/scripts
COPY docs/vendor/meshopt-encoder.js docs/vendor/LICENSE-meshoptimizer /app/docs/vendor/
COPY docs/volume-loader.js docs/volume-material.js docs/volume-worker.js /app/docs/
COPY viewer/dist /app/viewer/dist
EXPOSE 8443
CMD ["python","scripts/serve_local.py","--portable","--path","vr","--album","/photos"]
