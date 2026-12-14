# PyMint IDE

IDE nativo para Python y Rust en Linux. La interfaz usa PyQt6 y QScintilla; la terminal usa PTY y pyte. El diseño compacto está pensado para pantallas de 1366×768 y equipos como el Celeron N2808 con 4 GB de RAM y Linux Mint 22.3.

## Interfaz y ejecución

- Pulsá el sol o la luna para alternar **Brisa claro** y **Brisa oscuro**. El IDE recuerda el tema. El engranaje de **Ajustes** conserva las paletas anteriores, la fuente y su tamaño.
- El espacio de trabajo **Pulso** tiene explorador, editor y terminal en columnas ajustables. El paisaje de Brisa aparece solo cuando hay espacio libre bajo la salida de la terminal.
- Un único botón **Ejecutar** guarda el archivo activo y lo abre en una pestaña de ejecución independiente. Las terminales de trabajo conservan sus comandos y su directorio.
- Python usa el intérprete de la `.venv` más cercana al archivo y salida sin búfer. También se pueden ejecutar scripts Bash, proyectos Cargo y archivos Rust sueltos. Rust requiere `cargo`/`rustc`; las compilaciones Cargo se limitan a un trabajo.
- La pestaña de ejecución muestra el código de salida y se reutiliza en la siguiente ejecución. Si ya hay un programa activo, primero hay que detenerlo.
- El cierre del IDE permite guardar, descartar o cancelar cuando quedan cambios pendientes.

## Panel de Git

Abrí **Git** para mostrar el panel inferior. Volvé a **Editor** para ocultarlo. Se necesita Git 2.23 o posterior para cambiar de rama y quitar archivos del índice.

- Filtrá las ramas locales y remotas. Un clic localiza su último commit dentro del historial cargado. Con doble clic podés confirmar el cambio a una rama local o crear una rama de seguimiento. Si la rama remota ya tiene un nombre local coincidente, se muestra la comparación. Guardá las ediciones antes de cambiar de rama.
- **Historial** muestra hasta 100 commits con sus conexiones. Seleccioná uno para ver el autor, las líneas añadidas y eliminadas y los archivos. Con doble clic en un archivo abrís sus diferencias. **Comparar** muestra diferencias entre HEAD y otra rama.
- En **Cambios**, elegí un archivo y usá **Preparar** o **Quitar** para cambiar el índice. **Commit** registra todos los cambios preparados con el mensaje que ingreses.
- El botón de actualizar vuelve a leer los datos locales. Para traer referencias remotas, ejecutá `git fetch` en la terminal y actualizá el panel. Para subir commits a GitHub, pulsá **Push** y revisá el destino en el panel de GitHub.

## Cuenta de GitHub y publicación

El panel **GitHub** usa [GitHub CLI](https://cli.github.com/) 2.46 o posterior para GitHub.com. En Linux Mint podés instalarlo con `sudo apt install gh` y consultar la versión con `gh --version`. Para iniciar proyectos nuevos desde el panel necesitás Git 2.28 o posterior.

1. Abrí **GitHub → Iniciar sesión**. Pulsá **Abrir github.com/login/device** e ingresá el código de un solo uso en esa página. Revisá los permisos y autorizá GitHub CLI. El inicio incluye el permiso `workflow` para subir cambios a los archivos de Actions.
2. La sesión de GitHub CLI se comparte entre proyectos y se conserva al cerrar PyMint. Si ya tenés una sesión de GitHub.com en `gh`, el panel la reconoce. **Agregar cuenta**, **Cambiar de cuenta** y **Cerrar sesión** afectan también a GitHub CLI fuera del IDE. Cerrar sesión quita la cuenta de este equipo. Podés revocar el acceso desde las aplicaciones autorizadas en GitHub.
3. Elegí la carpeta con el selector del proyecto. Para un proyecto nuevo, creá un repositorio vacío con **Nuevo repositorio** (privado por defecto). Seleccionalo y usá **Vincular** para agregar un remoto. Si hace falta, se inicia Git en la carpeta. Los remotos existentes se conservan. También podés **Clonar** un repositorio en una carpeta nueva y abrirlo en el IDE.
4. En **Cambios y commit**, prepará los archivos y escribí el mensaje. El commit se crea en la rama activa. Si Git necesita un nombre y correo, **Autor…** permite configurar tu usuario y correo privado de GitHub solo para ese proyecto.
5. En **GitHub**, elegí la rama local y el remoto. **Push** sube los commits a la rama del mismo nombre sin cambiar la rama abierta. Verificá la cuenta, el destino y el último commit antes de confirmar. El panel evita el push forzado y los remotos con varias URL de publicación.

El panel consulta los repositorios al abrirse. Usá **Actualizar** para ver los creados fuera del IDE y **Más** para cargar otra página. La búsqueda filtra los repositorios cargados. Seleccionar una fila de la lista no cambia el destino del push.

PyMint delega la autenticación en GitHub CLI y no guarda tokens en el proyecto ni en las preferencias del IDE. Configurá el llavero del sistema antes de iniciar sesión. Si el llavero no está disponible, GitHub CLI puede guardar las credenciales en texto plano en su configuración. El panel usa la cuenta activa de `gh` e ignora los tokens de automatización del entorno. GitHub puede pedirte autorizar la cuenta de nuevo si vence la sesión, cambia un permiso o tu organización requiere SSO.

El push y la clonación usan HTTPS. El panel reconoce remotos como `https://github.com/usuario/repo.git` y `git@github.com:usuario/repo.git`, sin modificar la URL guardada. **Usar también en terminal** es opcional. Al confirmar, `gh auth setup-git --hostname github.com` configura el gestor de credenciales HTTPS de Git para tu usuario, incluso fuera del IDE.

## YAML y GitHub Actions

Los archivos `.yml` y `.yaml` tienen un icono YML en el explorador y las pestañas. El editor resalta la sintaxis, usa dos espacios de sangría y sugiere claves del documento, alias, valores y opciones de Compose. Escribí o usá **Ctrl+Espacio** y aceptá la sugerencia con **Enter**. Pulsá **F8** para recorrer los problemas o hacé clic sobre una marca del margen para leer el mensaje.

En los workflows de `.github/workflows/` y en los archivos `action.yml` y `action.yaml`, PyMint usa el [servidor de lenguaje oficial de GitHub Actions](https://github.com/actions/languageservices/tree/main/languageserver) para validar la estructura y completar claves, valores y expresiones. Se inicia al abrir el primer archivo compatible y se cierra con la última pestaña de Actions. PyMint no carga extensiones de VS Code. Si el servidor no está instalado, siguen disponibles la validación de sintaxis con PyYAML y las sugerencias locales.

Abrí **Actions** junto a **Git** para explorar los workflows de la carpeta del proyecto.

- Elegí un archivo para ver sus eventos y los trabajos conectados por `needs`. El diagrama refleja las ediciones sin guardar.
- Seleccioná un trabajo para ver su entorno y sus pasos. Hacé clic en el título del detalle, en un paso o en un aviso de **Problemas** para ir a la línea correspondiente.
- **Nuevo workflow** crea un archivo con activación manual mediante `workflow_dispatch`. El botón de actualizar vuelve a buscar archivos en la carpeta.

El panel muestra las definiciones locales. No requiere un token, no consulta el historial de ejecuciones en GitHub ni ejecuta los comandos del workflow.

## Vista previa de Markdown

Abrí un archivo `.md` o `.markdown` y pulsá **Vista previa** en la barra de pestañas, o usá **Ctrl+Shift+M**. Mientras escribís, el panel muestra el texto con formato y las imágenes locales relativas al documento. En ventanas angostas aparece debajo del editor. Volvé a pulsar el botón para dedicar todo el espacio al texto fuente.

## Docker

Desde **Docker → Crear o abrir archivo** podés preparar un `Dockerfile`, un `.dockerignore` y un `compose.yaml` en la raíz del proyecto. Si el archivo existe, se abre para editarlo. Al crear o abrir un Dockerfile, o al entrar a un proyecto que ya tiene uno, podés elegir **Editar manualmente** o **Analizar proyecto**. Para volver a abrir el asistente usá **Docker → Generar Dockerfile del proyecto**.

En edición manual, las sugerencias aparecen al escribir o con **Ctrl+Espacio**. Incluyen instrucciones, opciones, etapas declaradas para `COPY --from=`, variables `ARG`/`ENV` y rutas para `COPY` y `ADD`. Aceptá una sugerencia con Enter.

El asistente recorre el proyecto, omite cachés y dependencias instaladas y permite elegir un servicio si hay varios. Reconoce proyectos Python, Node.js, Rust y Go. Usa los manifiestos, archivos de bloqueo compatibles y puntos de entrada detectados para proponer el Dockerfile. Revisá la base, las dependencias de sistema y el comando de inicio en la vista previa. **Guardar y construir** guarda la receta y construye la imagen en la terminal. Si falta `.dockerignore`, crea uno con exclusiones para Git, entornos, cachés y archivos de variables.

El explorador y las pestañas identifican con la ballena Docker los Dockerfiles y variantes, archivos Bake, exclusiones y configuraciones Docker reconocidas. Los archivos YAML de Compose y Stack usan el icono YML. Los iconos de Python y Docker provienen de [Simple Icons](https://github.com/simple-icons/simple-icons/blob/13.0.0/icons/docker.svg). Referencias de sintaxis: [Dockerfile](https://docs.docker.com/reference/dockerfile/), [Compose](https://docs.docker.com/reference/compose-file/) y [Bake](https://docs.docker.com/build/bake/reference/).

- Con un Dockerfile abierto, **F5** guarda los cambios, construye la imagen y ejecuta su comando en un contenedor interactivo. Al salir se elimina el contenedor. Para crear solo la imagen, usá **Docker → Construir imagen**.
- El contexto de construcción es la carpeta del proyecto, incluso para un `Dockerfile.dev` en una subcarpeta. Para archivos externos se usa su propia carpeta. Docker aplica las exclusiones de `.dockerignore` durante la construcción.
- Con un archivo Compose abierto, **F5** ejecuta `docker compose -f ARCHIVO up --build` y muestra los logs en la terminal. Configurá puertos, volúmenes y variables en el YAML. **Shift+F5** interrumpe la ejecución. **Docker → Bajar Compose** elimina los contenedores y la red del proyecto Compose.
- Las acciones del menú usan el archivo activo del tipo correspondiente y, en su defecto, buscan un archivo estándar en la raíz del proyecto.

Necesitás el cliente Docker y acceso a un Docker Engine en ejecución. Para proyectos Compose también necesitás el complemento Docker Compose v2.

## Terminal y rendimiento

La terminal procesa entrada y salida sin bloquear, conserva las secuencias UTF-8 y ANSI entre lecturas y muestra colores, negrita, cursiva y subrayado. El historial está limitado a 2000 líneas por sesión. Las actualizaciones se agrupan cada 33 ms y solo se reemplaza el texto que cambió; el historial antiguo se elimina de forma incremental. La selección y la posición de lectura se mantienen mientras llega salida nueva.

Al achicar el panel, las filas desplazadas pasan al historial y se recuperan al ampliarlo. Las líneas ya impresas conservan su ancho y se pueden desplazar horizontalmente. Ocultar el panel o minimizar la ventana mantiene el último tamaño útil de la terminal y sigue recogiendo la salida del proceso. Los cambios de tamaño se agrupan para evitar redibujos y señales repetidas mientras se arrastra el divisor.

Una barra de cursor muestra la posición real de escritura, incluso cuando el documento es de solo lectura. Se mantiene separada de la selección del mouse y respeta las instrucciones de los programas para mostrar u ocultar el cursor.

Los procesos reciben el tamaño real de la terminal y `Ctrl+C` interrumpe el trabajo en primer plano. Los procesos terminados se recogen para evitar shells zombis. El menú contextual y `Ctrl+Shift+C` / `Ctrl+Shift+V` permiten copiar y pegar.

Jedi se carga en segundo plano al solicitar el primer autocompletado. El explorador evita iconos personalizados de carpetas y usa filas de altura uniforme. Git se consulta al abrir su panel y los servicios del sistema al abrir su menú; no se lanzan esas consultas al iniciar el IDE. Las tarjetas dibujan sus sombras sin componer el contenido del editor ni de la terminal.

En una medición del entorno de desarrollo, 200 actualizaciones con historial lleno pasaron de **3,63 s a 0,37 s** frente a la implementación anterior. Es una medición del renderizado de terminal, no una promesa de aceleración de toda la aplicación ni una prueba en la notebook física. Se puede repetir con `tests/benchmark_terminal.py` usando el mismo intérprete para ambas versiones.

## Instalación y arranque

Requiere Linux y Python 3.10 o superior. En Linux Mint 22.3 se puede usar Python 3.12. Con [uv](https://docs.astral.sh/uv/):

```bash
cd IDE-PERSONAL
uv venv .venv
uv pip install --python .venv/bin/python -r pyproject.toml --extra wheels ruff uv
# Para el autocompletado y la validación oficial de Actions, con Node.js 20+ y npm
npm ci --prefix tools/actions --ignore-scripts
source .venv/bin/activate
python main.py /ruta/a/tu/proyecto
```

La instalación lee las dependencias del manifiesto y ejecuta el proyecto desde su código fuente. No es necesario iniciar Docker, PostgreSQL, MongoDB o Redis para usar el IDE. El control opcional de servicios requiere systemd y polkit en el sistema local.

## Atajos

| Acción | Atajo |
| --- | --- |
| Ejecutar archivo activo | F5 / Ctrl+R |
| Detener ejecución | Shift+F5 |
| Interrumpir trabajo en terminal | Ctrl+C |
| Abrir carpeta | Ctrl+O |
| Guardar / guardar todo | Ctrl+S / Ctrl+Shift+S |
| Formatear con Ruff | Ctrl+Shift+F |
| Autocompletado | Ctrl+Espacio |
| Siguiente problema de YAML o Actions | F8 |
| Mostrar panel lateral | Ctrl+B |
| Mostrar terminal | Ctrl+J / Ctrl+` |
| Pantalla completa | F11 |
| Copiar / pegar en terminal | Ctrl+Shift+C / Ctrl+Shift+V |
| Desplazar historial de terminal | Shift+PageUp / Shift+PageDown |

## Validación

```bash
source .venv/bin/activate
QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -v
python tests/benchmark_terminal.py
```

Las pruebas funcionales cubren ejecución y guardado, rutas con caracteres especiales, selección del intérprete, bloqueo de ejecuciones simultáneas, cierre con cambios pendientes, tamaños de ventana reducidos, autocompletado Jedi y terminal real: entrada, salida abundante, colores ANSI, secuencias partidas, redimensionado, interrupción, historial y recogida de procesos. También verifican que un servidor HTTP siga respondiendo y conservando sus mensajes al achicar, ocultar y minimizar la terminal, y comprueban la posición y el dibujo del cursor.

El modo `offscreen` permite validar sin un escritorio. La apariencia y el rendimiento final deben comprobarse también en el equipo físico. La terminal implementa el subconjunto VT soportado por pyte; no pretende sustituir todas las funciones de un emulador de terminal dedicado.
