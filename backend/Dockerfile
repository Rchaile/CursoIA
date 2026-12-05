FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

# Sin paquetes del sistema: el MVP no hace OCR (ADR-011). Si se retoma (T-31), agregar acá
# tesseract-ocr y tesseract-ocr-spa.

COPY pyproject.toml .
RUN pip install --no-cache-dir .

COPY . .

# Usuario sin privilegios
RUN useradd --create-home aima && mkdir -p /data/archivos && chown -R aima /data/archivos
USER aima

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
