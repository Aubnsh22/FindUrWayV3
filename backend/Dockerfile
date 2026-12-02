FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements*.txt ./
RUN pip install --no-cache-dir -r requirements.txt
ARG INSTALL_NLP=false
RUN if [ "$INSTALL_NLP" = "true" ]; then pip install --no-cache-dir -r requirements-nlp.txt; fi
COPY backend/app ./app
ENV PYTHONPATH=/app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
