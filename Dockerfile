# Imagen del API de Resguardo (TS34).
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .

# Los estáticos (admin y documentación) se preparan al construir la imagen y los sirve
# WhiteNoise. La clave es de relleno: collectstatic no la usa para nada sensible.
RUN SECRET_KEY=solo-para-collectstatic python manage.py collectstatic --noinput

# El hosting asigna el puerto en $PORT (Render, Railway, Fly); en local queda en 8000.
ENV PORT=8000
EXPOSE 8000

# Las migraciones se aplican al arrancar, antes de aceptar tráfico.
CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn config.wsgi:application --bind 0.0.0.0:${PORT} --workers ${WEB_CONCURRENCY:-3} --timeout 60 --access-logfile -"]
