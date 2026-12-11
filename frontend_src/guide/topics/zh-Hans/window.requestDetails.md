---
{ "id": "window.requestDetails", "title": "{{label:workspace.requestDetails}}", "parent": "workspace.approvals", "order": 3, "keywords": ["参数", "原始", "结果", "错误"] }
---
{{label:workspace.review}} 中所选请求的技术记录。它随工作区在 {{label:workspace.review}} 下方打开；如果关闭了它，可从 **{{label:workspace.options}}** 重新打开。

每个部分都可以折叠，并会为您选择的下一个请求保持折叠或展开状态。

## {{label:approvals.colRequest}} {#request}

显示请求的访问密钥、工具、能力和状态，以及请求发出的时间、过期或决定的时间。如果请求由通过 OAuth 登录的应用发出，也会显示该应用。已决定的请求还会显示结束原因。

## {{label:approvals.detailTabArgs}} {#raw-args}

智能体发送的参数。Phoenix 只隐藏用于登录的内容（例如访问令牌和 API 密钥），以及它自己的内部参数。默认折叠。

## {{label:approvals.detailTabResult}} {#result}

已决定请求的操作返回内容，包括任何错误。

## 一小时之后 {#pruned}

请求决定一小时后，Phoenix 会清除其参数、更改和结果。操作被中断的请求会把这些内容保留七天。已清除的请求仍保留在历史中，并显示其最终状态。{{label:workspace.review}} 不再显示其更改，{{label:approvals.detailTabArgs}}和{{label:approvals.detailTabResult}}为空。
