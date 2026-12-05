# Servidor de archivos compartidos: SFTPGo + ArchivoClaro

SFTPGo Community Edition es el servidor de transferencia de archivos (AGPL-3.0; su interfaz incluye componentes con condiciones adicionales de licencia). ArchivoClaro (MIT) es una aplicación independiente que analiza el mismo almacenamiento local. No se utiliza Apache, ni se modifica el código de SFTPGo.

## Componentes

| Servicio | Puerto del equipo | Función |
| --- | --- | --- |
| SFTPGo WebAdmin | 8080 | Administrar usuarios y permisos |
| SFTPGo WebClient | 8080 | Subir, descargar y consultar archivos |
| SFTPGo SFTP | 2022 | Transferencia cifrada mediante SSH |
| ArchivoClaro | 8765 | Detectar duplicados por tamaño y SHA-256 |

El contenedor monta `.servidor/data` en `/srv/sftpgo`. El usuario virtual `aula` utiliza `/srv/sftpgo/data/aula` dentro del contenedor, que corresponde a `.servidor/data/data/aula` en el equipo anfitrión. ArchivoClaro se abre sobre esa última carpeta. La base de datos, claves del servidor y demás estado de SFTPGo se mantienen separados del directorio de archivos del usuario. No subir `.servidor` a GitHub.

## Instalación y arranque

Requisitos: Python 3.10+, Docker Engine con Docker Compose v2 en Linux o Docker Desktop con contenedores Linux en Windows, navegador y acceso a internet para descargar la imagen la primera vez. En Linux ejecuta como usuario normal autorizado a utilizar Docker, nunca como root. No uses un contexto Docker remoto. La imagen se fija en la versión Community `v2.7.6`.

### Preparación de Ubuntu / Debian

En una máquina de laboratorio autorizada:

```bash
sudo apt update
sudo apt install -y git python3
python3 --version
```

Python debe ser 3.10 o posterior. Si falta Docker, sigue la [instalación oficial para Ubuntu](https://docs.docker.com/engine/install/ubuntu/) o [Debian](https://docs.docker.com/engine/install/debian/) e instala el complemento Compose v2. Comprueba `docker compose version` y `docker info`. Si solo funciona con sudo, pide autorización al administrador para usar Docker como usuario normal. La pertenencia al grupo docker concede privilegios equivalentes a root: no la habilites en equipos ajenos sin permiso. Cierra sesión y vuelve a entrar si se cambian tus grupos. El proyecto utiliza montajes locales de un motor Docker convencional, no un contexto remoto; no se ha verificado Docker rootless.

```bash
git clone https://github.com/BP202302/archivoclaro.git
cd archivoclaro
bash iniciar_servidor.sh diagnostico
bash iniciar_servidor.sh
```

Si ya tienes un clon, usa `git pull` dentro de la carpeta. El lanzador muestra errores de dependencias, permisos, servicio no disponible y conflictos de puerto, y espera a que SFTPGo responda por HTTP y SSH antes de abrir ArchivoClaro.

Desde la carpeta del repositorio:

Linux:
```bash
python3 servidor_compartido.py
```

Windows:
```powershell
py servidor_compartido.py
```

El script crea las carpetas de laboratorio, arranca SFTPGo mediante Compose y comprueba que el servidor responde antes de abrir el panel de ArchivoClaro con la carpeta compartida ya seleccionada. En el panel aparecen enlaces a WebAdmin y WebClient y un botón que vuelve a analizar la carpeta compartida. Si Docker no está disponible, el modo original de ArchivoClaro sigue funcionando.

## Configuración inicial de SFTPGo

1. Abre http://127.0.0.1:8080/web/admin y crea una cuenta de administrador con una contraseña fuerte y exclusiva. Puede tardar unos segundos en arrancar; revisa `docker compose -p archivoclaro-sftpgo logs sftpgo` si no abre.
2. Puedes ejecutar `python3 servidor_compartido.py configurar` desde otra terminal, ingresar las credenciales del administrador y elegir una contraseña nueva para `aula` (no se guarda en texto plano en el repositorio ni se muestra al escribir). Alternativamente, en Users, crea un usuario llamado `aula`, con otra contraseña fuerte y almacenamiento Local filesystem. Comprueba que Home Dir sea exactamente `/srv/sftpgo/data/aula` (ruta del contenedor). Permite listar, descargar y subir archivos. No otorgues privilegios de administrador al usuario.
3. Abre http://127.0.0.1:8080/web/client e inicia sesión como `aula`. Puedes subir un archivo ficticio, y luego subir otra copia del mismo contenido con otro nombre.
4. En http://127.0.0.1:8765 pulsa Analizar carpeta. Se deben encontrar las dos copias que se subieron a SFTPGo. El análisis no modifica los archivos.
5. Para verificar SFTP desde otra terminal local, ejecuta `sftp -P 2022 aula@127.0.0.1`; verifica la clave del host antes de aceptarla. Usa `ls`, `put archivo.txt` y `get archivo.txt`. Sal con `bye`.

Para demostrar cuarentena usa exclusivamente datos ficticios. El directorio .archivoclaro-quarantine está dentro de la carpeta compartida: en este laboratorio el usuario de prueba podría acceder a él. No se trata de un sistema de cuarentena multiusuario seguro. Evita modificar o transferir archivos concurrentemente durante las operaciones de cuarentena/restauración; no se actualizan cuotas de SFTPGo automáticamente. El apartamiento no libera espacio. Para producción se necesitaría aislamiento de cuarentena, control de concurrencia, cuotas y autenticación adicional de ArchivoClaro.

## Conexión entre dos equipos de una red local (Ubuntu)

El modo normal sigue escuchando exclusivamente en localhost. Si tienes autorización para usar la red del laboratorio, instala OpenSSL y usa Docker Engine 28 o posterior:

```bash
sudo apt install openssl
bash iniciar_servidor.sh red
bash iniciar_servidor.sh --lan
```

El lanzador selecciona la IPv4 privada de la ruta actual, imprime el enlace HTTPS del cliente y el comando SFTP. Si hay varios adaptadores o la máquina está en una VPN, elige la IP de la interfaz conectada a la red de los compañeros:

```bash
ip -br -4 addr
bash iniciar_servidor.sh --lan-ip 192.168.1.25
```

La IP del ejemplo no es fija: sustitúyela por la de tu equipo. Al cambiar de aula o de red, cierra el panel (Ctrl+C) y vuelve a ejecutar `bash iniciar_servidor.sh --lan`; se reconfigura el contenedor con la IP actual sin borrar usuarios ni archivos. Esto interrumpe las conexiones activas. Puedes cambiar el puerto HTTPS LAN con `--lan-port`. La opción `red` no necesita Docker. El modo `--lan` no publica 0.0.0.0 ni admite IP públicas.

Desde otro equipo de la misma red autorizada, abre el enlace que aparezca en la terminal, por ejemplo `https://192.168.1.25:8443/web/client`, o usa `sftp -P 2022 aula@192.168.1.25`. Crea antes el administrador y el usuario aula según la configuración inicial. El certificado HTTPS autofirmado se genera para la IP seleccionada y se guarda fuera del código versionado. Verifica la huella SHA-256 mostrada en la terminal e instala/confía en el certificado público (cert.pem) según la política de tu equipo; **no ignores advertencias de certificado sin verificarlo** y nunca compartas key.pem. El certificado dura 30 días, se renueva si está por caducar y cambia al elegir una IP nueva. Alternativamente usa SFTP verificando la clave SSH del servidor. El modo LAN está pensado para datos ficticios en un laboratorio, no para publicar un servicio en internet.

| Servicio | Desde otra PC |
| --- | --- |
| Cliente web HTTPS | IP actual:8443 |
| SFTP cifrado | IP actual:2022 |
| WebAdmin y REST API | Solo loopback:8080 |
| ArchivoClaro (operador) | Solo loopback:8765, o túnel SSH autorizado |

Para compartir la interfaz de ArchivoClaro o administrar desde otra PC, utiliza un túnel SSH autenticado, no expongas el puerto 8765. La red de la universidad debe permitir comunicación entre clientes; si hay aislamiento Wi-Fi, VLAN, firewall o una VM en NAT, será necesario que el administrador autorice la conexión o configure un adaptador puente permitido. No desactives el firewall ni hagas redirecciones desde internet. En Docker anterior a 28 se han documentado problemas de aislamiento de puertos publicados en localhost; por eso se exige Docker 28+ para el modo LAN. La vinculación a una IP privada no sustituye las políticas de firewall del laboratorio.

Cuando termines, ejecuta `bash iniciar_servidor.sh detener`. Para volver al modo exclusivamente local, cierra el panel y ejecuta `bash iniciar_servidor.sh` sin --lan. Los datos se conservan.

## Linux sin entorno gráfico

Arranca con `python3 servidor_compartido.py --no-browser`. Desde otra máquina con SSH autorizado al servidor Linux, utiliza `ssh -L 8080:127.0.0.1:8080 -L 8765:127.0.0.1:8765 -L 2022:127.0.0.1:2022 usuario@IP_DEL_SERVIDOR`. Mantén ese túnel abierto y abre los mismos enlaces en el navegador de la máquina cliente. No abras los puertos de ArchivoClaro a toda la red: su API es para uso local por un operador de confianza. Las interfaces HTTP son locales (no HTTPS); el túnel SSH protege el tránsito remoto. No uses el laboratorio como servicio público.

## Detener y comprobar

Ctrl+C cierra ArchivoClaro, pero deja SFTPGo en ejecución. Para detener el contenedor y conservar sus archivos:
```bash
python3 servidor_compartido.py detener
```
En Windows sustituye python3 por py. También puedes abrir `INICIAR_SERVIDOR_WINDOWS.bat`.

### Diagnóstico y comandos útiles

| Acción | Comando (Linux) |
| --- | --- |
| Revisar requisitos y puertos | `python3 servidor_compartido.py diagnostico` |
| Iniciar solo SFTPGo | `python3 servidor_compartido.py --solo-servidor` |
| Crear usuario aula, después de crear administrador en WebAdmin | `python3 servidor_compartido.py configurar` |
| Crear dos archivos ficticios sin sobrescribir | `python3 servidor_compartido.py ejemplos` |
| Reabrir panel con SFTPGo activo | `python3 servidor_compartido.py panel` |
| Ver registros del servidor | `python3 servidor_compartido.py registros` |
| Usar puertos alternativos | `python3 servidor_compartido.py --port 8766 --web-port 8081 --sftp-port 2023` |

Usa los mismos puertos personalizados en las opciones posteriores. Los enlaces del panel se ajustan automáticamente. Si tienes un servidor de otra copia del proyecto en ejecución, detén primero esa instancia desde su carpeta, ya que el proyecto Compose utiliza un nombre fijo. No abras directamente index.html: el panel necesita Python.

En Windows sustituye python3 por py. Usa `estado` para ver el contenedor y `panel` para reabrir ArchivoClaro sin iniciar otro contenedor. Los datos permanecen en .servidor; no los borres si quieres conservar la configuración o recuperar archivos.

## Referencias

- [SFTPGo Community Edition](https://github.com/drakkan/sftpgo)
- [Instalación](https://docs.sftpgo.com/latest/installation/)
- [Docker y volúmenes](https://docs.sftpgo.com/latest/docker/)
- [Interfaces web](https://docs.sftpgo.com/latest/web-interfaces/)
