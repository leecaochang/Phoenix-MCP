---
{ "id": "topic.healthAccess", "title": "How Health Access Works", "parent": "workspace.health", "order": 7, "keywords": ["grant", "consent", "Health access", "Health agent"], "sectionKeywords": { "reach": ["read", "fix", "approval", "current scan", "Security Checkup", "users", "tokens", "YAML"], "limits": ["2 minutes", "slow fix", "restart", "administrator", "cancel fixes", "other administrators"], "kill-switch": ["kill switch", "stop scan"] } }
---
The Health agent needs Health access to read the home and propose fixes. It lasts one hour unless you extend it, and it works only for the administrator who agreed to it.

Related: [Health access](guide:window.healthSummary#access)

## What the agent can reach {#reach}

The agent can fix only findings from the current scan, and only with each finding's own fix. Every fix waits for your approval.

The Security Checkup reads users, sign-in sessions, tokens, and Phoenix's own keys. To keep these out of the scan, disable the Security Checkup in [{{label:settings.healthLabel}}](guide:window.settingsHealth#security). The {{label:health.sectionTidy}} category still reads your YAML files to find helpers and scripts that nothing uses.

The agent can also read your YAML files, except `secrets.yaml`, to explain a YAML finding or propose a fix for it. Phoenix masks values whose names mark them as passwords or keys.

## When it ends {#limits}

A fix needs at least 2 minutes of Health access left, and a slow fix needs more. If you approve one with less time left, Phoenix cancels it instead of running it.

Other administrators start their own Health access. A Home Assistant restart doesn't end yours, but if you stop being an administrator, it ends early. When it ends, Phoenix cancels its fixes still waiting for approval.

## With the kill switch on {#kill-switch}

While the [{{label:settings.killSwitchCard}}](guide:topic.killSwitch) is on, you can't scan, re-open or extend Health access, use **{{label:health.toolAsk}}**, check a finding again, translate the review, or queue a fix. Turning the switch on stops a running scan and ends all Health access.
