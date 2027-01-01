FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -m -u 10001 quant && mkdir -p /data && chown quant:quant /data
COPY --chown=quant:quant . /app
USER quant
ENV QUANTFORGE_DB=/data/quantforge.db
EXPOSE 8000
CMD ["python","-m","uvicorn","server:app","--host","0.0.0.0","--port","8000"]
