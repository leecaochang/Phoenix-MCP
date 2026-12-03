# Phoenix MCP

[![HACS](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml)
[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.7%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | [Español](README.es.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Deutsch](README.de.md) | [Nederlands](README.nl.md) | [Polski](README.pl.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | **한국어** | [Русский](README.ru.md) | [Svenska](README.sv.md) | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)

![작동 중인 Phoenix MCP](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP는 Home Assistant용 다른 MCP 서버와 다르게 작동합니다. 전체 액세스로 시작하는 대신 액세스 권한 없이 시작합니다. 작업마다 액세스 키를 만들면 그 키는 선택한 도구와 엔티티에만 접근할 수 있습니다. 에이전트에게는 접근할 수 없는 엔티티가 존재하지 않는 엔티티와 똑같이 보입니다.

추가 안전 계층인 [MESA](https://github.com/leecaochang/mesa-core)는 액세스 키가 무엇을 허용하든 상관없이 엔티티를 확인 필수로 만들거나 접근 불가로 만들 수 있습니다. 에이전트는 장기 액세스 토큰(LLAT)이 필요하지 않습니다. LLAT을 주면 계정에 대한 전체 액세스 권한을 주게 되기 때문입니다.

- 변경 사항을 먼저 미리 보고 승인할 수 있으며, 대부분 되돌릴 수 있습니다.
- 도구 호출을 최소화하도록 설계되어 복잡한 쿼리도 더 빠르게 끝납니다.
- ESPHome, Zigbee, Matter, Z-Wave, Music Assistant 기기를 관리합니다.
- 모든 작업이 기본적으로 기록되며, 로그는 따라가기 쉬운 대화 형식으로 표시됩니다.
- 제공업체의 API 키를 추가하고 Home Assistant 안에서 집과 대화하세요. 외부 앱은 필요하지 않습니다.
- OAuth 로그인 또는 액세스 키로 앱을 연결하세요. Phoenix가 Claude Code, Codex, Cursor 등에 맞는 정확한 설정 명령을 보여 줍니다.
- 결정 제공업체를 사용하면 클라우드 또는 로컬 모델이 간단한 명령을 실행하므로 주 AI 모델을 덜 사용합니다.
- Home Assistant 자체의 음성 에이전트, 데이터 생성, 이미지 생성, Assist 도구 제공업체, 결정 제공업체 기능과 연동하여 원하는 모델로 Phoenix의 전체 보안 프레임워크를 활용하세요.
- AI 모델의 도움으로 Home Assistant 상태를 종합적으로 점검하면, Phoenix가 직접 또는 에이전트를 통해 수리를 관리하도록 안내합니다.

Phoenix MCP는 Home Assistant 안에서 완전히 실행되며 배포할 별도 서비스가 없습니다. 26개의 API 제공업체를 지원하며, Ollama, llama.cpp, vLLM 같은 로컬 서버도 포함됩니다. 패널은 16개 언어로 제공됩니다.

안내형 설정으로 설치부터 작동하는 에이전트까지 몇 분 안에 갈 수 있습니다. 그 뒤에는 구성을 읽고, 제어하고, 작성하는 184개의 도구가 있습니다. 패널은 익숙한 창 방식 인터페이스를 사용합니다. 전체 문서가 내장되어 있습니다.

## 스크린샷

![액세스 키 창과 권한 트리](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/01-access-keys.png)

**액세스 키**에서는 에이전트마다 자체 키를 갖습니다. **페르소나**를 선택한 다음 **권한 트리**에서 접근할 수 있는 범위를 단일 엔티티까지 정하세요.

![대시보드 카드 미리 보기가 있는 승인 요청](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/02-approvals.png)

**승인**에서는 대시보드 카드가 추가되기 전에 미리 봅니다. 여기서는 에이전트가 카드 추가를 요청했고, **승인**을 선택하기 전까지는 아무것도 바뀌지 않습니다.

![대시보드 위에 열린 Agent Chat](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/03-agent-chat.png)

**Agent Chat**은 Home Assistant 어디에서나 사용할 수 있습니다. 여기서는 카드를 만든 다음 변경하기 전에 승인을 기다립니다.

![상태 점검은 시스템의 문제를 검사하고 수리를 도와줍니다](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/04-health.png)

**상태 점검**은 로컬 또는 클라우드 AI 모델에 설치 내용을 검토하고 개선 사항을 제안하도록 요청합니다.

## 문서

대화형 가이드가 내장되어 있습니다. **Phoenix MCP** 패널을 열고 **도움말** 메뉴에서 **가이드**를 선택하세요. 모든 창과 설정, 권한, 기능, 보안을 설명합니다. 작업하는 동안 가이드가 선택한 항목을 따라가며 전체 검색도 가능합니다.

<!-- ha-marketplace:exclude-start -->

## 요구 사항

- Home Assistant 2026.7.0 이상.

## 설치

이 버튼을 선택하면 내 Home Assistant에서 Phoenix MCP가 열립니다:

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

또는 직접 설치하세요.

**Home Assistant 2026.11 이상**

1. **설정 > 마켓플레이스**로 이동하여 **둘러보기**를 선택하고 `Phoenix MCP`를 검색합니다.
2. Phoenix MCP를 열고 **설치**를 선택합니다. Home Assistant를 다시 시작하라는 요청이 있을 때만 다시 시작하세요.

**Home Assistant 2026.7부터 2026.10까지**

1. HACS를 열고 `Phoenix MCP`를 검색합니다.
2. Phoenix MCP를 열고 **다운로드**를 선택합니다.
3. Home Assistant를 다시 시작합니다.

**수동 설치**

1. `custom_components/phoenix_mcp` 폴더를 Home Assistant 설정 디렉터리의 `custom_components` 폴더에 복사합니다.
2. Home Assistant를 다시 시작합니다.
<!-- ha-marketplace:exclude-end -->

## 시작하기

설치 후 이 버튼을 선택하여 Phoenix MCP를 Home Assistant에 추가하세요:

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

또는 **설정 > 기기 및 서비스 > 통합 구성 요소 추가**로 이동하여 **Phoenix MCP**를 검색하세요. 단일 단계 설정을 완료한 다음 사이드바에서 **Phoenix MCP** 패널을 열고 **에이전트 설정**을 선택하세요. 마법사가 액세스 키 생성, 키가 할 수 있는 일 선택, Agent Chat 또는 외부 앱 연결을 안내합니다.

## 문제 및 피드백

문제는 [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues)에서 보고해 주세요.

<!-- ha-marketplace:exclude-start -->
## 향후 지원 안내

Phoenix MCP v2.3.0은 Home Assistant 2026.7부터 2026.10까지 지원하는 마지막 버전입니다. 다음 Phoenix 버전에는 Home Assistant 2026.11.0 이상이 필요합니다.

- **Home Assistant 2026.11 이상인 경우:** 별도로 할 일은 없습니다.
- **Home Assistant 2026.7부터 2026.10까지인 경우:** 2.3.x를 계속 사용할 수 있지만, Phoenix MCP 업데이트와 보안 수정을 계속 받으려면 Home Assistant를 2026.11 이상으로 업데이트하세요.
<!-- ha-marketplace:exclude-end -->
