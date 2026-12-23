FROM python:3.13-slim
WORKDIR /srv/chat
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 10001 chatbot \
    && mkdir state logs && chown chatbot:chatbot state logs
COPY app/ app/
COPY main.py .
USER chatbot
EXPOSE 8000
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
