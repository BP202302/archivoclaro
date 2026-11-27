# ArchivoClaro: guía para exponer en pareja

Esta guía propone un reparto para una exposición de **6 a 8 minutos**. Los papeles son una sugerencia para presentar el proyecto; no describen quién realizó cada parte del desarrollo. Cambien las frases a su manera de hablar y practiquen la demostración antes de exponer.

## La idea en una frase

> ArchivoClaro revisa una carpeta, encuentra archivos que tienen el mismo contenido aunque se llamen diferente y permite apartar las copias para ordenar la carpeta, con la posibilidad de restaurarlas.

## Preparación antes de la clase

1. Descarguen el repositorio y comprueben que el programa funciona en la computadora que llevarán.
2. Abran `DEMO_WINDOWS.bat` o ejecuten `py app.py --demo` en Windows; en Linux/macOS, usen `python3 app.py --demo`.
3. Confirmen que el navegador abre `http://127.0.0.1:8765` y muestra los archivos de ejemplo.
4. Practiquen una vez el ciclo completo: analizar, elegir una copia, apartarla y restaurarla.
5. Tengan abiertas dos pestañas: el panel local y el repositorio de GitHub. En GitHub ubiquen `README.md`, `LICENSE`, `archivoclaro/core.py` y la carpeta `tests`.
6. Guarden el enlace al repositorio y tengan una copia del proyecto extraído. La demostración local funciona sin internet; mostrar GitHub sí depende de la conexión.

No usen carpetas personales para la exposición. El modo de demostración permite explicar la misma lógica con ejemplos preparados.

## Orden y reparto sugeridos

| Tiempo aproximado | Persona | Contenido |
| --- | --- | --- |
| 0:00–1:15 | Persona 1 | Problema, usuarios y objetivo. |
| 1:15–2:30 | Persona 1 | Detección por tamaño y contenido. |
| 2:30–3:45 | Persona 2 | Componentes, cuarentena y límites. |
| 3:45–5:45 | Ambas | Demostración con archivos de ejemplo. |
| 5:45–7:15 | Persona 2 y cierre de Persona 1 | Código abierto, pruebas y mejoras. |

## Guion: Persona 1

### 1. El problema que resuelve

«Nuestro proyecto se llama ArchivoClaro. La idea surge de un problema cotidiano: descargamos varias veces un documento, copiamos fotos entre carpetas o guardamos archivos con nombres como “final”, “final dos” y “copia”. Después cuesta saber qué tenemos repetido.

»Buscar únicamente por nombre no resuelve el problema. Dos archivos pueden llamarse diferente y contener lo mismo. También puede ocurrir lo contrario: dos documentos pueden tener el mismo nombre y ser versiones distintas.

»El objetivo es ayudar a revisar una carpeta y encontrar copias por su contenido. La persona puede ver dónde están, cuánto espacio ocupan las copias adicionales y cuáles quiere apartar. Es útil para estudiantes, personas que administran documentos y técnicos que ayudan a organizar computadoras.

»El programa funciona localmente y no envía los documentos a un servidor externo. Después de descargarlo y tener Python instalado, la demostración y el uso normal no necesitan internet».

### 2. Cómo detecta las copias

«El análisis tiene dos filtros. Primero revisa el tamaño. Si dos archivos tienen cantidades distintas de bytes, no pueden tener exactamente el mismo contenido. Así evitamos leer por completo archivos que no tienen otra copia del mismo tamaño.

»Después calcula una huella SHA-256 de los candidatos. Podemos imaginarla como un resumen del contenido. Si cambiamos el nombre del archivo, la huella no cambia, porque el nombre no forma parte de lo que estamos comparando. Si cambiamos su contenido, normalmente obtendremos una huella distinta.

»Los archivos con el mismo tamaño y la misma huella se presentan juntos. No afirmamos que una huella sea una garantía matemática absoluta: las colisiones son teóricamente posibles. Para organizar archivos comunes, SHA-256 es una herramienta muy robusta.

»También leemos los archivos por bloques. Eso permite procesar un archivo grande sin cargarlo completo en la memoria. El resultado es una lista de grupos que el usuario puede revisar antes de hacer cualquier movimiento».

## Guion: Persona 2

### 3. Cómo está construido y cómo protege los archivos

«La lógica principal está escrita en Python. La interfaz utiliza HTML, CSS y JavaScript y se abre en el navegador. Aunque vemos una página, el servidor está en nuestra propia computadora, en la dirección 127.0.0.1.

»No necesitamos instalar librerías externas. Utilizamos las herramientas que ya trae Python para recorrer carpetas, calcular hashes, trabajar con archivos y atender la interfaz.

»Analizar una carpeta no modifica sus documentos. Para apartar copias, primero hay que seleccionarlas y confirmar. El programa exige que quede al menos una copia en su ubicación original y comprueba otra vez los archivos antes de moverlos.

»La cuarentena es una carpeta local que conserva los archivos apartados y un registro de sus rutas. Eso permite restaurarlos después. Si en una ruta original ya existe otro archivo, la restauración se detiene para no sobrescribirlo.

»Hay una diferencia importante: apartar copias ordena la carpeta, pero no libera espacio en el disco, porque los archivos siguen guardados. Por eso mostramos espacio ocupado por copias adicionales. En esta versión no incluimos eliminación permanente».

### 4. Demostración

Sigan la secuencia de la siguiente sección. Una persona maneja el equipo y la otra explica el resultado que se ve. No lean código durante los dos minutos de demostración.

### 5. Por qué es de código abierto

«El proyecto incluye su código, instrucciones y pruebas, preparados para compartirse y colaborar mediante GitHub. Además, incluye una licencia MIT. La licencia permite que otras personas usen, estudien, modifiquen y redistribuyan el programa, conservando los avisos correspondientes.

»Ser gratuito y ser de código abierto son cosas diferentes. Un programa puede ser gratis y no permitir ver o modificar su código. En este caso, el código está disponible y la licencia concede permisos para reutilizarlo.

»GitHub también permite colaborar. Un commit registra un cambio; un issue sirve para describir un problema o una propuesta; un fork crea una copia del repositorio en otra cuenta; y una pull request propone incorporar cambios al proyecto.

»Incluimos pruebas para situaciones como archivos con el mismo tamaño pero contenido diferente, movimientos a cuarentena y restauración sin sobrescribir archivos. Las pruebas automatizadas ayudan a detectar errores cuando se modifica el programa. No significan que sea imposible encontrar otros errores».

### Cierre breve: Persona 1

«La utilidad de ArchivoClaro es hacer visible qué archivos están repetidos y permitir organizarlos de forma reversible. Como mejoras futuras proponemos filtros por extensión, exclusiones configurables y una comparación final byte a byte. El repositorio queda disponible para que otras personas puedan probarlo y contribuir».

## Demostración de aproximadamente dos minutos

### Antes de empezar

Dejen ejecutándose `py app.py --demo` o `python3 app.py --demo`. El modo de demostración crea una carpeta temporal con 11 archivos ficticios; el primer análisis muestra tres grupos y cuatro copias adicionales. Incluye dos archivos llamados `informe.txt` con contenidos diferentes que no se agrupan entre sí. No utiliza sus documentos personales.

| Paso | Acción | Qué decir |
| --- | --- | --- |
| 1 | Mostrar la ruta de la carpeta de ejemplo y el resultado del análisis. Si se necesita repetirlo, pulsar **Analizar carpeta**. | «Estos son archivos preparados para la demostración. Aquí se ven los archivos revisados, los grupos repetidos y el espacio de las copias adicionales». |
| 2 | Abrir o señalar un grupo con nombres diferentes. | «Aunque tienen nombres distintos, coinciden en tamaño y huella de contenido». |
| 3 | Seleccionar una sola copia adicional, dejando otra sin marcar. Como alternativa, **Marcar copias extra** propone conservar una por grupo. | «Elegimos una copia para apartar. Debe quedar al menos un archivo del grupo en su ubicación original». |
| 4 | Pulsar **Apartar copias**, revisar el diálogo y confirmar con **Apartar N archivos**. | «Esta operación mueve la copia; no la elimina permanentemente ni libera todavía espacio en el disco». |
| 5 | Mostrar el resultado actualizado y abrir la pestaña **Cuarentena**. | «El análisis se actualiza y el historial conserva la operación». |
| 6 | Pulsar **Restaurar**, confirmar con **Restaurar archivos** y comprobar que el grupo vuelve a aparecer. | «Podemos devolver la copia a su ruta original. El programa no sobrescribe archivos si esa ruta ya está ocupada». |
| 7 | Pulsar **CSV** para descargar el reporte. | «También podemos guardar un reporte para revisar los resultados fuera del programa». |

Si quieren ahorrar tiempo, hagan los pasos 1 a 6 y mencionen la exportación sin abrir el archivo descargado.

## Cuatro cosas que ambos deben entender

1. **Mismo nombre no significa mismo contenido.** El programa utiliza tamaño y SHA-256; no depende del nombre.
2. **SHA-256 no es cifrado.** Produce una huella para comparar contenido. El programa no cifra ni descifra los archivos.
3. **Cuarentena no es eliminación.** Los archivos siguen guardados y ocupando espacio; el manifiesto permite restaurarlos.
4. **GitHub no basta para conceder permisos.** El código se publica acompañado de una licencia que permite usarlo, modificarlo y redistribuirlo.

## Preguntas que podría hacer el docente

### ¿Qué tiene de útil?

Ayuda a encontrar copias que no resultan evidentes por sus nombres y a ordenar una carpeta con una operación reversible. También muestra el espacio ocupado por copias adicionales.

### ¿Para qué público está pensado?

Personas que acumulan documentos y descargas, estudiantes que guardan varias copias del mismo material y técnicos que revisan carpetas con autorización de su propietario.

### ¿Por qué no compararon solamente el nombre o el tamaño?

El nombre puede cambiar sin cambiar el contenido. El mismo tamaño también puede corresponder a contenidos distintos. El tamaño sirve para filtrar y el hash aporta una comparación del contenido.

### ¿Qué es SHA-256?

Es una función hash que produce una huella de 256 bits. Habitualmente se muestra como 64 caracteres hexadecimales. ArchivoClaro la obtiene a partir de los bytes del archivo mediante `hashlib` de Python. [Referencia oficial](https://docs.python.org/3/library/hashlib.html).

### ¿Es posible que dos contenidos distintos tengan el mismo hash?

Sí, teóricamente. Por eso no afirmamos una garantía matemática absoluta. Una mejora futura sería comprobar también byte a byte los candidatos con igual tamaño y huella antes de considerarlos copias.

### ¿Qué pasa si el archivo cambia después del análisis?

El movimiento vuelve a verificar el contenido de los archivos seleccionados y de una copia que debe conservarse. Si hay cambios, la operación puede rechazarse y se debe repetir el análisis. El análisis es una fotografía de un momento, no un bloqueo permanente de la carpeta.

### ¿Se libera espacio cuando apartan una copia?

No. Moverla a otra carpeta del mismo disco conserva sus bytes. La cifra corresponde al espacio de las copias adicionales. Esta versión no tiene una función de eliminación permanente.

### ¿El programa sabe cuál es el archivo original?

No. Sugiere conservar una copia siguiendo el orden de las rutas, pero no puede determinar cuál se creó primero ni cuál necesita más el usuario. La persona debe revisar la selección.

### ¿Qué pasa si el disco está completamente lleno?

El traslado necesita espacio temporal para crear y verificar una copia antes de retirar el archivo de su ruta anterior. Si falta espacio, la operación puede fallar y debe revisarse el aviso. La herramienta no se presenta como una solución para liberar espacio automáticamente.

### ¿Por qué evitar enlaces simbólicos y enlaces físicos?

Un enlace simbólico puede dirigir a otra ubicación. Los enlaces físicos pueden representar varios nombres para los mismos datos, por lo que contarlos como copias independientes daría una estimación engañosa de espacio. Esta versión los omite para mantener un comportamiento claro.

### ¿Qué ocurre con una foto casi igual o con una versión editada?

Puede tener un hash distinto y no aparecer en el mismo grupo. El proyecto busca contenido coincidente, no similitud visual ni similitud de texto.

### ¿La interfaz envía los documentos a internet?

No. El navegador se comunica con un servidor del mismo equipo mediante la dirección local 127.0.0.1. El programa no sube documentos ni usa servicios externos.

### ¿Por qué usar un navegador en lugar de una ventana de escritorio?

Permite utilizar HTML, CSS y JavaScript para la interfaz sin instalar un framework gráfico de Python. La parte que accede a los archivos permanece en el proceso local de Python.

### ¿Qué significa la licencia MIT?

Es una licencia de código abierto que concede amplios permisos para utilizar, modificar y redistribuir el programa, incluso comercialmente. Exige conservar el aviso de copyright y el texto de la licencia e indica que el software se entrega sin garantías. [Texto oficial](https://opensource.org/license/mit).

### ¿Ya probaron que funciona en todos los sistemas?

Consulten el estado real de las pruebas y respondan solo lo que hayan comprobado. El proyecto incluye pruebas automatizadas y un flujo configurado para Windows y Linux. Tener un flujo configurado no demuestra que ya haya terminado correctamente: revisen sus resultados en la pestaña **Actions** antes de afirmarlo.

### ¿Qué aportó cada integrante?

Describan únicamente el trabajo que cada persona realmente hizo: definir el problema, revisar decisiones, probar casos, corregir mensajes, documentar o preparar la demostración. No confundan el reparto de la exposición con el historial de desarrollo. Si utilizaron IA, explíquenlo de acuerdo con las reglas de la asignatura y sepan justificar lo que el programa hace.

## Una pequeña actividad antes de entregar

Cada integrante puede realizar una mejora verificable y registrarla con un commit. Dos opciones sencillas:

- Cambiar un mensaje de la interfaz para hacerlo más claro y comprobar que aparece correctamente.
- Añadir una prueba con dos archivos de igual tamaño pero distinto contenido y verificar que no se agrupan.

Revisen el cambio del compañero. Esto les da una experiencia real de colaboración y algo concreto que explicar cuando les pregunten cómo trabajaron en GitHub.

## Si algo falla durante la exposición

| Situación | Qué hacer |
| --- | --- |
| El navegador no se abrió solo. | Abrir manualmente `http://127.0.0.1:8765` y comprobar que la terminal sigue abierta. |
| El puerto ya está ocupado. | Iniciar con `py app.py --demo --port 8766` y abrir `http://127.0.0.1:8766`. |
| `py` no se reconoce. | Probar `python` en Windows o `python3` en Linux/macOS; comprobar antes de la clase que Python esté instalado. |
| Una operación indica que un archivo cambió. | Repetir el análisis y volver a seleccionar la copia. |
| Restaurar indica que la ruta original está ocupada. | No borrar ni sobrescribir a ciegas. Revisar el archivo que ocupa esa ruta y usar de nuevo la demostración si es necesario. |
| No hay internet. | Continuar con el programa local; mostrar los archivos de código y `LICENSE` desde la carpeta descargada. |

Eviten improvisar cambios en archivos personales para resolver una incidencia de la demostración.
