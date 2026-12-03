# Phoenix MCP

[![HACS](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml)
[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.7%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | **Español** | [Français](README.fr.md) | [Italiano](README.it.md) | [Deutsch](README.de.md) | [Nederlands](README.nl.md) | [Polski](README.pl.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Русский](README.ru.md) | [Svenska](README.sv.md) | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)

![Phoenix MCP en acción](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP funciona de forma distinta a otros servidores MCP para Home Assistant. En lugar de empezar con acceso total, empieza sin ninguno. Creas una clave de acceso para cada tarea, y esa clave solo puede alcanzar las herramientas y entidades que elijas. Para un agente, una entidad a la que no puede acceder se ve igual que una que no existe.

Una capa de seguridad adicional, [MESA](https://github.com/leecaochang/mesa-core), puede exigir confirmación para una entidad o dejarla fuera de alcance, sea lo que sea que permita una clave de acceso. Los agentes nunca necesitan un token de acceso de larga duración (LLAT), que les daría acceso completo a tu cuenta.

- Los cambios se pueden previsualizar y aprobar antes, y la mayoría se pueden deshacer.
- Diseñado para minimizar las llamadas a herramientas, de modo que las consultas complejas terminan más rápido.
- Gestiona dispositivos ESPHome, Zigbee, Matter, Z-Wave y Music Assistant.
- Cada operación se registra de forma predeterminada, y los registros se presentan en un formato conversacional fácil de seguir.
- Añade la clave de API de tu proveedor y chatea con tu hogar dentro de Home Assistant. No hace falta ninguna aplicación externa.
- Conecta tus aplicaciones con inicio de sesión OAuth o con una clave de acceso. Phoenix muestra el comando de configuración exacto para Claude Code, Codex, Cursor y otras.
- Un proveedor de decisiones permite que un modelo en la nube o local ejecute comandos sencillos, así que se usa menos tu modelo de IA principal.
- Intégralo con las funciones propias de Home Assistant (Agente de voz, Generación de datos, Generación de imágenes, Proveedor de herramientas de Assist y proveedor de decisiones) para que obtengan todo el marco de seguridad de Phoenix con el modelo que elijas.
- Realiza una auditoría de salud completa de Home Assistant con la ayuda de tu modelo de IA, y Phoenix te guiará para gestionar las reparaciones tú mismo o mediante un agente.

Phoenix MCP se ejecuta por completo dentro de Home Assistant, sin ningún servicio aparte que desplegar. Funciona con 26 proveedores de API, incluidos servidores locales como Ollama, llama.cpp y vLLM, y el panel está disponible en 16 idiomas.

Una configuración guiada te lleva de la instalación a un agente en funcionamiento en pocos minutos. Detrás hay 184 herramientas para leer, controlar y crear tu configuración. El panel usa una interfaz de ventanas familiar. La documentación completa está integrada.

## Capturas de pantalla

![Ventana Claves de acceso con el Árbol de permisos](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/01-access-keys.png)

En **Claves de acceso**, cada agente tiene su propia clave. Elige una **Persona** y usa el **Árbol de permisos** para decidir a qué puede acceder, hasta una sola entidad.

![Solicitud de aprobación con la vista previa de una tarjeta del panel de control](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/02-approvals.png)

En **Aprobaciones** previsualizas una tarjeta del panel de control antes de que se añada. Aquí un agente pidió añadir una, y nada cambia hasta que elijas **Aprobar**.

![Agent Chat abierto sobre un panel de control](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/03-agent-chat.png)

**Agent Chat** está disponible en todo Home Assistant. Aquí crea una tarjeta y espera tu aprobación antes de cambiar nada.

![La Revisión de salud analiza tu sistema en busca de problemas y te ayuda a repararlos](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/04-health.png)

**Salud** pide a tu modelo de IA, local o en la nube, que revise tu instalación y sugiera mejoras.

## Documentación

Hay una guía interactiva integrada: abre el panel **Phoenix MCP** y elige **Guía** en el menú **Ayuda**. Explica cada ventana y cada ajuste, los permisos, las capacidades y la seguridad. Mientras trabajas, la Guía sigue lo que has seleccionado y permite buscar en todo su contenido.

<!-- ha-marketplace:exclude-start -->

## Requisitos

- Home Assistant 2026.7.0 o posterior.

## Instalación

Selecciona este botón para abrir Phoenix MCP en tu Home Assistant:

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

O instálalo tú mismo.

**Home Assistant 2026.11 o posterior**

1. Ve a **Configuración > Marketplace**, selecciona **Explorar** y busca `Phoenix MCP`.
2. Abre Phoenix MCP y selecciona **Instalar**. Reinicia Home Assistant solo si te lo pide.

**Home Assistant 2026.7 a 2026.10**

1. Abre HACS y busca `Phoenix MCP`.
2. Abre Phoenix MCP y selecciona **Descargar**.
3. Reinicia Home Assistant.

**Instalación manual**

1. Copia la carpeta `custom_components/phoenix_mcp` en la carpeta `custom_components` del directorio de configuración de Home Assistant.
2. Reinicia Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Primeros pasos

Después de la instalación, selecciona este botón para añadir Phoenix MCP a Home Assistant:

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

O ve a **Configuración > Dispositivos y servicios > Añadir integración** y busca **Phoenix MCP**. Completa la configuración de un solo paso, abre el panel **Phoenix MCP** en la barra lateral y elige **Configurar un agente**. Un asistente te guía para crear una clave de acceso, decidir lo que puede hacer y conectar Agent Chat o una aplicación externa.

## Incidencias y comentarios

Informa de las incidencias en [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues).

<!-- ha-marketplace:exclude-start -->
## Aviso sobre el soporte futuro

Phoenix MCP v2.3.0 es la última versión compatible con Home Assistant 2026.7 a 2026.10. La próxima versión de Phoenix requerirá Home Assistant 2026.11.0 o posterior.

- **En Home Assistant 2026.11 o posterior:** no necesitas hacer nada.
- **En Home Assistant 2026.7 a 2026.10:** puedes seguir usando la versión 2.3.x, pero para seguir recibiendo las actualizaciones y correcciones de seguridad de Phoenix MCP, actualiza Home Assistant a la versión 2026.11 o posterior.
<!-- ha-marketplace:exclude-end -->
