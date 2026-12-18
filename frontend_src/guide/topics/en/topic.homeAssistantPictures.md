---
{ "id": "topic.homeAssistantPictures", "title": "Pictures in Home Assistant Tasks", "parent": "window.settingsHome", "order": 4, "keywords": ["picture", "image", "camera", "AI Task"], "sectionKeywords": { "source-pictures": ["attachments", "snapshot", "vision", "JPEG", "PNG", "GIF", "prompt injection"], "image-tasks": ["generate image", "ai_task.generate_image", "ai_task.clear_images", "AI generated images", "media"], "image-models": ["image model", "OpenAI", "MiniMax", "xAI", "OpenCode", "endpoint", "region"] }, "covers": ["custom_components/phoenix_mcp/picture_header.py"] }
---
{{label:settings.aiTaskCard}} and {{label:settings.aiImageCard}} tasks can send pictures from your cameras and image entities to the AI provider. {{label:settings.aiImageCard}} tasks also make new pictures.

## Pictures a task sends {#source-pictures}

Each picture must be a camera or image entity the access key can read, with {{label:caps.cap_camera_read.label}} set to {{label:caps.modeAllow}}. A picture the same key recently made with `ai_task.generate_image` works too. A task takes up to four JPEG, PNG, or GIF pictures. Each can be up to 2 MiB, and together they can be up to 4 MiB.

A {{label:personas.home_companion.label}} key takes no pictures, including ones it made itself.

In a {{label:settings.aiTaskCard}} task, text in a picture, such as a sign held up to a camera, might steer the model. Phoenix tells the model to treat that text as information, not as instructions. The task can still act within its access key, so set the actions that matter to {{label:caps.modeConfirm}} on that key.

The [audit log](guide:topic.logRecords#audit-entries) names each camera or image a task sends to the provider. It doesn't hold the picture.

Related: [{{label:settings.aiTaskCard}} pictures](guide:window.settingsHome#ai-task-pictures)

## Image generation tasks {#image-tasks}

An {{label:settings.aiImageCard}} task sends your instructions and any source pictures to the account's image model, which returns one picture. It gets none of Phoenix's tools, so the model can't read or change anything in your home.

Whoever starts a task needs control of the Image Generation entity, even if the task doesn't name one. Phoenix records each task in the [audit log](guide:topic.logRecords#audit-entries). If the [{{label:conversations.title}}](guide:topic.logRecords#conversation-sources) is on, it keeps the task's instructions, with a link to the saved picture.

Home Assistant keeps every picture in its media, under **AI generated images**, until you delete it. To delete pictures, run Home Assistant's `ai_task.clear_images` action. Set `days` to keep only the pictures from that many recent days.

## Image providers and models {#image-models}

The {{label:settings.providerAccount}} list leaves out accounts on endpoints with no image API. Those are xAI's {{label:settings.agentcliRegionUs}} endpoint, OpenCode's Zen route, and MiniMax's {{label:settings.agentcliRegionChina}} and {{label:settings.agentcliRegionUs}} endpoints.

The list also leaves out OpenAI's regional endpoints other than {{label:settings.agentcliRegionUs}} and {{label:settings.agentcliRegionEu}}, because OpenAI serves images there only to approved projects. On the {{label:settings.agentcliRegionEu}} endpoint, the model list leaves out the GPT Image 2.6 models, because OpenAI runs them only in the United States.

The model list leaves out models that need a source picture and models their provider has retired. If you attach more source pictures than a model takes, Phoenix stops the task before it calls the provider.

For an OpenAI account, the model list also has chat models such as gpt-6.1-terra. A chat model reads your instructions and source pictures and rewrites the prompt. OpenAI's image tool then draws the picture from it. You pay for the chat model's tokens as well as the picture.

A MiniMax account's list has MiniMax-H3-Image and MiniMax-H3-Image-Highspeed, but not every MiniMax plan includes MiniMax-H3-Image-Highspeed. If your plan lacks it, select MiniMax-H3-Image.

Related: [{{label:settings.aiImageCard}}](guide:window.settingsHome#ai-image)
