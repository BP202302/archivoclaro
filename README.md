# ArchivoClaro

**Encuentra archivos duplicados por su contenido y aparta copias con opción de restaurarlas.**

ArchivoClaro es una herramienta de escritorio con interfaz en el navegador, escrita en Python y pensada para ordenar documentos, descargas y carpetas de trabajo. Funciona en el equipo del usuario: no necesita una cuenta, un servicio en la nube ni conexión a internet después de descargar el proyecto y disponer de Python.

El nombre del archivo no determina si es una copia. `informe.txt` e `informe-final-copia.txt` pueden contener exactamente los mismos datos; dos archivos llamados `informe.txt` en carpetas distintas pueden tener contenido diferente. ArchivoClaro compara tamaños y huellas SHA-256 para encontrar las copias.

## Inicio rápido: servidor de archivos compartidos (SFTPGo)

El proyecto incluye un laboratorio de SFTPGo Community Edition, con almacenamiento compartido entre el servidor de archivos y ArchivoClaro. Permite transferir archivos por SFTP o mediante el cliente web y analizar los duplicados de la misma carpeta desde ArchivoClaro. No utiliza Apache. Para iniciar ambos componentes con Docker Compose v2 instalado, ejecuta `python3 servidor_compartido.py` (Linux) o `py servidor_compartido.py` (Windows).

**Ubuntu/Debian desde cero:** primero instala Git, Python y Docker con Compose; después clona el repositorio y ejecuta `bash iniciar_servidor.sh diagnostico` y `bash iniciar_servidor.sh`. En Windows puedes abrir `INICIAR_SERVIDOR_WINDOWS.bat` con Docker Desktop activo. El panel incluye enlaces a WebAdmin y WebClient. En el primer inicio crea el administrador en WebAdmin; `python3 servidor_compartido.py configurar` permite crear el usuario `aula` con una contraseña propia.

**Conectar desde otra PC (red local autorizada):** `bash iniciar_servidor.sh --lan` detecta la IPv4 privada actual y habilita el cliente web HTTPS (8443) y SFTP (2022) en esa dirección. Requiere Docker Engine 28+ y OpenSSL. No publica ArchivoClaro ni WebAdmin. `bash iniciar_servidor.sh red` muestra la IP sugerida; `--lan-ip` permite elegirla. Consulta las instrucciones de confianza del certificado y red en la documentación.

**Inicio rápido de aula en Linux (instalación nueva):** ejecuta `bash iniciar_servidor.sh --lan --preparar-aula` para crear las cuentas `admin` y `aula` con contraseñas aleatorias distintas. Consulta las contraseñas en otra terminal con `cat .servidor/credenciales-aula.json`. Solo comparte la contraseña de `aula`; no se escriben credenciales en Git. En los siguientes arranques usa `bash iniciar_servidor.sh --lan`. No modifica instalaciones existentes ajenas a este asistente.

Consulta [implementación del servidor](docs/SERVIDOR_SFTPGO.md) para conocer los requisitos, la configuración de usuarios, los puertos, el almacenamiento y los límites de seguridad. El modo local original sigue disponible sin Docker.

## Qué puedes hacer

- Analizar una carpeta y, opcionalmente, sus subcarpetas.
- Ver los grupos con igual tamaño y huella SHA-256, sus rutas y el espacio que ocupan las copias adicionales.
- Elegir qué copias apartar, conservando al menos un archivo por grupo en su ubicación original.
- Mover las copias elegidas a una cuarentena local y restaurarlas después.
- Exportar los resultados del análisis a CSV.
- Practicar con archivos de demostración sin usar documentos personales.

**Mover a cuarentena no libera espacio en el disco.** Las copias siguen almacenadas dentro de la carpeta `.archivoclaro-quarantine`. El indicador de espacio muestra cuánto ocupan las copias adicionales; no afirma que ese espacio ya se haya recuperado. Esta versión no elimina archivos de forma permanente.

## Inicio rápido: modo local independiente (sin servidor SFTPGo)

Necesitas **Python 3.10 o posterior** y un navegador. El programa usa únicamente la biblioteca estándar de Python: no hay paquetes que instalar con `pip`.

### Windows, sin usar Git

1. Abre [el repositorio](https://github.com/BP202302/archivoclaro).
2. Selecciona **Code → Download ZIP**.
3. Extrae el ZIP. No ejecutes el proyecto dentro del archivo comprimido.
4. Abre la carpeta que contiene `app.py`.
5. Haz doble clic en **`DEMO_WINDOWS.bat`** para iniciar la demostración. Para utilizar tus propias carpetas, abre **`INICIAR_WINDOWS.bat`**.

También puedes ejecutarlo desde una terminal: escribe `cmd` en la barra de direcciones del Explorador de archivos, presiona Enter y ejecuta:

```bat
py --version
py app.py --demo
```

El navegador abrirá `http://127.0.0.1:8765`. Mantén abierta la terminal mientras utilices el programa. Si `py` no se reconoce, prueba `python`; si ninguno funciona, instala Python desde [python.org](https://www.python.org/downloads/) y vuelve a abrir la terminal.

### Linux o macOS

Descarga y extrae el ZIP o clona el repositorio:

```bash
git clone https://github.com/BP202302/archivoclaro.git
cd archivoclaro
python3 --version
python3 app.py --demo
```

### Analizar tus propias carpetas

Inicia sin `--demo`:

```bash
python3 app.py
```

En Windows, usa `py app.py` o abre `INICIAR_WINDOWS.bat`. Pega en la interfaz la ruta completa de una carpeta, decide si incluir sus subcarpetas y pulsa **Analizar carpeta**. Por ejemplo: `C:\Users\TuUsuario\Downloads` o `/home/tuusuario/Descargas`.

Al revisar los resultados, marca únicamente las copias que quieres apartar y pulsa **Apartar copias**. La confirmación muestra la operación antes de ejecutarla. La pestaña **Cuarentena** permite restaurar los archivos apartados. Si la ruta original ya contiene un archivo, la restauración se detiene para no sobrescribirlo.

Para cerrar el servidor, vuelve a la terminal y presiona **Ctrl+C**. Cerrar solamente la pestaña del navegador no detiene el proceso.

### Opciones de ejecución

| Comando | Uso |
| --- | --- |
| `py app.py --demo` | Crear archivos de ejemplo y abrir una demostración. |
| `py app.py` | Abrir el programa para analizar una carpeta elegida por el usuario. |
| `py app.py --no-browser` | Iniciar sin abrir automáticamente una pestaña. |
| `py app.py --port 8766` | Usar otro puerto si el predeterminado está ocupado. |
| `py app.py --help` | Consultar las opciones disponibles. |

En Linux o macOS sustituye `py` por `python3`.

## Cómo funciona

1. **Explora la carpeta elegida.** Reúne archivos regulares y muestra las incidencias que impiden revisar algunos de ellos.
2. **Agrupa por tamaño.** Dos archivos de distinto tamaño no pueden tener los mismos bytes. Este filtro evita leer contenidos que no podrían ser copias.
3. **Calcula SHA-256.** Lee por bloques los candidatos del mismo tamaño y obtiene una huella de su contenido.
4. **Agrupa las coincidencias.** Presenta los archivos con igual tamaño y huella, aunque tengan nombres diferentes.
5. **Aparta solo lo elegido.** Antes de mover archivos, comprueba de nuevo el contenido de las copias seleccionadas y de una copia que quedará en su lugar.
6. **Permite deshacer.** Registra las rutas y las huellas en un manifiesto para poder restaurar la operación sin sobrescribir otros archivos.

SHA-256 ofrece una huella muy robusta para esta tarea, pero una coincidencia de huellas no es una demostración matemática de identidad: las colisiones son teóricamente posibles. ArchivoClaro es una herramienta para organizar archivos, no un verificador forense.

## Precauciones y límites de esta versión

- El análisis no modifica los documentos. Moverlos requiere una selección y una confirmación explícitas.
- Se excluyen enlaces simbólicos, puntos de redirección de Windows y archivos con enlaces físicos adicionales. También se omiten `.git` y la propia cuarentena. Los archivos vacíos se cuentan en el recorrido, pero no se agrupan como duplicados.
- El contador de archivos revisados corresponde a archivos aceptados al consultar sus metadatos. Alguno puede omitirse después si falla la lectura de su contenido. Los avisos y omisiones deben revisarse; los contadores no representan todos los archivos del equipo ni deben sumarse como categorías excluyentes.
- Solo se analiza la carpeta indicada y, si se elige, sus subcarpetas. No se siguen enlaces que conduzcan a otras ubicaciones.
- Un archivo que cambie durante la operación, o que no pueda leerse por permisos, puede producir una advertencia o impedir el movimiento. Repite el análisis cuando haya terminado de cambiar.
- No identifica fotos visualmente parecidas ni versiones distintas de un documento: busca coincidencias de contenido mediante tamaño y SHA-256.
- No decide qué versión es más importante. El usuario elige qué conservar.
- La copia sugerida para conservar no tiene por qué ser el archivo creado primero: el programa no puede saber cuál era el «original».
- Para mover sin sobrescribir, el programa crea una copia exclusiva, la verifica y después retira el archivo de la ruta de partida. Necesita espacio temporal adicional equivalente al archivo que esté trasladando.
- Conserva el contenido y la fecha de modificación e intenta conservar los permisos básicos. No promete preservar metadatos especiales, atributos extendidos ni listas de control de acceso (ACL).
- La aplicación escucha en `127.0.0.1`, para utilizarse en el mismo equipo. El servidor integrado no está pensado para publicarse en internet.
- No sustituye una copia de seguridad. Conserva la carpeta de cuarentena y su manifiesto si quieres restaurar una operación.

## Probar con archivos de ejemplo

Ejecuta `py app.py --demo` o abre `DEMO_WINDOWS.bat`. Se crean 11 archivos ficticios y se inicia su análisis: aparecen tres grupos y cuatro copias adicionales. Hay dos archivos llamados `informe.txt` con contenido distinto que no forman un grupo entre sí. Revisa un grupo, aparta una copia y restáurala desde el historial. Exporta un CSV para mostrar que los resultados se pueden conservar.

La [guía de arquitectura](docs/ARQUITECTURA.md) explica los módulos y las decisiones técnicas.

## Pruebas

Desde la carpeta del proyecto:

```bash
python -m unittest discover -s tests -v
```

Usa `py` o `python3` en lugar de `python` si ese es el comando disponible en tu equipo. Las pruebas usan carpetas temporales; no requieren analizar archivos personales. El flujo de GitHub Actions ejecuta las pruebas en Windows y Linux con Python 3.10 y 3.12.

## Colaborar

Puedes proponer mejoras mediante un issue o enviar cambios mediante una pull request. Consulta [CONTRIBUTING.md](CONTRIBUTING.md). Algunas ampliaciones posibles son filtros por extensión, exclusiones configurables y una comparación final byte a byte para grupos con igual huella.

## Licencia

El proyecto se distribuye bajo la [licencia MIT](LICENSE), que permite usar, estudiar, modificar y redistribuir el software, incluso con fines comerciales, conservando el aviso de copyright y la licencia. La licencia también establece que se entrega sin garantías. Compartir el código y conceder estos permisos es lo que permite que otras personas lo reutilicen; el precio de una descarga no determina por sí solo si un programa es de código abierto.

## Referencias técnicas

- [Biblioteca estándar de Python](https://docs.python.org/3/library/).
- [SHA-256 y `hashlib`](https://docs.python.org/3/library/hashlib.html).
- [Pruebas con `unittest`](https://docs.python.org/3/library/unittest.html).
- [Servidor HTTP integrado y límites de uso](https://docs.python.org/3/library/http.server.html).
- [Texto de la licencia MIT, Open Source Initiative](https://opensource.org/license/mit).
- [Definición de código abierto, Open Source Initiative](https://opensource.org/osd).
