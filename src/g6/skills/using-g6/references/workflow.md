## Workflow route

- **workflow.** G6's local record of its own review work, on by default and off when `G6_WORKFLOW_RECORD=off` is set
  where the server is registered: `g6_workflow_export`, `g6_workflow_correct`, `g6_workflow_delete`, `g6_suggestion_decide` and
  `g6_feedback`. `g6_record` reads it back. Never write its files or answer its dialogs for the person.
