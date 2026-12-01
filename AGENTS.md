# Working on the dementia companion

Use [the project roadmap](PROJECT_PLAN.md) for phase scope, pilot assumptions, and acceptance scenarios. The first implementation milestone is a mobile browser conversation using one synthetic family profile. Keep the voice gateway and the conversation memory service shared between browser and telephone.

## Skills for implementation

| Work | Skill | Apply it to |
| --- | --- | --- |
| Phase breakdown | `concise-planning` (available in the development environment) | Turn a phase into a demonstrable user journey and verify its exit conditions |
| Mobile web | `shadcn` and `ui-a11y` (available in the development environment) | Compose caregiver drawers and dialogs, preserve visible actions and focus, and pair static review with manual device and screen-reader tests |
| Household data | [privacy-by-design](.agents/skills/privacy-by-design/SKILL.md) | Scope permissions, document consent and provider data flows, and exercise deletion and restore |
| Long-term recall | [rag-engineer](.agents/skills/rag-engineer/SKILL.md) | Filter by person and permission, track source versions, and measure retrieval separately from response quality |
| Conversation quality | [llm-evaluation](.agents/skills/llm-evaluation/SKILL.md) | Maintain synthetic cross-session, uncertainty and medication fixtures, and calibrate scores with human review |
| Phone integration | [twilio-communications](.agents/skills/twilio-communications/SKILL.md) | Verify webhook signatures, recipient consent, opt-out, call identity and handling of repeated callbacks |

The four project-local skill directories are copied from the upstream `skills/` directory at commit `560a2b034d8ce3eb90445841ab6a53df7132926a`. Preserve upstream attribution and bundled references when updating. Their examples are development guidance. Use current provider contracts and project tests when implementing them. [Bundle catalog](https://github.com/sickn33/agentic-awesome-skills/blob/560a2b034d8ce3eb90445841ab6a53df7132926a/docs/users/bundles.md) · [Pinned source tree](https://github.com/sickn33/agentic-awesome-skills/tree/560a2b034d8ce3eb90445841ab6a53df7132926a/skills)
