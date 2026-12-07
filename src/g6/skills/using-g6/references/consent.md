## Consent route

G6 uses the calling Claude Code / Codex sign-in by default for tool-less completions when installed, then the other
installed host; with neither installed, model steps refuse and plain code continues. Key-file
`G6_LLM_PROVIDER=none` opts out; `G6_DISABLE_LLM` in the file or environment stops calls. Explicit tool sessions, including scouts,
need their provider named in the key file. A different provider asks first.

Scouts run only when the person enrols them with `G6_LLM_PROVIDER=claude_code` for Claude Code or
`G6_LLM_PROVIDER=codex` for Codex in their key file. Own-provider scouts ask no dialog. With no provider filed,
scouts are off; the default critic still follows the one-dialog repository review rule below. That dialog never enrols scouts.

Only current supplied bytes, declared repositories inside protocol client roots, the generic model-input scope and G6 operational data qualify
for the same-provider model exemption. Missing roots grant no repository authority. Agent environments, knowledge,
retained records and other sources still need a grant. Revoke or decline, including a containing folder's negative
decision, wins; sends are disclosed before handoff. An unsaved decline still stops this process's sends for that pair.
Client names are self-declared; installation does not establish a working sign-in. MCP replies and transport handoffs
exclude this model exemption: retained bytes still require a grant.

The Stop review's other-family reviewer asks once per repository through `g6_cloud_grant` with the
`review:<repository hash>` scope named by the prompt hint. One client dialog names the sign-in provider, the purpose
(G6's reviews of this repository's changes), and every covered source: repository files, each task's text including
future tasks, and G6-built model inputs, including completion text and retained results from those sources. A yes
persists this repository/purpose grant in the existing consent store; no key-file line is needed. Later reviews ask
nothing; another repository asks once. Hook-owned task text retains its `review-task:<repository hash>` provenance.
Other purposes, repositories, unknown sources and unrelated unshared carried sources are not covered. A no for a
provider withdraws every earlier grant for it. The review report says independent review is off and names the client
dialog grant needed to turn it on. `G6_LOOP_CRITIC=off` in the person's key file is their optional off switch.

Outside that model exemption, the consent rule remains:

- **consent.** Nothing of the person's reaches a cloud model without their grant; without one, results are withheld
  and local work goes on. `g6_cloud_grant` asks them in the client's dialog; `g6_cloud_revoke`, `g6_cloud_grants`
  and `g6_disclosures` withdraw, list and read what was attempted. Never grant for the person.
