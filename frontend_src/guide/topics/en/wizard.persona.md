---
{ "id": "wizard.persona", "title": "Choosing a Persona", "parent": "workspace.accessKeys", "order": 101, "covers": ["frontend_src/views/OnboardingWizard.tsx"] }
---
A persona is a starting set of capabilities: which kinds of tools the agent can use, and which ones wait for your approval first.

Phoenix selects {{label:personas.new_user.label}} for you, as a cautious start for a first test. If you already know the agent's job, select another. To change single capabilities later, use [{{label:accessKeys.cardCapabilities}}](guide:window.capabilities).

A persona doesn't decide which devices the agent can reach. You select those later in the wizard. {{label:personas.home_companion.label}} is the exception, because it reaches only household devices.

Related: [What each persona allows](guide:window.persona)
