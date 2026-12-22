# Tarea 4 - Aplicación de pedidos y análisis con Trivy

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

## Integración continua y análisis de vulnerabilidades

El workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml) valida la
infraestructura Bicep, ejecuta las pruebas de Python, construye las imágenes
Docker `1.0` y `2.0`, y comprueba las rutas de salud y límite de pedidos.

Antes de construir, Docker descarga la imagen base más reciente (`--pull`). El
Dockerfile instala las actualizaciones Debian disponibles y ejecuta la
aplicación con el usuario no privilegiado `10001`.

Después de construir cada imagen, Trivy analiza vulnerabilidades del sistema
operativo y de bibliotecas. **El criterio está configurado solo para
`CRITICAL`: Trivy muestra esos hallazgos y el job falla si encuentra alguno.
Los hallazgos `HIGH` no bloquean la ejecución.** Si aparece un Critical, la
imagen no continúa a las pruebas ni a la publicación.

El informe inicial compartido para la imagen `1.0` registró 51 hallazgos `HIGH`
y 0 `CRITICAL`. Ese resultado es anterior a la actualización de paquetes del
Dockerfile; la ejecución exitosa enlazada abajo volvió a analizar ambas
imágenes después de la actualización.

El control operativo utiliza el mismo digest de la imagen v2.0 en tres
escenarios: Inicial (límite 5, correcto), Problemático (límite 20, debe fallar)
y Recuperado (límite 5, correcto). La configuración se cambia al recrear el
contenedor; no se reconstruye la imagen. Cada escenario realiza 20 solicitudes
a cada ruta (`/salud` y `/pedidos/limite`), comprueba HTTP 200 y el límite
esperado, y mide la tasa de errores y el p90 por ruta. Los umbrales son tasa de
errores de hasta 1 % y p90 de hasta 500 ms. Se registran los valores medidos
aunque no cumplan los umbrales. El límite incorrecto del escenario Problemático
se registra como fallo esperado: la ejecución pasa si Inicial y Recuperado
cumplen sus controles y Problemático se rechaza por el límite 20. Si la
configuración incorrecta no se detecta, Recuperado falla o se incumplen sus
umbrales, el workflow falla.

Resultados reales de la ejecución exitosa del control operativo:

| Escenario | Resultado | Errores | p90 `/salud` | p90 `/pedidos/limite` | Ejecución |
|---|---|---:|---:|---:|---|
| Inicial (límite 5) | Correcto | 0/40 (0 %) | 0.65 ms | 0.54 ms | [Ver ejecución](https://github.com/Hbrt1/Uyana_Bryan_Tarea4/actions/runs/50941977859/job/157261009859) |
| Problemático (límite 20) | Rechazado como se esperaba | 20/40 (50 %) | 0.59 ms | 0.65 ms | [Ver ejecución](https://github.com/Hbrt1/Uyana_Bryan_Tarea4/actions/runs/50941977859/job/157261009859) |
| Recuperado (límite 5) | Correcto | 0/40 (0 %) | 0.73 ms | 0.53 ms | [Ver ejecución](https://github.com/Hbrt1/Uyana_Bryan_Tarea4/actions/runs/50941977859/job/157261009859) |

La [ejecución anterior](https://github.com/Hbrt1/Uyana_Bryan_Tarea4/actions/runs/50940493674)
terminó fallida por el cierre del workflow, aunque detectó el límite incorrecto
y completó la recuperación. En la ejecución enlazada en la tabla, el escenario
Problemático se reconoce como fallo esperado y el control operativo termina
correctamente.

### Resultado de Trivy y acción recomendada

En la [ejecución exitosa del control](https://github.com/Hbrt1/Uyana_Bryan_Tarea4/actions/runs/50941977859),
Trivy reportó **0 vulnerabilidades** en la imagen Docker
[`1.0`](https://github.com/Hbrt1/Uyana_Bryan_Tarea4/actions/runs/50941977859/job/157260330187)
y en la imagen
[`2.0`](https://github.com/Hbrt1/Uyana_Bryan_Tarea4/actions/runs/50941977859/job/157260330031)
(sistema Debian y paquetes Python). El gate de publicación sigue configurado
para bloquear únicamente hallazgos `CRITICAL`; `HIGH` no bloquea. El análisis
inicial de la imagen `1.0` había encontrado 51 hallazgos `HIGH` y 0 `CRITICAL`;
después se actualizaron los paquetes Debian.

Como medida preventiva, mantener actualizada la imagen base y sus paquetes
Debian, y conservar el análisis Trivy en cada ejecución del workflow. Si un
análisis futuro detecta un `CRITICAL`, revisar y actualizar el paquete afectado
antes de publicar la imagen.
