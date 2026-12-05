from pathlib import Path
import json
import wave
from piper import PiperVoice

out = Path("audio-demo")
out.mkdir(exist_ok=True)
segments = [[0.5,"Esta es una máquina Ubuntu real. En el escritorio creo tres archivos: un informe, una copia idéntica con otro nombre, y un informe del mismo tamaño, pero con contenido diferente. Las huellas digitales nos permiten comprobar cuáles coinciden."],[25.5,"El punto tres exige un servidor de archivos compartidos. Inicio ese efe te pe Go, edición comunitaria. No utiliza Apache. Detecta la IP privada y habilita la transferencia cifrada y el acceso web seguro."],[42.4,"Me conecto al servidor mediante su dirección IP y una llave segura. Subo los tres documentos y descargo uno. Compruebo que el contenido coincide byte por byte. Así demostramos que es un servidor de archivos real."],[65.3,"En Archivo Claro escribo la ruta del escritorio y analizo. Encuentra tres archivos, un grupo idéntico y una copia adicional. El documento diferente queda fuera del grupo."],[79.4,"Con el botón Carpeta compartida, analizo el almacenamiento del servidor. Aparece el mismo duplicado que transferimos por la red, aunque tenga otro nombre."],[92.7,"Marco la copia adicional. El programa obliga a conservar un archivo por grupo. Al confirmar, aparta el duplicado a cuarentena, sin borrarlo definitivamente."],[105.5,"Ahora no quedan duplicados en la carpeta activa. El documento diferente sigue intacto. Todavía no liberamos espacio, porque la operación es reversible."],[118.7,"En cuarentena puedo consultar la operación y recuperar el archivo apartado."],[126.9,"Restauro el archivo y exporto el reporte, en formato ce ese uve. Las copias vuelven a aparecer y el reporte muestra sus rutas."],[139.5,"El algoritmo compara primero el tamaño y después la huella SHA doscientos cincuenta y seis. El usuario decide qué apartar. Archivo Claro usa la licencia MIT."],[154.6,"Este es el cliente web real del servidor, con el usuario aula. Se muestran los archivos compartidos. En la universidad se puede entrar con la IP y el enlace seguro."],[169.1,"Aquí está el panel de administración. Permite configurar usuarios y permisos. Se mantiene en el servidor local para proteger el acceso administrativo."],[181.2,"Así cumplimos el tema tres: servidor de archivos compartidos, con ese efe te pe Go y la gestión de duplicados de Archivo Claro. Todo se ejecutó realmente en Ubuntu."]]
voice = PiperVoice.load("es_MX-ald-medium.onnx")
for i, (start, text) in enumerate(segments):
    path = out / f"voz-{i:02d}.wav"
    with wave.open(str(path), "wb") as wav:
        voice.synthesize_wav(text, wav)
    with wave.open(str(path), "rb") as wav:
        duration = wav.getnframes() / wav.getframerate()
    print(f"{i}: {start:.1f}s -> {duration:.2f}s", flush=True)
(out / "segments.json").write_text(json.dumps(segments, ensure_ascii=False), encoding="utf-8")
