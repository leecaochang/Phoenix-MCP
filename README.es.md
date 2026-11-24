# Phoenix MCP

[![HACS](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml)
[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.7%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | **Español** | [Français](README.fr.md) | [Italiano](README.it.md) | [Deutsch](README.de.md) | [Nederlands](README.nl.md) | [Polski](README.pl.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Русский](README.ru.md) | [Svenska](README.sv.md) | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)

Phoenix MCP proporciona a tus agentes de IA un acceso seguro y limitado a Home Assistant mediante MCP (Model Context Protocol), un estándar abierto para conectar aplicaciones de IA con herramientas y datos. La seguridad es fundamental al usar IA, y Phoenix MCP ha pasado por muchos meses de desarrollo y revisiones de seguridad. Cada agente tiene su propia clave de acceso, limitada solo a las entidades y capacidades que tú permitas. Una capa de seguridad adicional ([MESA](https://github.com/leecaochang/mesa-core)) puede exigir tu confirmación para una entidad seleccionada o dejarla fuera de alcance, sean cuales sean los permisos concedidos a una clave de acceso.

Phoenix MCP se ejecuta por completo dentro de Home Assistant, sin ningún servicio aparte que desplegar. Usa las aplicaciones que ya tienes, como Claude Code, Cursor, ChatGPT o Gemini CLI, o chatea desde el propio Home Assistant con el proveedor de IA que elijas, en la nube o localmente mediante Ollama.

Una configuración guiada te lleva de la instalación a un agente en funcionamiento en pocos minutos, respaldada por un catálogo de 183 herramientas para leer, controlar y crear tu configuración. Phoenix MCP usa una interfaz de ventanas familiar y personalizable que facilita empezar. La documentación completa está integrada y disponible en todo momento.

## Capturas de pantalla

![Ventana Claves de acceso con el Árbol de permisos](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/01-access-keys.png)

En **Claves de acceso**, cada agente tiene su propia clave. Elige una **Persona** y usa el **Árbol de permisos** para decidir a qué puede acceder, hasta una sola entidad.

![Solicitud de aprobación con la vista previa de una tarjeta del panel de control](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/02-approvals.png)

En **Aprobaciones** previsualizas una tarjeta del panel de control antes de que se añada. Aquí un agente pidió añadir una, y nada cambia hasta que elijas **Aprobar**.

![Agent Chat abierto sobre un panel de control](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/03-agent-chat.png)

**Agent Chat** está disponible en todo Home Assistant. Aquí crea una tarjeta y espera tu aprobación antes de cambiar nada.

![Mi espacio de trabajo con Agent Chat acoplado](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/04-my-workspace.png)

**Mi espacio de trabajo** reúne las ventanas que más usas. Aquí **Agent Chat** aparece junto a **Registro de auditoría** y **Cambios**.

## Idiomas

El panel admite actualmente inglés, español, francés, italiano, alemán, neerlandés, polaco, ruso, chino simplificado, chino tradicional, coreano, japonés, sueco, danés, noruego y finés. Para cambiar el idioma manualmente, abre **Phoenix MCP > Configuración > Idioma** y elige un idioma. Selecciona **Automático** para volver a seguir el idioma del perfil de Home Assistant.

## Documentación

El manual está integrado en el panel: abre el panel **Phoenix MCP** y elige **Guía** en el menú **Ayuda**. Explica cada ventana y cada ajuste, lo que pueden hacer los agentes, los permisos, las capacidades, MESA y la seguridad. Sigue lo que tú seleccionas, y puedes buscar en él. La Guía está escrita en inglés, chino simplificado y chino tradicional. En los demás idiomas solo está traducida su página de bienvenida, y las demás páginas aparecen en inglés.

¿Es tu primera vez? Después de la configuración que se indica más abajo, abre el panel **Phoenix MCP** y elige **Configurar un agente**. Un asistente te guía para crear una clave de acceso, decidir lo que puede hacer y conectar Agent Chat o tu propia aplicación.

## Requisitos

- Home Assistant 2026.7.0 o posterior.
- Una instancia de Phoenix MCP por Home Assistant. Home Assistant instala por ti las dependencias `Babel>=2.18.0`, `jsonschema>=4.26.0` y `maxminddb==3.3.0`. En una instalación de Home Assistant Core también instala los requisitos de las integraciones tras las que se inicia Phoenix MCP, como ZHA, Bluetooth y ESPHome, aunque no las uses.

## Instalación desde Marketplace

En Home Assistant 2026.11 o posterior:

1. Ve a **Configuración > Marketplace** y elige **Añadir desde enlace**.
2. Introduce `https://github.com/leecaochang/Phoenix-MCP` y elige **Añadir**. La primera vez, Marketplace te pedirá que conecte GitHub.
3. Abre Phoenix MCP y elige **Instalar**. Reinicia Home Assistant solo si te lo pide.

Si actualizas desde HACS, Phoenix MCP pasa a Marketplace por sí solo. Conecta GitHub allí para seguir recibiendo actualizaciones.

## Instalación mediante HACS

En Home Assistant 2026.10 o anterior:

1. En HACS, abre el menú de la esquina superior derecha y elige **Repositorios personalizados**.
2. Introduce `https://github.com/leecaochang/Phoenix-MCP`, selecciona **Integración** como categoría y haz clic en **Añadir**.
3. Encuentra Phoenix MCP en la lista de integraciones de HACS, instálalo y reinicia Home Assistant.

¿Prefieres instalar manualmente? Copia la carpeta `custom_components/phoenix_mcp` en el directorio de configuración de Home Assistant, en `custom_components/phoenix_mcp`, y reinicia.

## Configuración

Ve a **Configuración > Dispositivos y servicios > Añadir integración** y busca **Phoenix MCP**. Completa la configuración de un solo paso, abre el panel **Phoenix MCP** en la barra lateral y elige **Configurar un agente**.

## Incidencias y comentarios

Informa de las incidencias en [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues).
