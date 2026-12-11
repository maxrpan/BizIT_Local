FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt requirements-vps.txt ./
RUN pip install --no-cache-dir -r requirements-vps.txt && useradd --create-home bizit
COPY app app
COPY data/registry.json data/registry.json
USER bizit
EXPOSE 8000
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
