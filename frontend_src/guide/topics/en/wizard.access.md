---
{ "id": "wizard.access", "title": "Granting Access to One Light", "parent": "workspace.accessKeys", "order": 103, "covers": ["frontend_src/views/OnboardingWizard.tsx"] }
---
A new key can't reach any device until you grant it something. Grant one light you can see, so the test shows everything working.

The **light** group lists your light devices, and any lights that belong to no device. Open the group and then the device that has your light, or find the light with the filter box.

Each row has four buttons: N follows the level above, R allows reading, W allows reading and control, and D denies access. Select **W** on a light. **{{label:wizard.next}}** stays grayed out until you set something to W, because R isn't enough for the test.

Related: [Setting access](guide:window.permissions#states)

A grant on a device covers its entities. A grant on the whole light domain covers every light, including ones added later.

If Home Assistant has no lights, the step says so and shows **{{label:wizard.showAllDevices}}** beside the message. Select it to list every domain and grant another device instead. Grant more later in the {{label:accessKeys.permissionsTree}}.
