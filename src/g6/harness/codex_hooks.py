# SPDX-License-Identifier: Apache-2.0
"""Codex protocol adapter; all Codex hook names and shapes live here.

Based on the supplied codex-cli 0.165.0 probe results and hooks documentation.
No transcript format is assumed. Review
behaviour belongs to completion_hook and completion_loop, shared with Claude.
"""
from __future__ import annotations

from g6.core import fs_probe as _fs_probe

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

from g6.core.decoder_limits import json_value
from g6.harness import completion_hook as shared

CLIENT = "codex"
PROVIDER = "openai:codex"
EVENTS = {"prompt": "UserPromptSubmit", "stop": "Stop"}
OUTPUT_UNSUPPORTED = "G6_E_CODEX_HOOK_OUTPUT_UNSUPPORTED"
INVALID = "G6_E_CODEX_HOOK_INPUT"
FAILED = "G6_E_CODEX_HOOK_FAILED"
CONFIG_ERROR = "G6_E_CODEX_HOOK_CONFIG"
UNKNOWN_EXECUTION = ("Hooks run under codex exec. Whether MCP elicitation reaches a person there, and whether "
                     "systemMessage is shown in interactive Codex, are unknown. No missing dialog grants sharing.")
STEP = "Run g6 doctor to check G6's Codex hooks."
INVALID_MESSAGE = f"[{INVALID}] G6 did not run: the hook event is not supported. {STEP}"
TRUST = ("In Codex, open /hooks, review G6's commands and trust their exact definitions. "
         "Installed is not trusted; an untrusted hook is skipped without any message. " + UNKNOWN_EXECUTION)


class _InputRefused(ValueError):
    """An unsupported input, distinct from a failure inside the shared hook."""


def hook_path() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "hooks.json"


def configuration() -> dict:
    """Command-string form only: the supplied facts establish no exec-form args."""
    from g6.harness import completion_loop as loop

    def handler(name, timeout):
        argv = [sys.executable, "-P", "-m", __name__, name]
        command = subprocess.list2cmdline(argv) if os.name == "nt" else shlex.join(argv)
        return [{"hooks": [{"type": "command", "command": command, "timeout": timeout}]}]

    return {"hooks": {EVENTS["prompt"]: handler("prompt", loop.SCOUTS_S + 120),
                      EVENTS["stop"]: handler("stop", loop.STOP_S + 120)}}


def normalize(event: object, name: str) -> dict:
    if not isinstance(event, dict) or event.get("hook_event_name") != EVENTS[name]:
        raise _InputRefused(INVALID)
    if not all(isinstance(event.get(key), str) and event[key].strip() for key in ("session_id", "cwd")):
        raise _InputRefused(INVALID)
    if name == "stop" and (not isinstance(event.get("stop_hook_active"), bool)
                           or not isinstance(event.get("last_assistant_message", ""), (str, type(None)))):
        raise _InputRefused(INVALID)
    if name == "prompt" and not isinstance(event.get("prompt"), str):
        raise _InputRefused(INVALID)
    # Never parse a Codex transcript as Claude's, or let the two clients collide
    # on a same-named session folder.
    return {key: value for key, value in {**event, "session_id": f"{CLIENT}:{event['session_id']}"}.items()
            if key != "transcript_path"}


def refusal(code: str, text: str, *, name: str = "stop") -> dict:
    reason = f"[{code}] {text}"
    if name == "prompt":
        # The shared prompt hook's failures let the prompt proceed. Context is
        # established here; Stop-only termination fields are not assumed for it.
        return {"hookSpecificOutput": {"hookEventName": EVENTS["prompt"], "additionalContext": reason}}
    # continue:false overrides continuation, including a block decision. This is
    # an ended turn, never a retry prompt that could loop on an unsupported shape.
    return {"continue": False, "decision": "block", "reason": reason}


def translate(name: str, result: dict) -> dict:
    if name == "prompt":
        if result == {}:
            return {}
        output = result.get("hookSpecificOutput", {})
        if set(result) == {"hookSpecificOutput"} and set(output) == {"hookEventName", "additionalContext"}:
            return result
    elif result == {} or (set(result) == {"decision", "reason"} and result["decision"] == "block"):
        return result
    elif set(result) == {"systemMessage"}:
        return result
    return refusal(OUTPUT_UNSUPPORTED, "G6 cannot express this hook result in the supplied Codex protocol.", name=name)


def _record_ruling(event: dict, code: str) -> None:
    """A local ruling, with no task or report text copied into the event."""
    try:
        from g6.harness.workflow import adapters
        from g6.harness.workflow.record import now

        asked = shared._task(shared.folder(event["session_id"]))
        adapters.observe_task(asked["repo"], asked["task"], "hook_refused", f"{event['session_id']}:{code}", at=now(),
                              data={"client": CLIENT, "code": code})
    except Exception:  # noqa: BLE001 - recording cannot alter a hook decision
        pass


def handle(name: str, event: object) -> dict:
    normalized = normalize(event, name)
    result = (shared.on_stop(normalized, client=CLIENT, provider=PROVIDER) if name == "stop"
              else shared.on_prompt(normalized, client=CLIENT))
    output = translate(name, result)
    if "systemMessage" in output:
        session = shared.folder(normalized["session_id"])
        try:
            report = shared.current(normalized["session_id"], shared._task(session)) / "report.md"
            exists = _fs_probe.is_file(report)
        except (OSError, ValueError):
            exists = False
        if exists:
            output = {"systemMessage": output["systemMessage"] +
                      f"\n\nRead a completed review's saved report at {report}. "
                      "Codex exec does not show systemMessage to the person or model."}
    context = output.get("hookSpecificOutput", {}).get("additionalContext", "")
    if output.get("continue") is False or context.startswith(f"[{OUTPUT_UNSUPPORTED}]"):
        _record_ruling(normalized, OUTPUT_UNSUPPORTED)
    return output


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    name = "prompt" if args and args[0] == "prompt" else "stop"
    output = {}
    if not os.environ.get(shared.CHILD):
        try:
            if len(args) != 1 or args[0] not in EVENTS:
                raise _InputRefused(INVALID)
            try:
                event = json_value(sys.stdin.buffer.read().decode("utf-8"))
            except (ValueError, UnicodeError):
                raise _InputRefused(INVALID) from None
            output = handle(args[0], event)
        except _InputRefused:
            output = refusal(INVALID, INVALID_MESSAGE.split("] ", 1)[1], name=name)
        except Exception as exc:  # noqa: BLE001 - emit JSON even when the shared hook fails
            print(f"G6's Codex hook step did not finish: {type(exc).__name__}", file=sys.stderr)
            output = refusal(FAILED, "G6's hook step did not finish; no completed review is established. " + STEP,
                             name=name)
    print(json.dumps(output, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
