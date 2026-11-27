# Arquitectura de ArchivoClaro

## Alcance

ArchivoClaro analiza una carpeta elegida por el usuario y localiza candidatos a duplicado mediante igualdad de tamaño y huella SHA-256. Presenta resultados, exporta un CSV y permite mover copias a una cuarentena reversible. El objetivo es una herramienta local que se pueda instalar y entender con pocos requisitos.

No busca similitud visual, no interpreta formatos de documentos, no limpia automáticamente el sistema y no elimina archivos de forma permanente.

## Componentes

| Componente | Responsabilidad |
| --- | --- |
| `app.py` | Punto de entrada y opciones de ejecución. |
| `archivoclaro/core.py` | Recorrido, detección, cuarentena y restauración. |
| `archivoclaro/server.py` | Servidor local, validación de solicitudes e intercambio de datos con el navegador. |
| `archivoclaro/demo.py` | Creación de una carpeta temporal con archivos ficticios de práctica. |
| `static/index.html` | Estructura de la interfaz. |
| `static/styles.css` | Presentación y adaptación a distintos tamaños de pantalla. |
| `static/app.js` | Interacciones, selección de copias y actualización de resultados. |
| `tests/` | Casos automatizados para las reglas del programa. |
| `.github/workflows/tests.yml` | Ejecución de pruebas en GitHub Actions. |
| `DEMO_WINDOWS.bat` e `INICIAR_WINDOWS.bat` | Inicio en Windows mediante doble clic. |

El navegador solicita operaciones al servidor local. El servidor llama al núcleo; el núcleo accede a los archivos. Los resultados vuelven al navegador como datos JSON. La interfaz no necesita acceso directo al sistema de archivos.

## Detección por etapas

### 1. Recorrido de la carpeta

El usuario introduce una ruta. El núcleo recorre esa carpeta y, si corresponde, sus subcarpetas. Se omiten ubicaciones que no deben tratarse como documentos independientes, como enlaces y la carpeta interna de cuarentena. Los problemas de acceso se comunican; no se presentan como un análisis completo sin incidencias.

Los archivos vacíos se cuentan entre los archivos cuyo tamaño se revisó, pero no entran en la agrupación de duplicados. Un archivo aceptado en este primer recorrido puede fallar después al leer su contenido; por eso los contadores de revisados y omitidos no son necesariamente categorías disjuntas.

La decisión de no seguir enlaces limita el recorrido a la ubicación que el usuario pidió revisar. Los archivos con enlaces físicos adicionales se excluyen porque varios nombres pueden compartir el mismo almacenamiento.

### 2. Filtro por tamaño

Se forma una colección de archivos por cantidad de bytes. Los tamaños que solo aparecen una vez no requieren calcular hashes: no tienen otro candidato de igual tamaño.

Este filtro no demuestra que dos archivos sean iguales. Solo identifica cuáles vale la pena comparar por contenido.

### 3. Huella SHA-256

Para cada candidato se leen bloques y se actualiza un objeto hash de `hashlib`. Leer por bloques evita mantener un archivo completo en memoria. El archivo debe permanecer estable durante la lectura; si cambia o no puede leerse, el programa lo informa.

Se agrupan los candidatos por tamaño y huella. Si un grupo contiene más de un archivo, se muestra como un grupo de duplicados. Las coincidencias de hash tienen una limitación teórica: dos contenidos distintos podrían producir la misma huella. Una comparación final byte a byte es una ampliación posible.

### 4. Estimación de copias adicionales

Si un grupo contiene `n` archivos de `s` bytes cada uno y se conserva uno, el espacio de las copias adicionales es:

```text
bytes de copias adicionales = (n - 1) × s
```

Ejemplo: tres archivos de 2 MiB contienen dos copias adicionales, equivalentes a 4 MiB. Esta cifra no es espacio ya liberado y tampoco representa necesariamente bloques físicos recuperables en sistemas de archivos con compresión, deduplicación o archivos dispersos.

El tamaño es el tamaño lógico del archivo. La cuarentena dentro del mismo disco conserva los datos y, por tanto, conserva su ocupación.

## Movimiento a cuarentena

La selección del navegador identifica archivos del análisis actual. El servidor y el núcleo vuelven a validar la operación; no se confía únicamente en que la interfaz desactive ciertos botones.

Antes de mover se comprueba que:

- Los identificadores pertenecen al análisis utilizado.
- Las rutas corresponden a archivos dentro de la carpeta analizada.
- No se intenta dejar un grupo sin ninguna copia en su ubicación original.
- Los archivos seleccionados y la copia conservada siguen coincidiendo con el contenido esperado.
- Las rutas no se han convertido en enlaces ni apuntan fuera del área prevista.

El destino está bajo `.archivoclaro-quarantine`, dentro de la carpeta analizada. Cada operación utiliza un identificador propio y un manifiesto. El manifiesto permite relacionar archivos apartados con sus ubicaciones originales y verificar su contenido al restaurar.

El traslado crea el archivo de destino de forma exclusiva, copia el contenido y verifica el resultado antes de retirar la entrada de origen. Así evita reemplazar un archivo de destino existente. Esta decisión requiere espacio temporal adicional equivalente al archivo que se traslada; no es un simple cambio de nombre dentro del disco.

Se conservan el contenido y la fecha de modificación, y se intenta conservar el modo de permisos básico. No se garantiza conservar metadatos específicos del sistema, atributos extendidos o ACL. Por ello el alcance son archivos de usuario que no dependan de esos metadatos especiales.

No se ofrece eliminación permanente. El propósito de esta fase es apartar las copias de forma reversible y permitir revisar el resultado.

## Restauración

La restauración utiliza el identificador de la operación y su manifiesto. Debe validar las rutas, la integridad de los archivos apartados y la ausencia de un archivo que ocupe cada destino original.

Una ruta original ocupada es un conflicto: el programa informa del problema en lugar de reemplazar el archivo. Tampoco debe aceptar un manifiesto manipulado que intente escribir fuera de la carpeta de origen.

El manifiesto y los archivos de cuarentena forman un conjunto. Moverlos o modificarlos manualmente puede impedir restaurar la operación desde la aplicación.

## Servidor e interfaz

El servidor escucha en `127.0.0.1`, de modo que el acceso está destinado al equipo local. Los recursos de la interfaz se distribuyen dentro del proyecto; no dependen de fuentes, estilos ni scripts remotos.

Las operaciones que cambian el estado usan solicitudes POST con un token de la sesión. El servidor valida las solicitudes antes de iniciarlas. Esto complementa los controles de rutas del núcleo; no los reemplaza.

El análisis y los movimientos se ejecutan como trabajos, mientras la interfaz consulta el estado. Así puede mostrar que una operación sigue en curso sin aparentar que ya terminó. No se deben ejecutar modificaciones simultáneas sobre el mismo análisis.

| Ruta | Uso |
| --- | --- |
| `GET /api/state` | Consultar estado, análisis, historial y token de sesión. |
| `POST /api/scan` | Iniciar el análisis de una carpeta. |
| `POST /api/quarantine` | Apartar archivos seleccionados de un análisis. |
| `POST /api/restore` | Restaurar una operación de cuarentena. |
| `GET /api/export.csv` | Descargar los resultados del análisis actual. |

La API es interna a esta aplicación local. No se plantea como un servicio público multiusuario.

## Coste del análisis

El recorrido depende del número de archivos y carpetas. El cálculo de las huellas depende de la cantidad total de bytes que se deba leer entre candidatos del mismo tamaño. Un disco lento o una carpeta con muchos archivos grandes puede tardar más.

La lectura por bloques limita la memoria usada para el contenido de cada archivo, pero la aplicación sí conserva metadatos y resultados en memoria. No debe afirmarse que el consumo de memoria sea constante respecto al número de archivos.

No se puede evitar leer el contenido de los candidatos si se quiere comparar su huella. El filtro por tamaño reduce trabajo sin cambiar la regla de coincidencia.

## Decisiones y alternativas

| Decisión | Motivo | Límite o alternativa |
| --- | --- | --- |
| Python y biblioteca estándar | Instalación sencilla y código accesible para estudiar. | El usuario necesita Python. Un ejecutable empaquetado podría añadirse después. |
| Interfaz local en navegador | Presentación clara sin framework gráfico adicional. | Se mantiene un proceso de Python y una pestaña abiertos. |
| Filtro por tamaño antes del hash | Evitar lecturas que no pueden producir coincidencias. | Muchos archivos del mismo tamaño siguen requiriendo lectura. |
| SHA-256 | Comparar contenido sin depender de nombres. | Existen colisiones teóricas; puede añadirse comparación byte a byte. |
| Cuarentena reversible | Revisar y deshacer movimientos. | No libera espacio por sí misma. |
| Omisión de enlaces | Evitar recorridos indirectos y estimaciones engañosas. | Algunos archivos quedan fuera del análisis. |
| Sin servicio en la nube | Mantener archivos y operaciones en el equipo. | No hay sincronización entre computadoras. |

## Cómo verificar una modificación

Ejecuta `python -m unittest discover -s tests -v`. Si cambias la interfaz, abre la demostración y completa el ciclo de selección, movimiento y restauración. Si cambias las reglas del núcleo, añade o actualiza un caso que verifique el comportamiento relevante.

Una prueba debe comprobar un resultado observable, por ejemplo que dos contenidos distintos no se agrupen, que se conserve una copia o que una restauración no sobrescriba un archivo. Repetir en la prueba los mismos pasos internos de la implementación ofrece menos protección frente a errores.

## Referencias

- [Python: `hashlib`](https://docs.python.org/3/library/hashlib.html).
- [Python: `pathlib`](https://docs.python.org/3/library/pathlib.html).
- [Python: `http.server`](https://docs.python.org/3/library/http.server.html).
- [Python: `unittest`](https://docs.python.org/3/library/unittest.html).
- [GitHub: forks y contribuciones](https://docs.github.com/en/get-started/exploring-projects-on-github/contributing-to-a-project).
- [Open Source Initiative: licencia MIT](https://opensource.org/license/mit).
