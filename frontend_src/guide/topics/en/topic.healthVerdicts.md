---
{ "id": "topic.healthVerdicts", "title": "Verdicts on a Finding", "parent": "window.healthDetails", "order": 11, "keywords": ["verdict", "review", "overrule"], "sectionKeywords": { "shown": ["needs attention", "probably fine", "unsure", "severity", "reason", "shared cause"], "yours": ["overrule", "administrator verdict", "mark"] } }
---
The [review](guide:topic.healthReview#verdicts) gives each finding it judges a verdict. See it and overrule it in [{{label:health.detailsTitle}}](guide:window.healthDetails#judgement).

## What a verdict changes {#shown}

If the review judged the finding real, {{label:health.verdictReal}} shows in the top row, and if it changed the severity, you see the new one. A {{label:health.verdictExpected}} verdict replaces the severity, but an {{label:health.verdictUnsure}} verdict shows next to it. If the review gave a reason, the {{label:health.sectionWhy}} section shows it.

For many problems, the {{label:health.sectionWhy}} section also says what usually causes them or why they matter. For a {{label:health.verdictExpected}} verdict, it leaves that out and shows only the review's reason.

If the verdict is {{label:health.verdictExpected}}, the {{label:health.sectionTodo}} section says there's nothing to do now and gives the step to take if the problem keeps happening.

The review can also name a cause that several findings share. In the [summary](guide:window.healthSummary#review), that cause heads the group of findings it explains. In the {{label:health.sectionWhy}} section, you see it only when the review gave the finding no reason of its own.

The review never judges a security finding.

## Your verdict {#yours}

Your verdict replaces the review's for every administrator and lasts as long as the finding does. Later reviews skip the finding while your verdict stands.

If two administrators set a verdict on the same finding, the later one replaces the earlier one.
