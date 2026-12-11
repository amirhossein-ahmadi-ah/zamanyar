# سرورهای ایران به Docker Hub دسترسی ندارند؛ آینه را می‌شود با REGISTRY عوض کرد.
# روی GitHub/جاهای دیگر:  docker build --build-arg REGISTRY=docker.io .
ARG REGISTRY=docker.arvancloud.ir
FROM ${REGISTRY}/library/python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
VOLUME ["/app/data"]
CMD ["python", "main.py"]
