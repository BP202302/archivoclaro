# Cómo contribuir a ArchivoClaro

Gracias por dedicar tiempo a mejorar el proyecto. Las mejoras deben mantener tres características: funcionamiento local, instalación sencilla y protección de los archivos del usuario.

## Informar de un problema

Abre un issue y explica:

1. Qué intentabas hacer.
2. Qué pasos permiten reproducir el problema.
3. Qué esperabas y qué ocurrió.
4. Tu sistema operativo y la salida de `python --version`, `python3 --version` o `py --version`.
5. El mensaje de error, si aparece.

No publiques documentos personales, credenciales, rutas que revelen información privada ni el contenido completo de tus archivos. Si es posible, reproduce el problema con archivos de ejemplo.

## Preparar un cambio

1. Haz un fork y clónalo, o crea una rama si tienes permiso de escritura.
2. Crea una rama para un cambio concreto, por ejemplo `mejora/filtro-extensiones`.
3. Modifica el código y actualiza la documentación correspondiente.
4. Ejecuta las pruebas:

```bash
python -m unittest discover -s tests -v
```

5. Comprueba la interfaz con `python app.py --demo`.
6. Abre una pull request explicando el problema, el cambio y cómo lo comprobaste.

No incluyas la carpeta de cuarentena, archivos personales, resultados de análisis ni archivos temporales en un commit.

## Criterios para revisar cambios

- Python 3.10 o posterior, sin dependencias externas salvo que una necesidad concreta lo justifique.
- Mensajes de la interfaz en español claro.
- Ninguna carga de documentos a servicios externos.
- Ningún movimiento sin selección del usuario y ninguna eliminación permanente automática.
- Comprobación de que queda al menos una copia en su ubicación original.
- Restauración sin sobrescribir archivos existentes.
- Tratamiento cuidadoso de enlaces, cambios de contenido, permisos y rutas.
- Pruebas cuando cambie una regla de detección, movimiento o restauración.

## Primeras contribuciones sugeridas

- Mejorar un mensaje confuso de la interfaz.
- Añadir un caso de prueba que reproduzca un error concreto.
- Documentar la instalación en una distribución de Linux.
- Proponer filtros por extensión con una descripción clara de su comportamiento.

Al aportar código, aceptas que esa contribución se distribuya bajo la licencia MIT del proyecto. No incorpores código ajeno sin comprobar que su licencia sea compatible y conservar los avisos que correspondan.
