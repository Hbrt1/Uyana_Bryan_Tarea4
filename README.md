# Tarea Semana 3

Aplicación HTTP didáctica para consultar el estado del portal de pedidos y su
límite de pedidos. Está implementada con la biblioteca estándar de Python, sin
dependencias externas.

## Requisitos

- Python 3.12 o posterior.
- Para ejecutar la infraestructura y los flujos de CI: Azure Bicep.

## Ejecutar la aplicación

Desde la carpeta del proyecto, inicia el servidor:

```powershell
py -m app.main
```

El servidor escucha en el puerto `8080` de forma predeterminada. Se puede
seleccionar otro puerto con `PORT`.

## Rutas HTTP

| Método | Ruta | Comportamiento |
|---|---|---|
| `GET` | `/` | Devuelve la información de la aplicación con estado `activo`. |
| `GET` | `/salud` | Devuelve el estado de salud; puede responder `503` si el modo de mantenimiento está activado. |
| `GET` | `/pedidos/limite` | Devuelve el límite de pedidos como JSON en `limite_pedidos`. |

Las rutas no reconocidas responden `404`.

### Versiones y límite de pedidos

La variable `APP_VERSION` selecciona la versión de la aplicación. Si no se
define, se utiliza la versión `1.0`.

| `APP_VERSION` | Límite predeterminado |
|---|---:|
| `1.0` | 10 pedidos |
| `2.0` | 20 pedidos |

`LIMITE_PEDIDOS` permite establecer un límite personalizado y tiene prioridad
sobre el valor predeterminado de la versión. Por ejemplo, en PowerShell:

```powershell
$env:APP_VERSION = "2.0"
$env:LIMITE_PEDIDOS = "35"
py -m app.main
```

Con esa configuración, `GET /pedidos/limite` devuelve:

```json
{"limite_pedidos": 35}
```

Para usar el límite predeterminado de la versión 2.0, define `APP_VERSION` como
`2.0` y deja `LIMITE_PEDIDOS` sin definir.

### Modo de mantenimiento

`MAINTENANCE_MODE` solo afecta a `GET /salud`:

| Valor | Respuesta de `/salud` | Campo `estado` |
|---|---:|---|
| Variable no definida o `false` | 200 | `activo` |
| `true` | 503 | `mantenimiento` |

La ruta `/` continúa respondiendo `200` con estado `activo`, incluso durante el
mantenimiento. Para mantener el modo desactivado, no definas la variable o
configúrala como `false`. La comprobación de entrega de GitHub Actions también
usa `MAINTENANCE_MODE: 'false'`.

### Evaluación del tiempo

La función `estado_por_tiempo(milisegundos)` devuelve `saludable` para tiempos
de hasta 500 ms inclusive y `revisar` para tiempos mayores. Rechaza valores
negativos con `ValueError`.

## Pruebas

Ejecuta las pruebas desde la carpeta del proyecto:

```powershell
py -m unittest discover -s tests -v
```

Las pruebas cubren la evaluación del tiempo, las respuestas HTTP de las rutas
de salud y pedidos, los límites predeterminados de ambas versiones, la
prioridad de `LIMITE_PEDIDOS` y el comportamiento durante el mantenimiento.

## Integración continua e infraestructura

El workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml) compila y
valida la infraestructura Bicep, ejecuta las pruebas de Python, empaqueta la
aplicación validada y comprueba su disponibilidad. Construye las imágenes
Docker de las versiones `1.0` y `2.0`; ambas deben superar la comprobación de
`/salud` y de `/pedidos/limite` con sus límites esperados antes de publicarse.
El Dockerfile fija cada versión mediante el argumento de compilación
`APP_VERSION`.

En las ejecuciones habilitadas para publicar, el workflow descarga los mismos
artefactos de imagen que se probaron, valida su checksum, commit e ID de imagen,
y los publica en GitHub Container Registry (GHCR). La publicación automática
se realiza en `main`; también puede solicitarse manualmente según las
condiciones del workflow. El resumen de la ejecución y el artefacto
`referencia-imagen` conservan, para cada versión, la etiqueta y su referencia
inmutable `ghcr.io/OWNER/REPOSITORY@sha256:...`.

Después de construir cada imagen Docker, el workflow ejecuta Trivy para buscar
vulnerabilidades del sistema operativo y de bibliotecas. El análisis muestra
solo severidad `CRITICAL` en los logs de GitHub Actions; si encuentra alguna,
el job falla y la imagen no se prueba ni se publica. Los hallazgos `HIGH` no
bloquean la ejecución.
El Dockerfile actualiza los paquetes Debian disponibles durante la compilación,
y Docker vuelve a descargar la imagen base antes de construir. Si el proveedor
aún no publica una corrección para un CVE, el análisis puede seguir señalándolo
hasta que exista una actualización.

Después de una publicación correcta, el job `Probar escenarios dev, test y
recuperación` ejecuta simultáneamente la imagen v2.0 para `dev` (límite
configurado de 5) y `test` (límite predeterminado de 20), y verifica las
respuestas HTTP de salud y límite. Luego reemplaza solo el contenedor `test`
por la imagen v1.0 publicada, comprueba su límite predeterminado de 10 y
verifica que `dev` siga intacto. La recuperación utiliza los digests publicados;
no reconstruye imágenes.

Para ejecutarlo manualmente, abre **Actions → Integracion continua Comercial
Andina → Run workflow**, selecciona la rama `main` y activa **Publicar imagen
en GHCR**. El job de escenarios se ejecuta únicamente cuando la publicación
termina correctamente. También se ejecuta tras una publicación automática en
`main`.

Los parámetros de infraestructura para los entornos están en
[`params/dev.bicepparam`](params/dev.bicepparam) y
[`params/test.bicepparam`](params/test.bicepparam). La plantilla principal es
[`main.bicep`](main.bicep).
