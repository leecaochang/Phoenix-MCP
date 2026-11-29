---
{ "id": "wizard.connect", "title": "Connecting an External App", "parent": "workspace.accessKeys", "order": 106, "covers": ["frontend_src/views/OnboardingWizard.tsx"] }
---
Choose your app to get the exact command or configuration, with this key's secret value filled in. Copy it now: Phoenix only stores a hash of the key, and can't show the value again. If you lose it, rotate the key to get a new one.

For ChatGPT, Claude, or their phone apps, select **{{label:wizard.methodOAuth}}**. Those apps sign in with OAuth. Turn on **{{label:oauth.switchLabel}}**, then follow your app's steps. You don't need to copy any secret.

**{{label:wizard.testConnection}}** waits for the app's first request. **{{label:wizard.connectLater}}** finishes now and leaves the test for later.

While you're on this step, Phoenix tells you when an app signs in with this key or an agent sends its first request. After that, **{{label:wizard.next}}** skips the test.

When the OAuth approval dialog lists more than one key, select this one. The key whose sign-in period opened most recently comes first.
