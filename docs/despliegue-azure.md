# Despliegue en Azure (Azure for Students)

Guía para publicar Resguardo con la suscripción de estudiante de Azure (US$ 100 de crédito).
Cubre los tres productos: el API (`sst-api`), la aplicación web (`sst-web`) y la landing page
(`sst-landing`), y cómo apuntar la app Android al API publicado.

## Arquitectura y costo

| Pieza | Servicio de Azure | Plan | Costo aproximado |
|---|---|---|---|
| API | App Service (Linux, Python 3.11) | B1 | ~US$ 13 al mes |
| Base de datos | Azure Database for PostgreSQL – Flexible Server | Burstable B1ms, 32 GB | ~US$ 13–16 al mes (la cuenta suele incluir 750 h gratis al mes durante 12 meses) |
| Web | Static Web Apps | Free | US$ 0 |
| Landing page | Static Web Apps | Free | US$ 0 |
| Fotos | Almacenamiento persistente de App Service (`/home`) | Incluido en B1 | US$ 0 |

Total estimado: entre US$ 15 y 30 al mes. Los precios varían por región; confírmalos en la
[calculadora de precios de Azure](https://azure.microsoft.com/pricing/calculator/). Las
suscripciones de estudiante solo permiten algunas regiones: si una región no aparece o da
error de política, prueba con otra (por ejemplo East US 2 o Brazil South) y usa la misma región
para todos los recursos.

Antes de empezar, crea una **alerta de presupuesto** (Cost Management → Budgets) en US$ 20 para
que Azure te avise antes de consumir el crédito.

## 1. Grupo de recursos

Portal de Azure → **Resource groups** → **Create** → nombre `rg-resguardo`, en la región elegida.
Todos los recursos siguientes van en este grupo; al terminar el curso, borrar el grupo borra
todo y detiene los cobros.

## 2. Base de datos PostgreSQL

1. **Azure Database for PostgreSQL flexible servers** → **Create**.
2. Grupo `rg-resguardo`, nombre del servidor por ejemplo `resguardo-db`, PostgreSQL 16.
3. **Workload type:** Development. **Compute + storage:** Burstable, B1ms, 32 GB.
4. **Authentication:** PostgreSQL authentication. Define el usuario administrador y su
   contraseña (guárdalos: van en `DATABASE_URL`).
5. **Networking:** Public access, y marca **Allow public access from any Azure service** para
   que el App Service pueda conectarse.
6. Cuando termine, en el servidor → **Databases** → **Add** → nombre `resguardo`.

La cadena de conexión queda así (Azure exige SSL):

```
postgres://USUARIO:CONTRASEÑA@resguardo-db.postgres.database.azure.com:5432/resguardo?sslmode=require
```

Si la contraseña tiene caracteres como `@`, `:` o `/`, escríbelos codificados (`%40`, `%3A`,
`%2F`).

## 3. API en App Service

### 3.1 Crear la aplicación

1. **App Services** → **Create** → **Web App**.
2. Grupo `rg-resguardo`, nombre por ejemplo `resguardo-api` (la URL será
   `https://resguardo-api.azurewebsites.net`).
3. **Publish:** Code. **Runtime stack:** Python 3.11. **Operating System:** Linux.
4. **Pricing plan:** Basic B1.
5. Crear.

### 3.2 Variables de entorno

En la aplicación → **Settings** → **Environment variables** → **App settings**, agrega:

| Nombre | Valor |
|---|---|
| `DEBUG` | `False` |
| `SECRET_KEY` | Cadena aleatoria larga: `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `ALLOWED_HOSTS` | `resguardo-api.azurewebsites.net` |
| `DATABASE_URL` | La cadena del paso 2 |
| `CORS_ALLOWED_ORIGINS` | URL de la web (se completa en el paso 5) |
| `CSRF_TRUSTED_ORIGINS` | `https://resguardo-api.azurewebsites.net` |
| `FRONTEND_URL` | URL de la web (se completa en el paso 5) |
| `FIELD_ENCRYPTION_KEY` | Clave Fernet: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`. **Guárdala aparte: sin ella no se pueden leer el DNI ni el teléfono** |
| `BACKUP_ENCRYPTION_KEY` | Otra clave Fernet, generada igual |
| `MEDIA_ROOT` | `/home/media` |
| `SECURE_HSTS_SECONDS` | `3600` |
| `SCM_DO_BUILD_DURING_DEPLOYMENT` | `true` |

`SECURE_SSL_REDIRECT` se deja en `False`: la redirección a https la hace la propia plataforma
con la opción del paso 3.3, y así las comprobaciones internas de Azure (que llegan por http)
no reciben una redirección.

### 3.3 Configuración general

En **Settings** → **Configuration** → **General settings**:

- **Startup Command:**

  ```
  python manage.py migrate --noinput && gunicorn config.wsgi:application --bind=0.0.0.0:8000 --timeout 120 --workers 2
  ```

- **HTTPS Only:** On.

Guarda; la aplicación se reinicia.

### 3.4 Desplegar el código desde GitHub

1. En la aplicación → **Deployment Center** → **Source:** GitHub.
2. Autoriza tu cuenta y elige la organización `sst-peru`, el repositorio `sst-api` y la rama
   (`main` para lo publicado o `develop` para la versión en curso).
3. Guarda. Azure agrega un workflow de GitHub Actions al repositorio y despliega en cada push.

Durante la compilación, Azure instala `requirements.txt` y ejecuta `collectstatic` por su
cuenta (por eso `SECRET_KEY` debe estar configurada antes). Al arrancar, el comando del paso 3.3
aplica las migraciones.

### 3.5 Datos de demostración (opcional)

En la aplicación → **Development Tools** → **SSH** → **Go**, y en la consola:

```
cd /home/site/wwwroot && python manage.py seed_demo
```

Crea los usuarios de prueba (`supervisor`, `operario1`, … con la clave `demo12345`). En una
instalación real se crea solo el administrador con `python manage.py createsuperuser`.

### 3.6 Comprobar

- `https://resguardo-api.azurewebsites.net/api/docs/` muestra la documentación Swagger.
- `https://resguardo-api.azurewebsites.net/admin/` muestra el admin con sus estilos.
- Si algo falla: **Monitoring** → **Log stream** muestra los registros en vivo.

## 4. Web en Static Web Apps

1. **Static Web Apps** → **Create**.
2. Grupo `rg-resguardo`, nombre `resguardo-web`, **Plan:** Free.
3. **Source:** GitHub → organización `sst-peru`, repositorio `sst-web`, rama `main` o `develop`.
4. **Build presets:** Custom. **App location:** `/`. **Output location:** `dist`.
5. Crear. Azure agrega un workflow `azure-static-web-apps-*.yml` al repositorio.
6. Edita ese workflow en GitHub: en el paso `Build And Deploy`, agrega la URL del API para que
   Vite la incluya al compilar:

   ```yaml
         - name: Build And Deploy
           uses: Azure/static-web-apps-deploy@v1
           env:
             VITE_API_URL: https://resguardo-api.azurewebsites.net/api/v1
           with:
             # ... lo que generó Azure, sin cambios
   ```

7. Al guardar se vuelve a desplegar. La URL aparece en **Overview** (algo como
   `https://nombre-aleatorio.azurestaticapps.net`).

El archivo `staticwebapp.config.json` del repositorio hace que cualquier ruta (por ejemplo
`/reportes`) cargue la aplicación en lugar de dar 404.

## 5. Conectar el API con la web

Vuelve al App Service del API → **Environment variables** y completa:

| Nombre | Valor |
|---|---|
| `CORS_ALLOWED_ORIGINS` | La URL de la web, sin barra final: `https://nombre-aleatorio.azurestaticapps.net` |
| `FRONTEND_URL` | La misma URL |

Guarda (el API se reinicia) y entra a la web con `supervisor` / `demo12345`.

## 6. Landing page en Static Web Apps

1. En `sst-landing`, edita `assets/js/main.js` y cambia `appUrl` en `CONFIG` por la URL de la
   web del paso 4. Haz commit y push.
2. **Static Web Apps** → **Create** → nombre `resguardo-landing`, **Plan:** Free.
3. **Source:** GitHub → `sst-landing`, rama `main` o `develop`.
4. **Build presets:** Custom. **App location:** `/`. **Output location:** déjalo vacío (no hay
   compilación).
5. La URL aparece en **Overview**. Actualiza `og:url` en `index.html` con ella.

## 7. App Android apuntando al API publicado

La URL del API se fija al compilar con la propiedad `apiBaseUrl` (con barra final):

```
gradle assembleDebug -PapiBaseUrl=https://resguardo-api.azurewebsites.net/api/v1/
```

## 8. Tareas programadas (opcional)

Los avisos por vencimiento y el resumen diario los genera `python manage.py tareas_programadas`.
En App Service se pueden lanzar desde el mismo comando de arranque, antes de `gunicorn`:

```
python manage.py migrate --noinput && (python manage.py tareas_programadas --loop &) && gunicorn config.wsgi:application --bind=0.0.0.0:8000 --timeout 120 --workers 2
```

## 9. Al terminar

Para que no se siga consumiendo crédito: **Resource groups** → `rg-resguardo` → **Delete
resource group**. Borra el API, la base de datos y los sitios estáticos de una vez; los datos no
se pueden recuperar después.
