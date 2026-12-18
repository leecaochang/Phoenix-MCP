# Phoenix MCP

[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.11%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | [Español](README.es.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Deutsch](README.de.md) | [Nederlands](README.nl.md) | [Polski](README.pl.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | **Русский** | [Svenska](README.sv.md) | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)

![Phoenix MCP в работе](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP работает иначе, чем другие MCP-серверы для Home Assistant. Вместо полного доступа он начинает без доступа. Вы создаёте ключ доступа для каждой задачи, и этот ключ может обращаться только к выбранным вами инструментам и объектам. Для агента недоступный объект выглядит так же, как несуществующий.

Защитные барьеры могут сделать объект, устройство, пространство или интеграцию доступными только после подтверждения, только для чтения или скрытыми от всех агентов, что бы ни разрешал ключ доступа. Агентам никогда не нужен долгосрочный токен доступа (LLAT), который дал бы им полный доступ к вашей учётной записи.

- Изменения можно сначала просмотреть и одобрить, а большинство из них можно отменить.
- Разработан так, чтобы сводить к минимуму вызовы инструментов, поэтому сложные запросы выполняются быстрее.
- Управляйте устройствами ESPHome, Zigbee, Matter, Z-Wave и Music Assistant.
- Каждая операция по умолчанию записывается в журнал, а журналы представлены в удобном для чтения формате беседы.
- Добавьте ключ API вашего провайдера и общайтесь со своим домом прямо в Home Assistant. Внешнее приложение не требуется.
- Подключайте свои приложения через вход OAuth или ключ доступа. Phoenix показывает точную команду настройки для Claude Code, Codex, Grok Build и других.
- Провайдер решений позволяет облачной или локальной модели выполнять простые команды, поэтому основная модель ИИ используется реже.
- Подключайтесь к собственным функциям Home Assistant (Голосовой агент, Генерация данных, Генерация изображений, Провайдер инструментов Assist и провайдер решений), чтобы они получили всю систему безопасности Phoenix с моделью по вашему выбору.
- Проведите комплексную проверку состояния Home Assistant с помощью вашей модели ИИ, а Phoenix подскажет, как устранить проблемы самостоятельно или через агента.

Phoenix MCP работает целиком внутри Home Assistant, без отдельной службы для развёртывания. Он поддерживает 27 провайдеров API, включая локальные серверы, такие как Ollama, llama.cpp и vLLM, а панель доступна на 16 языках.

Пошаговая настройка за несколько минут проведёт вас от установки до работающего агента. За ней стоят 178 инструментов для чтения, управления и создания вашей конфигурации. Панель использует привычный оконный интерфейс. Полная документация встроена.

## Снимки экрана

![Окно «Ключи доступа» с деревом разрешений](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/01-access-keys.png)

В разделе **Ключи доступа** у каждого агента свой ключ. Выберите персону в окне **Персона**, затем в окне **Дерево разрешений** определите, к чему у агента есть доступ, вплоть до отдельного объекта.

![Запрос на одобрение с предпросмотром карточки панели](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/02-approvals.png)

В разделе **Одобрения** вы заранее видите карточку панели до её добавления. Здесь агент попросил добавить карточку, и ничего не изменится, пока вы не выберете **Одобрить**.

![Agent Chat поверх панели](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/03-agent-chat.png)

**Agent Chat** доступен везде в Home Assistant. Здесь он создаёт карточку и ждёт вашего одобрения, прежде чем что-либо менять.

![Проверка состояния сканирует вашу систему на наличие проблем и помогает их устранить](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/04-health.png)

**Проверка состояния** просит вашу модель ИИ, локальную или облачную, изучить вашу установку и предложить улучшения.

## Документация

Встроено интерактивное руководство: откройте панель **Phoenix MCP** и выберите **Руководство** в меню **Справка**. Оно объясняет каждое окно и настройку, разрешения, возможности и безопасность. Пока вы работаете, Руководство следует за вашим выбором, и по нему можно искать.

<!-- ha-marketplace:exclude-start -->

## Требования

- Home Assistant 2026.11.0 или новее.

## Установка

Выберите эту кнопку, чтобы открыть Phoenix MCP в вашем Home Assistant:

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

Или установите его самостоятельно.

1. Откройте **Настройки > Marketplace**, выберите **Просмотр** и найдите `Phoenix MCP`.
2. Откройте Phoenix MCP и выберите **Установить**. Перезапускайте Home Assistant, только если он об этом попросит.

**Ручная установка**

1. Скопируйте папку `custom_components/phoenix_mcp` в папку `custom_components` каталога конфигурации Home Assistant.
2. Перезапустите Home Assistant.

## Phoenix MCP Pro

Phoenix MCP Pro является второй редакцией, которую вы добавляете в Marketplace по [её ссылке на GitHub](https://github.com/leecaochang/Phoenix-MCP-Pro). Она добавляет то, что не разрешает Marketplace, например изменение вашей конфигурации YAML, файлов и файлов устройств ESPHome, а также дополнительные исправления в разделе «Проверка состояния». Ключи, персона которых включает возможности Pro, получают их со значением «Подтверждать», а каждая другая возможность Pro изначально имеет значение «Запретить».

Pro заменяет эту редакцию. При переходе отзываются ваши ключи доступа, удаляются учётные записи провайдеров ИИ и сбрасываются некоторые настройки. Защитные барьеры, остальные настройки, журналы и история изменений сохраняются. Страница **Phoenix MCP Pro** в Руководстве объясняет, как перейти на Pro и как вернуться обратно.
<!-- ha-marketplace:exclude-end -->

## Начало работы

После установки выберите эту кнопку, чтобы добавить Phoenix MCP в Home Assistant:

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

Или перейдите в **Настройки > Устройства и службы > Добавить интеграцию** и найдите **Phoenix MCP**. Завершите одношаговую настройку, затем откройте панель **Phoenix MCP** в боковой панели и выберите **Настроить агента**. Мастер проведёт вас через создание ключа доступа, выбор того, что он может делать, и подключение Agent Chat или внешнего приложения.

## Проблемы и отзывы

Сообщайте о проблемах на [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues).
