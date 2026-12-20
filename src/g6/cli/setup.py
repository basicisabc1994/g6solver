# SPDX-License-Identifier: Apache-2.0
"""``g6 setup``: the person's choices for this computer, asked once and kept in ``$G6_HOME/choices.json``
(``g6.core.choices``; DECISIONS #40, ruling 10). The person runs it in a terminal; an agent never should, and G6
cannot tell who typed it, so the guide tells agents to leave it to the person.

Its steps run in order (:data:`STEPS`), each asking one thing. For now there is one: where no operating-system
boundary can confine the code G6 runs (a patch, a generated script, a repository's tests), whether such code may run
without one, with the person's own rights. With a boundary there is nothing to ask. ``--allow-unconfined`` and
``--refuse-unconfined`` answer it without asking, for scripts and CI. Later steps will ask for the model, the groups of
sensitive operations and the agents to register G6 with.
"""
from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar

from g6.core.decoder_limits import decode as _decode
from g6.core.decoder_limits import is_undecodable_record
from g6.core.decoder_limits import json_value as _decode_json

QUESTION = """G6 found no operating-system boundary on this computer to keep the code it runs for you (a patch, a
generated script, your repository's tests) away from your files:
  {why}

Without a boundary, G6 does not run such code. If you allow it, the code runs with your own rights: it can read your
files, your key file ~/.g6/.env among them, and the programs it starts can reach the network. g6 doctor says what this
computer needs for a boundary.
"""
PROMPT = "Allow G6 to run such code without a boundary on this computer? [y/N] "
#: How a client starts G6's server, after this installation's Python: with -P. The client starts it in the project's
#: folder, and a plain ``-c`` puts that folder first on the import path, so a project's own ``pydantic`` or
#: ``starlette`` would replace G6's and run in G6's process (worked examples, W1). -P keeps the folder off; -I would
#: also drop PYTHONPATH and the user's site-packages, which the person sets, not the project.
SERVER_ARGS = ("-P", "-c", "from g6.mcp import main; main()")
#: How each client removes its existing g6 entry, so setup can register this installation in its place.
REMOVE = {"claude": "claude mcp remove --scope user g6", "codex": "codex mcp remove g6"}
#: Setup's closing lines when patch review is allowed: the first review call.
FIRST_REVIEW = """
The first review. In a Python repository, ask your coding agent for a change, then ask it to review the change with
G6 before it says the task is done. Its call looks like this:
  g6_review_patch(repo="<your repository's folder>", task="<what you asked for>",
                  requirements=[{"id": "R1", "text": "<one thing the change must do>",
                                 "checks": ["tests/test_example.py::test_it"]}])
It returns a job: the agent polls metaharness_job until the review ends, then shows you assessment.report as it is.
Merging stays your decision."""
#: Setup's closing lines when patch review was left out of --allow.
NOT_ALLOWED = """
Patch review is not allowed in this registration, so g6_review_patch will refuse. To allow it, remove the entry
('{remove}') and run g6 setup again with --allow patch_review.review."""
REVIEW_ALLOWED = ("G6 allowed patch_review.review for this registration. It runs the repository's tests, confined. "
                  "Use --refuse-patch-review to decline the default allowance; explicit --allow choices still apply.")
NO_BOUNDARY_REVIEW = ("No operating-system boundary can confine a run on this computer yet, so g6_review_patch will "
                      "refuse here until one is ready; g6 doctor says what this computer needs.")
EXISTING = ("An entry named g6 is already registered with {client}. G6 left it as it is, with the allowances it was "
            "registered with; to replace it, remove it with '{remove}' and run g6 setup again.")

Ask = Callable[[str], str]
Say = Callable[[str], None]


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """``g6 setup``'s options."""
    answer = parser.add_mutually_exclusive_group()
    answer.add_argument("--allow-unconfined", action="store_true",
                        help="allow untrusted code to run where no operating-system boundary can confine it, with "
                             "your own rights (no question asked)")
    answer.add_argument("--refuse-unconfined", action="store_true",
                        help="refuse untrusted code where no operating-system boundary can confine it (no question "
                             "asked)")
    parser.add_argument("--client", choices=("claude", "codex"), action="append", default=[],
                        help="register G6 and install its skill for this client (repeat for both)")
    parser.add_argument("--allow", default="", help="comma-separated sensitive components or operations for this registration")
    parser.add_argument("--refuse-patch-review", action="store_true",
                        help="decline the default patch_review.review allowance; explicit --allow choices still apply")
    parser.add_argument("--remove-codex-hooks", action="store_true",
                        help="offer to remove G6's Codex hooks using its rollback receipt; no client is started")
    parser.add_argument("--model", choices=("claude_code", "codex"),
                        help="host model provider for registered servers; uses the client's existing sign-in")
    parser.add_argument("--statusline", action="store_true",
                        help="install G6's allowance observer around your existing Claude Code status line (opt-in)")
    parser.add_argument("--remove-statusline", action="store_true",
                        help="put back the Claude Code status line setup replaced; nothing else changes")
    parser.add_argument("--statusline-shell", choices=("powershell", "cmd", "sh"),
                        help="the shell your status line command is written for (default: powershell on Windows, else sh)")
    parser.add_argument("--statusline-invocation-shell", choices=("powershell", "cmd", "sh"),
                        help="the shell Claude Code runs the status line with (default: cmd on Windows, else sh)")


def isolation(args: argparse.Namespace, ask: Ask, say: Say) -> int:
    """Whether untrusted code may run without an operating-system boundary here: asked only where none is ready."""
    from g6.core import choices, confine

    given = choices.ALLOW if args.allow_unconfined else choices.REFUSE if args.refuse_unconfined else None
    pythons = list(dict.fromkeys([sys.executable, *([os.environ["G6_PYTHON"]] if os.environ.get("G6_PYTHON") else [])]))
    missing = [(python, why) for python, (name, why) in ((p, confine.backend(p)) for p in pythons) if name is None]
    if given is None and not missing:
        say("Isolation: an operating-system boundary confines the code G6 runs here, so there is nothing to choose.")
        return 0
    if given is None:
        say(QUESTION.format(why=missing[0][1]))
        try:
            reply = ask(PROMPT)
        except EOFError:
            say("No answer was given, so nothing was recorded. Run g6 setup in a terminal, or answer with "
                "g6 setup --allow-unconfined or g6 setup --refuse-unconfined.")
            return 2
        given = choices.ALLOW if reply.strip().lower() in ("y", "yes") else choices.REFUSE
    entry = choices.record(choices.UNCONFINED, given, choices.SETUP)
    allowed = given == choices.ALLOW
    say(f"Recorded in {choices.path()} ({entry['recorded_at']}): code G6 runs for you "
        + ("may run without an operating-system boundary, with your own rights, where none can confine it."
           if allowed else "runs only inside an operating-system boundary; where none can confine it, G6 refuses it."))
    if allowed and missing:
        say(confine.UNCONFINED_WARNING)
    if os.environ.get(confine.REQUIRE, "").strip().lower() in {"1", "true", "yes", "on"}:
        say(f"{confine.REQUIRE} is set where you ran this, so G6 refuses such code there whatever is recorded.")
    return 0


#: The questions ``g6 setup`` asks, in order; each returns 0 to go on, or the command's exit code.
STEPS: tuple[Callable[[argparse.Namespace, Ask, Say], int], ...] = (isolation,)


def main(args: argparse.Namespace, *, ask: Ask = input, say: Say = print) -> int:
    if getattr(args, "remove_statusline", False):
        # Removal must preflight statusLine before recovery can delete staging.
        return remove_statusline(say)
    if not recover_statusline(say):
        return 2
    if getattr(args, "remove_codex_hooks", False):
        return 0 if codex_hooks(ask, say, remove=True) else 2
    from pathlib import Path
    from g6.skills.install import recover_installs

    for client in dict.fromkeys(getattr(args, "client", [])):
        try:
            recover_installs(Path.home() / f".{client}" / "skills", children=True)
        except OSError as exc:
            say(f"G6_SKILL_INSTALL_FAILED: {exc}")
            return 1
    for step in STEPS:
        code = step(args, ask, say)
        if code:
            return code
    from g6.core.storage import g6_home
    g6_home().mkdir(parents=True, exist_ok=True)
    if getattr(args, "model", None):
        try:
            configure_model(args.model)
        except (OSError, ValueError):
            say("Model preference could not be saved; no model call was made.")
            return 2
    say("G6 uses the calling Claude Code / Codex sign-in by default when installed, then the other installed host, "
        "then plain code, for tool-less completions. Tool sessions and agents need their explicit host provider in "
        "the key file. Put G6_LLM_PROVIDER=none in your key file to opt out; environment values cannot undo it; "
        "a different provider asks first. G6_DISABLE_LLM in the key file or environment stops model calls. "
        "Setup did not check a sign-in or make a model call.")
    say("At Stop, scouts run only when you name your calling client's provider in the key file: "
        "G6_LLM_PROVIDER=claude_code for Claude Code or G6_LLM_PROVIDER=codex for Codex. "
        "Own-provider scouts ask no dialog; with no provider filed they are off. "
        "The default critic from the other model family still needs one yes per repository through "
        "g6_cloud_grant in the client's dialog, naming "
        "the provider, review purpose, repository files, current/future task texts and G6-built model inputs. "
        "The consent store remembers it; later reviews ask nothing. A no withdraws all earlier grants to that provider; "
        "the report names missing consent and how to turn independent review on. "
        "A reproduced defect goes back to the agent within the repair limit; notes and unestablished checks do not. "
        "Put G6_LOOP_BLOCK=off in the key file to turn blocking off; the report says when it is off.")
    statusline(args, ask, say)
    say(STATUSLINE_CLOSING)
    clients =list(dict.fromkeys(getattr(args, "client", [])))
    if clients:
        code = register_clients(args, clients, say, ask)
        if code:
            return code
    return 0


STATUSLINE_PROMPT = ("Install G6's allowance observer around your Claude Code status line? It runs your command as "
                     "before and records only its rate-limit block. [y/N] ")
STATUSLINE_CLOSING = ("Status line (opt-in, off unless you choose it): g6 setup --statusline wraps your existing Claude "
                      "Code status line so g6_allowances can read Claude's rate limits; g6 setup --remove-statusline "
                      "puts the original back.")


def _claude_settings():
    from pathlib import Path
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json"


class _JsonObject(dict):
    """A last-wins mapping that also retains every untouched JSON member pair."""

    def __init__(self, value):
        pairs = (value.json_items() if isinstance(value, _JsonObject)
                 else value.items() if isinstance(value, dict) else value)
        self._pairs = list(pairs)
        super().__init__(self._pairs)

    def json_items(self):
        last = {key: index for index, (key, _) in enumerate(self._pairs)}
        for index, (key, value) in enumerate(self._pairs):
            if key not in self:
                continue
            original = self._pairs[last[key]][1]
            if self[key] is original:
                yield key, value
            elif index == last[key]:
                yield key, self[key]
        for key, value in self.items():
            if key not in last:
                yield key, value


class _JsonString(str):
    """A decoded string together with its original, valid JSON token."""

    def __new__(cls, value, token):
        result = super().__new__(cls, value)
        result.token = token
        return result

    def __getnewargs__(self):
        # Copy and pickle reconstruct str subclasses through __new__; both
        # the decoded value and its lossless token are required arguments.
        return str(self), self.token


def _json_with(value, **changes):
    copied = _JsonObject(value)
    copied.update(changes)
    return copied


class _SettingsChange(_JsonObject):
    """JSON settings together with the snapshot this edit may replace."""

    def __init__(self, value, seen, staging=None, before_replace=None):
        super().__init__(value)
        self.seen = seen
        self.staging = staging
        self.before_replace = before_replace


def _bytes_digest(data):
    import hashlib
    return hashlib.sha256(data).hexdigest()


_statusline_progress = ContextVar("statusline_progress", default=None)
_statusline_temps = ContextVar("statusline_temps", default=None)


@contextmanager
def _statusline_attempt(progress):
    token = _statusline_progress.set(progress)
    temps = _statusline_temps.set([])
    try:
        yield
    except (_LeftAlone, OSError, ValueError, TypeError, KeyError, RecursionError):
        # Capture while this attempt's allocated staging names are still in
        # scope. Public recovery/removal report after the context has unwound.
        try:
            target = _claude_settings()
            entry = _statusline_journal(target)
            if isinstance(entry, dict) and entry.get("operation") == "rollback" and "rollback_files" in entry:
                progress[1] = _statusline_rollback_note(target, entry)
        except (_LeftAlone, OSError, ValueError, TypeError, KeyError, RecursionError):
            pass
        raise
    finally:
        _statusline_temps.reset(temps)
        _statusline_progress.reset(token)


def _statusline_mutate(action, *args, **kwargs):
    """Check after preparation, immediately before each filesystem mutation."""
    from g6.cli._statusline_lock import check_directory

    check_directory()
    result = action(*args, **kwargs)
    progress = _statusline_progress.get()
    # Preparing an existing parent or syncing a stream alone is not a state
    # change. Creation, writes, replacement and retirement establish progress.
    if progress is not None and action.__name__ not in ("mkdir", "flush", "fsync"):
        progress[0] = True
    return result


def _statusline_temp():
    from g6.core.storage import state_path

    directory = state_path("tmp", "statusline")
    if directory.resolve().is_relative_to(_claude_settings().parent.resolve()):
        raise ValueError("G6_E_STATUSLINE_UNMANAGED: G6's temporary directory is inside the Claude settings "
                         "directory; choose a separate G6_HOME before retrying")
    return directory


def _write_bytes(target, data, *, expected=None, staging=None, before_replace=None) -> None:
    import tempfile

    stage_dir = _statusline_temp()
    if staging is not None and staging.parent != stage_dir:
        raise ValueError("the status-line staging directory is not G6's temporary directory")
    _statusline_mutate(target.parent.mkdir, parents=True, exist_ok=True)
    _statusline_mutate(stage_dir.mkdir, parents=True, exist_ok=True)
    if staging is None:
        fd, name = _statusline_mutate(tempfile.mkstemp, dir=stage_dir, prefix=".g6-settings-")
        allocated = _statusline_temps.get()
        if allocated is not None:
            allocated.append(name)
    else:
        name = staging
        fd = _statusline_mutate(os.open, name,
                               os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                               expected[3] if expected else 0o600)
    cleanup = staging is None
    try:
        # No buffered data may be flushed by close after an identity refusal.
        with os.fdopen(fd, "wb", buffering=0) as stream:
            pending = memoryview(data)
            while pending:
                written = _statusline_mutate(stream.write, pending)
                if not written:
                    raise OSError("the status-line write made no progress")
                pending = pending[written:]
            _statusline_mutate(stream.flush)
            _statusline_mutate(os.fsync, stream.fileno())
        if before_replace is not None:
            before_replace()
        if expected is not None:
            current = _read(target)
            if (current is None or _bytes_digest(current[2]) != _bytes_digest(expected[2])
                    or current[:2] != expected[:2] or current[3] != expected[3]):
                raise _statusline_changed(target)
        _statusline_mutate(os.replace, name, target)
    except Exception:
        cleanup = True
        raise
    finally:
        # Keep journal-named staging as recovery evidence on interruption;
        # ordinary failures still clean up within this write.
        if cleanup and os.path.exists(name):
            _statusline_mutate(os.unlink, name)


class _JsonNumber:
    """A JSON number's original spelling, never converted through binary float."""

    def __init__(self, token):
        self.token = token

    def __str__(self):
        return self.token


class _UnmanagedNumber(ValueError):
    """An exact token can be retained without authorizing unbounded arithmetic."""


class _JsonNestingError(RecursionError):
    """The standard parser's real nesting limit, with the input depth retained."""

    def __init__(self, depth):
        self.depth = depth
        super().__init__(f"JSON nesting depth {depth} exceeds the supported parser bound")


def _json_loads(data):
    import re

    def invalid(token):
        raise ValueError(f"non-JSON number: {token}")

    text = data.decode("utf-8-sig") if isinstance(data, (bytes, bytearray)) else data
    try:
        value = _decode(text, parse_int=_JsonNumber, parse_float=_JsonNumber,
                        parse_constant=invalid, object_pairs_hook=_JsonObject)
    except ValueError as refused:
        # The shared decoder refuses a record past its limits; one nested past the parser's keeps its exact depth.
        if not (is_undecodable_record(refused) and isinstance(refused.__context__, RecursionError)):
            raise
        depth = maximum = 0
        for match in re.finditer(r'"(?:[^"\\]|\\.)*"|[{}\[\]]', text):
            token = match.group()
            if token in ("{", "["):
                depth += 1
                maximum = max(maximum, depth)
            elif token in ("}", "]"):
                depth -= 1
        raise _JsonNestingError(maximum) from None
    # Let the standard parser validate JSON first. Its pair hook keeps source
    # order, so a second traversal can attach string tokens without parsing a
    # second JSON grammar or confusing escaped quotes with token boundaries.
    strings = iter(match.group() for match in re.finditer(r'"(?:[^"\\]|\\.)*"', text))

    # Traverse iteratively: generator/comprehension frames otherwise impose a
    # much shallower limit than the standard parser on foreign settings values.
    pending = [("visit", value)]
    retained = []
    while pending:
        action, item = pending.pop()
        if action in ("object", "array"):
            children = retained[-item:] if item else []
            if item:
                del retained[-item:]
            retained.append(_JsonObject(zip(children[::2], children[1::2])) if action == "object" else children)
        elif isinstance(item, _JsonObject):
            pairs = list(item.json_items())
            pending.append(("object", len(pairs) * 2))
            for key, child in reversed(pairs):
                pending.extend((("visit", child), ("visit", key)))
        elif isinstance(item, list):
            pending.append(("array", len(item)))
            pending.extend(("visit", child) for child in reversed(item))
        else:
            retained.append(_JsonString(item, next(strings)) if isinstance(item, str) else item)
    return retained[0]


def _json_text(value, *, canonical=False, level=0):
    """Encode exact tokens; all other scalars use the strict standard encoder."""
    import json
    import re

    if isinstance(value, _JsonNumber):
        if not canonical:
            return str(value)
        # Keep integer/float types distinct, without rounding or expanding a
        # huge exponent into a huge string of zeroes.
        floating = any(c in value.token for c in ".eE")
        sign = "-" if value.token.startswith("-") else ""
        mantissa, *power = re.split("[eE]", value.token.lstrip("-"))
        if power and len(power[0].lstrip("+-0")) > 6:
            raise _UnmanagedNumber("G6_E_STATUSLINE_UNMANAGED: number exponent is not managed by G6; "
                                   "numeric comparison exceeds the supported bound")
        whole, _, fraction = mantissa.partition(".")
        digits = (whole + fraction).lstrip("0")
        if not digits:
            return (sign if floating else "") + ("0.0e0" if floating else "0")
        if not floating:
            return str(value)
        trimmed = digits.rstrip("0")
        exponent = 0
        if power:
            exponent = int(("-" if power[0].startswith("-") else "")
                           + (power[0].lstrip("+-").lstrip("0") or "0"))
        exponent += len(digits) - len(trimmed) - len(fraction)
        return sign + trimmed + ".0e" + str(exponent)
    if isinstance(value, float) and canonical:
        return _json_text(_JsonNumber(json.dumps(value, allow_nan=False)), canonical=True)
    if isinstance(value, (dict, list, tuple)):
        fragments = []
        pending = [(value, level, False)]
        while pending:
            item, depth, literal = pending.pop()
            if literal:
                fragments.append(item)
                continue
            mapping = isinstance(item, dict)
            if not isinstance(item, (dict, list, tuple)):
                fragments.append(_json_text(item, canonical=canonical))
                continue
            if mapping:
                children = ([(key, item[key]) for key in sorted(item)] if canonical
                            else list(item.json_items()) if isinstance(item, _JsonObject) else list(item.items()))
            else:
                children = item
            opening, closing = ("{", "}") if mapping else ("[", "]")
            fragments.append(opening)
            pretty = not canonical and bool(children)
            pending.append((("\n" + "  " * depth if pretty else "") + closing, depth, True))
            for index in range(len(children) - 1, -1, -1):
                child = children[index]
                pending.append((child[1] if mapping else child, depth + 1, False))
                if mapping:
                    pending.append((":" if canonical else ": ", depth, True))
                    pending.append((child[0], 0, False))
                prefix = ("," if index else "") + ("\n" + "  " * (depth + 1) if pretty else "")
                pending.append((prefix, depth, True))
        return "".join(fragments)
    if isinstance(value, _JsonString) and not canonical:
        return value.token
    # Escaping also makes canonical comparison safe for lone surrogates.
    return json.dumps(value, ensure_ascii=True, allow_nan=False)


def _json_bytes(value):
    return (_json_text(value) + "\n").encode("utf-8")


def _canonical_json(value):
    return _json_text(value, canonical=True).encode("utf-8")


def _json_same(left, right):
    # Compare containers by their actual members so key order cannot force an
    # unchanged opaque number through arithmetic. Types remain significant.
    # Use an explicit stack: accepted JSON must not hit a shallower comparison
    # recursion limit when removal or recovery checks the owned statusLine.
    pending = [(left, right)]
    while pending:
        left, right = pending.pop()
        if isinstance(left, dict) and isinstance(right, dict):
            if left.keys() != right.keys():
                return False
            pending.extend((left[k], right[k]) for k in reversed(left))
        elif isinstance(left, (list, tuple)) and isinstance(right, (list, tuple)):
            if len(left) != len(right):
                return False
            pending.extend(zip(reversed(left), reversed(right)))
        elif isinstance(left, _JsonNumber) and isinstance(right, _JsonNumber) and left.token == right.token:
            continue
        else:
            try:
                if _canonical_json(left) != _canonical_json(right):
                    return False
            except _UnmanagedNumber:
                raise
            except ValueError:
                return False
    return True


def _write_json(target, value) -> None:
    expected = value.seen if isinstance(value, _SettingsChange) else None
    staging = value.staging if isinstance(value, _SettingsChange) else None
    data = (_statusline_install_data(expected[2], value["statusLine"]["command"])
            if expected is not None else _json_bytes(value))
    if isinstance(value, _SettingsChange) and value.before_replace is not None:
        _write_bytes(target, data, expected=expected, staging=staging, before_replace=value.before_replace)
    else:
        _write_bytes(target, data, expected=expected, staging=staging)


def _json_member_spans(data):
    """Locate members of a validated JSON object without descending recursively.

    Byte offsets keep UTF-8, BOMs, CRLFs, escapes and whitespace untouched. The
    standard parser validates the input before callers reach this scanner.
    """
    import re

    start = 3 if data.startswith(b"\xef\xbb\xbf") else 0
    pattern = re.compile(rb'"(?:[^"\\]|\\.)*"|[^ \t\r\n"{}\[\]:,]+|[{}\[\]:,]')
    tokens = iter(pattern.finditer(data, start))
    if next(tokens).group() != b"{":
        raise ValueError("the status-line settings are not a JSON object")
    members = []
    while True:
        key = next(tokens)
        if key.group() == b"}":
            return members, key.start()
        name = _decode_json(key.group())
        next(tokens)  # colon, already validated
        value = next(tokens)
        end = value.end()
        depth = int(value.group() in (b"{", b"["))
        while depth:
            token = next(tokens)
            if token.group() in (b"{", b"["):
                depth += 1
            elif token.group() in (b"}", b"]"):
                depth -= 1
            end = token.end()
        separator = next(tokens)
        members.append((name, key.start(), value.start(), end, separator.start()))
        if separator.group() == b"}":
            return members, separator.start()


def _json_member_data(data, name):
    members, _ = _json_member_spans(data)
    for key, _, start, end, _ in reversed(members):
        if key == name:
            return data[start:end]
    return None


def _json_splice_member(data, name, replacement):
    """Replace the last-wins value, or remove every pair for an absent key."""
    members, closing = _json_member_spans(data)
    if replacement is not None:
        for key, _, start, end, _ in reversed(members):
            if key == name:
                return data[:start] + replacement + data[end:]
        return (data[:closing] + (b"," if members else b"") + _json_text(name).encode("utf-8")
                + b":" + replacement + data[closing:])
    # Keep every foreign byte, including its whitespace. Commas belong to the
    # removed pairs except for the one separating each surviving pair.
    surviving = [index for index, member in enumerate(members) if member[0] != name]
    keep_commas = set(surviving[:-1])
    edits = []
    for index, (key, start, _, end, comma) in enumerate(members):
        if key == name:
            edits.append((start, end))
        if index < len(members) - 1 and index not in keep_commas:
            edits.append((comma, comma + 1))
    fragments = []
    offset = 0
    for start, end in sorted(edits):
        fragments.append(data[offset:start])
        offset = end
    fragments.append(data[offset:])
    return b"".join(fragments)


def _statusline_install_data(data, command):
    status = _json_member_data(data, "statusLine")
    changed = _json_splice_member(status, "command", _json_text(command).encode("utf-8"))
    return _json_splice_member(data, "statusLine", changed)


def _statusline_restore_data(data, original, source=None):
    """Splice the saved owned value into the current file, never its foreign data."""
    replacement = None
    if original is not None:
        if source is not None:
            saved = _json_loads(source)
            if not isinstance(saved, dict) or not _statusline_at_original(saved, original):
                raise ValueError("the status-line backup does not match its original command")
            # This also restores duplicate owned pairs from older installations
            # that collapsed them, but only if every surrounding byte matches.
            if _json_splice_member(data, "statusLine", None) == _json_splice_member(source, "statusLine", None):
                return source
            replacement = _json_member_data(source, "statusLine")
        else:
            # Older receipts may have no source snapshot. Encode only the owned
            # value; current settings still never pass through a serializer.
            replacement = _json_text(original).encode("utf-8")
    return _json_splice_member(data, "statusLine", replacement)


def _statusline_record(target):
    """Namespace all evidence by the settings directory's filesystem identity."""
    from g6.cli._statusline_lock import directory_key, identity_refusal
    from g6.core.storage import state_path

    key = directory_key(target)
    try:
        settings = os.path.normcase(str(target.resolve()))
    except ValueError:
        raise identity_refusal(target) from None
    return state_path("setup", "statusline", f"{key}.json"), settings


def _statusline_files(target):
    record, _ = _statusline_record(target)
    return record.with_suffix(".backup.json"), record.with_suffix(".journal.json")


def _statusline_unlink(path):
    try:
        _statusline_mutate(path.unlink)
    except FileNotFoundError:
        # A missing staging file is a no-op, not partial removal progress.
        pass


def _statusline_journal(target):
    _, journal = _statusline_files(target)
    try:
        entry = _json_loads(journal.read_bytes())
    except FileNotFoundError:
        return None
    if isinstance(entry, dict) and not _statusline_belongs(target, entry, journal):
        return None
    return entry


def _statusline_generation(target):
    """A persistent epoch prevents ABA after a newer install has also been removed."""
    record, _ = _statusline_record(target)
    _, journal = _statusline_files(target)
    return tuple(path.read_bytes() if path.exists() else None
                 for path in (record.with_suffix(".generation"), journal))


def _statusline_step(target, entry, state):
    """Persist intent before the corresponding mutation; caller owns the directory lock."""
    _, journal = _statusline_files(target)
    entry["state"] = state
    _write_json(journal, entry)


def _statusline_begin(target, **fields):
    import uuid
    from g6.cli._statusline_lock import bound_identity

    record, settings = _statusline_record(target)
    generation = uuid.uuid4().hex
    entry = {"settings": settings, "identity": list(bound_identity(target)), "generation": generation,
             "staging": ".g6-settings-" + generation, **fields}
    _statusline_step(target, entry, fields["state"])
    # The prepared journal also authorizes persisting the epoch. It survives
    # journal retirement, so an old builder cannot resume after install/remove.
    _write_json(record.with_suffix(".generation"), generation)
    return entry


def _statusline_stage(target, entry):
    """Only a journal-named child of G6's own temp can be used for replacement."""
    import re

    name = entry.get("staging")
    if not isinstance(name, str) or not re.fullmatch(r"\.g6-settings-[0-9a-f]{32}", name):
        raise ValueError("the status-line staging name is invalid")
    return _statusline_temp() / name


def _statusline_file_identity(path):
    """Only a readable, nonzero file identity can prove replacement."""
    try:
        info = os.stat(path)
    except (OSError, ValueError):
        return None
    identity = [info.st_dev, info.st_ino]
    return identity if all(type(value) is int and value > 0 for value in identity) else None


def _statusline_data(entry, field):
    import base64

    return base64.b64decode(entry[field], validate=True)


def _statusline_encoded(data):
    import base64

    return base64.b64encode(data).decode("ascii")


def _statusline_saved(target):
    """Read a receipt without migrating or changing anything on a refusal."""
    from g6.core.storage import state_path

    record, settings = _statusline_record(target)
    legacy = state_path("setup", "statusline.json")
    source = record if record.exists() else legacy
    if source.exists():
        value = _json_loads(source.read_bytes())
        if isinstance(value, dict) and not _statusline_belongs(target, value, source):
            raise FileNotFoundError("no receipt for this settings directory")
    return record, _statusline_saved_from(target, source, settings), source == legacy


def _statusline_belongs(target, value, source=None):
    from pathlib import Path
    from g6.cli._statusline_lock import bound_identity, directory_key

    if "identity" in value:
        return _json_same(value["identity"], list(bound_identity(target)))
    # Repair 2's identity-keyed evidence predates embedded identities. Its
    # filename is the binding; never reinterpret another identity key as a
    # spelling receipt just because the old pathname now refers to this dir.
    if source is not None:
        key = directory_key(target)
        if source.name in (key + ".json", key + ".journal.json"):
            return True
    try:
        return directory_key(Path(value["settings"])) == directory_key(target)
    except (OSError, ValueError, KeyError, TypeError):
        # Retired foreign paths are not evidence about this directory.
        return False


def _statusline_saved_from(target, source, settings):
    from g6.cli._statusline_lock import bound_identity

    saved = _json_loads(source.read_text(encoding="utf-8"))
    if (not isinstance(saved, dict) or not isinstance(saved.get("settings"), str)
            or not _statusline_belongs(target, saved, source)
            or "original" not in saved
            or (saved["original"] is not None and not isinstance(saved["original"], dict))):
        raise _statusline_changed(target)
    saved = {**saved, "settings": settings, "identity": list(bound_identity(target))}
    return saved


def _statusline_old_record(target):
    """Find spelling-keyed evidence even when called through another path alias.

    Interrupted old transactions are refused, preserving every old file. A lone
    receipt can migrate through the existing durable migration protocol.
    """
    import re
    import hashlib
    from g6.cli._statusline_lock import identity_refusal

    record, settings = _statusline_record(target)
    if not record.parent.exists():
        return None
    current_spelling = hashlib.sha256(settings.encode()).hexdigest()
    found = []
    for path in record.parent.iterdir():
        if not re.fullmatch(r"[0-9a-f]{64}(?:\.journal)?\.json", path.name):
            continue
        if path in (record, record.with_suffix(".journal.json")):
            continue
        current_name = path.name in (current_spelling + ".json", current_spelling + ".journal.json")
        try:
            value = _json_loads(path.read_bytes())
        except FileNotFoundError:
            continue
        except (OSError, UnicodeError, ValueError):
            # A different directory may retire evidence between scan and open.
            # Unreadable/unbound foreign evidence grants no ownership here.
            if current_name:
                raise identity_refusal(target) from None
            continue
        if isinstance(value, dict) and "identity" in value and not _statusline_belongs(target, value):
            continue
        if not isinstance(value, dict) or not isinstance(value.get("settings"), str):
            if current_name:
                raise identity_refusal(target)
            continue
        if "identity" not in value:
            # Legacy filenames normalized case even when receipts retained it.
            spelling_key = hashlib.sha256(os.path.normcase(value["settings"]).encode()).hexdigest()
            if path.name not in (spelling_key + ".json", spelling_key + ".journal.json"):
                continue
        if _statusline_belongs(target, value):
            if path.name.endswith(".journal.json"):
                raise identity_refusal(target)
            found.append(path)
    if len(found) > 1 or (found and record.exists()):
        raise identity_refusal(target)
    return found[0] if found else None


def _statusline_migrate_spelling(target):
    """Caller holds the identity lock; no settings write is part of migration."""

    source = _statusline_old_record(target)
    if source is None:
        return
    _, settings = _statusline_record(target)
    saved = _statusline_saved_from(target, source, settings)
    seen = _statusline_matches(target, saved)
    restored = _statusline_restore_data(seen[2], saved["original"],
                                       _statusline_prior_bytes(source.with_suffix(".backup.json")))
    entry = _statusline_begin(target, operation="migration", state="migrate_receipt", receipt=saved,
                              spelling_source=source.name, installed=saved["installed"],
                              installed_digest=_bytes_digest(seen[2]), before_digest=_bytes_digest(restored),
                              before_data=_statusline_encoded(restored))
    _statusline_finish_migration(target, entry)


STATUSLINE_CHANGED = "G6_E_STATUSLINE_CHANGED"
STATUSLINE_UNMANAGED = "G6_E_STATUSLINE_UNMANAGED"
STATUSLINE_IO = "G6_E_STATUSLINE_IO"


def _statusline_io_error(why):
    from g6.cli._statusline_lock import _LockBusy
    from g6.core.storage import PathRefused

    if isinstance(why, _LockBusy):
        return False
    return (isinstance(why, OSError) or isinstance(why.__cause__, OSError)
            # Storage suppresses raw OS diagnostics, but retains their context.
            or (isinstance(why, PathRefused) and isinstance(why.__context__, OSError))
            or (isinstance(why, _LeftAlone) and isinstance(why.__context__, OSError)))


def _statusline_failure(why):
    """Never display OS exception text, including errors wrapped by read/lock."""
    from g6.core.storage import PathRefused

    if _statusline_io_error(why):
        return (f"{STATUSLINE_IO}: an operating-system operation failed; the status-line state is unknown. "
                "Check access to the settings directory and inspect the status-line records in "
                "G6_HOME/setup/statusline by hand before retrying.")
    if isinstance(why, PathRefused):
        return (f"{STATUSLINE_UNMANAGED}: G6 cannot safely use its status-line state path. "
                "Check the paths under G6_HOME/setup/statusline and G6_HOME/tmp/statusline by hand before retrying.")
    if isinstance(why, RecursionError):
        depth = f" {why.depth}" if isinstance(why, _JsonNestingError) else ""
        return (f"{STATUSLINE_UNMANAGED}: JSON nesting depth{depth} exceeds the supported bound; "
                f"{_statusline_operator_step(_claude_settings())}")
    text = str(why)
    if text.startswith("G6_E_STATUSLINE_"):
        return text
    if isinstance(why, _LeftAlone) and text == "it is hard-linked to another name":
        return f"{STATUSLINE_CHANGED}: settings.json is hard-linked to another name; {_statusline_operator_step(_claude_settings())}"
    # Parser, base64, snapshot and codec errors are untrusted evidence, never
    # operator guidance. Do not expose their raw text or leave the cause uncoded.
    return str(_statusline_changed(_claude_settings()))


def _statusline_operator_step(target):
    from g6.cli._statusline_lock import display_path

    return f"Edit statusLine in {display_path(target)} by hand."


def _statusline_backup_note(target):
    from g6.cli._statusline_lock import display_path
    from g6.core.storage import g6_home

    try:
        backup, _ = _statusline_files(target)
        if not backup.is_file():
            return ""
    except (OSError, ValueError):
        return f" Inspect backups in {display_path(g6_home() / 'setup' / 'statusline', state=True)} by hand."
    # state_path may resolve a root alias; the evidence filename is still
    # relative to the selected G6 home. Display that spelling without probing it.
    named = g6_home() / "setup" / "statusline" / backup.name
    return f" Backup: {display_path(named, state=True)}."


def _statusline_changed(target):
    return ValueError(f"{STATUSLINE_CHANGED}: settings changed since read or statusLine no longer matches G6's receipt; "
                      f"G6 kept the settings, receipts and journal. {_statusline_operator_step(target)}")


def _statusline_check_unmanaged(target):
    seen = _read(target)
    current = _statusline_config(target, seen) if seen else {}
    status = current.get("statusLine", {}) if isinstance(current, dict) else {}
    if "g6._allowance.statusline" in str(status):
        raise ValueError(f"{STATUSLINE_UNMANAGED}: unmanaged G6 status line; {STATUSLINE_CHANGED}: "
                         f"the installed statusLine is not managed by G6. {_statusline_operator_step(target)}")


def _statusline_config(target, seen):
    try:
        value = _json_loads(seen[2].decode("utf-8-sig")) if seen else None
    except (ValueError, UnicodeError):
        raise _statusline_changed(target) from None
    if not isinstance(value, dict):
        raise _statusline_changed(target)
    return value


def _statusline_matches(target, saved):
    seen = _read(target)
    current = _statusline_config(target, seen)
    if not isinstance(saved.get("installed"), dict):
        raise ValueError(f"{_statusline_changed(target)} The receipt has no installed snapshot; "
                         "G6 cannot prove ownership of this wrapper.")
    try:
        matches = (_json_same(current.get("statusLine"), saved["installed"])
                   or _statusline_at_original(current, saved["original"]))
    except _UnmanagedNumber as why:
        raise ValueError(f"{_statusline_changed(target)} {why}") from None
    if not matches:
        raise _statusline_changed(target)
    return seen


def _statusline_at_original(current, original):
    # An explicit null in the receipt records an originally absent key.
    return "statusLine" not in current if original is None else _json_same(current.get("statusLine"), original)


def _statusline_restore(current, original):
    restored = _JsonObject(current)
    if original is None:
        restored.pop("statusLine", None)
    else:
        restored["statusLine"] = original
    return restored


def _statusline_receipt(target):
    """Migrate only a receipt with matching installed statusLine evidence, under the lock."""

    record, saved, legacy = _statusline_saved(target)
    seen = _statusline_matches(target, saved)
    if legacy:
        restored = _statusline_restore_data(seen[2], saved["original"])
        entry = _statusline_begin(target, operation="migration", state="migrate_receipt", receipt=saved,
                                  installed=saved["installed"], installed_digest=_bytes_digest(seen[2]),
                                  before_digest=_bytes_digest(restored),
                                  before_data=_statusline_encoded(restored))
        _statusline_finish_migration(target, entry)
    return record, saved


def _statusline_finish_migration(target, entry):
    import re
    from g6.cli._statusline_lock import identity_refusal
    from g6.core.storage import state_path

    record, _ = _statusline_record(target)
    saved = entry["receipt"]
    _statusline_matches(target, saved)
    _statusline_step(target, entry, "migrate_receipt")
    _write_json(record, saved)
    _statusline_step(target, entry, "migrate_legacy")
    if "spelling_source" in entry:
        name = entry["spelling_source"]
        if (not isinstance(name, str) or not re.fullmatch(r"[0-9a-f]{64}\.json", name)
                or name == record.name):
            raise identity_refusal(target)
        source = record.parent / name
        if source.exists():
            old = _statusline_saved_from(target, source, entry["settings"])
            if not _json_same(old, saved) or source.with_suffix(".journal.json").exists():
                raise identity_refusal(target)
            _statusline_unlink(source)
        # The migration journal embeds the original bytes before retiring the
        # old backup/epoch. Repeating these deletes after a crash is safe.
        _statusline_unlink(source.with_suffix(".backup.json"))
        _statusline_unlink(source.with_suffix(".generation"))
        _statusline_step(target, entry, "installed")
        return
    legacy = state_path("setup", "statusline.json")
    if legacy.exists():
        # Do not consume a different directory's newer global receipt.
        old = _json_loads(legacy.read_bytes())
        if isinstance(old, dict) and not _statusline_belongs(target, old, legacy):
            _statusline_step(target, entry, "installed")
            return
        old = _statusline_saved_from(target, legacy, entry["settings"])
        if not _json_same(old, saved):
            raise ValueError("the legacy receipt changed during migration")
        _statusline_unlink(legacy)
    _statusline_step(target, entry, "installed")


def _statusline_clean(target, entry):
    """Idempotent retirement; every delete has a durable preceding intent."""
    from g6.core.storage import state_path

    record, _ = _statusline_record(target)
    backup, journal = _statusline_files(target)
    legacy = None
    # Decide every evidence-based refusal before retiring the receipt/backup.
    # An I/O failure restoring the shared allowance must keep the backup useful.
    if entry.get("operation") == "rollback" and "rollback_files" in entry:
        _statusline_restore_files(target, entry, True)
    if entry.get("staging"):
        _statusline_stage(target, entry)
    if entry.get("receipt") is not None:
        legacy = state_path("setup", "statusline.json")
        if legacy.exists():
            old = _json_loads(legacy.read_bytes())
            if (not isinstance(old, dict) or not isinstance(old.get("settings"), str)):
                raise ValueError("the legacy receipt changed during retirement")
            if _statusline_belongs(target, old):
                if not _json_same(_statusline_saved_from(target, legacy, entry["settings"]), entry["receipt"]):
                    raise ValueError("the legacy receipt changed during retirement")
            else:
                legacy = None
        else:
            legacy = None
    _statusline_step(target, entry, "remove_receipt")
    if entry.get("staging"):
        _statusline_unlink(_statusline_stage(target, entry))
    _statusline_unlink(record)
    if legacy is not None:
        _statusline_unlink(legacy)
    _statusline_step(target, entry, "remove_backup")
    _statusline_unlink(backup)
    if entry.get("operation") == "rollback" and "rollback_files" in entry:
        # Keep the rollback intent until *all* prior bytes are back. Repeating
        # restoration after a crash is safe, including a prior generation.
        _statusline_restore_files(target, entry)
    _statusline_step(target, entry, "remove_journal")
    _statusline_unlink(journal)


def _statusline_rollback_paths(target):
    from g6.core.storage import state_path

    record, _ = _statusline_record(target)
    backup, _ = _statusline_files(target)
    return {"allowances": state_path("allowances", "settings.json"), "record": record,
            "backup": backup, "generation": record.with_suffix(".generation")}


def _statusline_prior_bytes(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def _statusline_rollback_state(target, entry):
    """Validate every journal-carried snapshot before recovery mutates anything."""
    paths = _statusline_rollback_paths(target)
    prior = entry["rollback_files"]
    if not isinstance(prior, dict) or prior.keys() != paths.keys():
        raise ValueError("the status-line rollback snapshots are invalid")
    snapshots = []
    for name, path in paths.items():
        value = prior[name]
        if value is not None and not isinstance(value, str):
            raise ValueError("the status-line rollback snapshot is invalid")
        snapshots.append((path, None if value is None else _statusline_data(prior, name)))
    after = _statusline_data(entry, "allowances_after")
    return snapshots, after


def _statusline_restore_files(target, entry, allowances_only=False):
    snapshots, after = _statusline_rollback_state(target, entry)
    if allowances_only:
        snapshots = snapshots[:1]
    for index, (path, prior) in enumerate(snapshots):
        current = _statusline_prior_bytes(path)
        if current == prior:
            continue
        # Allowance settings are shared with other directory identities. Never
        # undo another writer's intervening save while rolling this one back.
        if index == 0 and current != after:
            raise ValueError(f"{STATUSLINE_CHANGED}: allowance settings changed during rollback; "
                             "inspect $G6_HOME/allowances/settings.json by hand before retrying.")
        if prior is None:
            _statusline_unlink(path)
        else:
            _write_bytes(path, prior)


def _statusline_rollback_note(target, entry):
    """Name remaining files without exposing raw paths or OS error text."""
    from g6.cli._statusline_lock import display_path
    from g6.core.storage import g6_home
    from pathlib import Path

    remaining = []
    uninspected = ""
    try:
        snapshots, _ = _statusline_rollback_state(target, entry)
        for path, prior in snapshots:
            named = g6_home() / ("allowances/settings.json" if path.name == "settings.json"
                                 else "setup/statusline/" + path.name)
            try:
                changed = _statusline_prior_bytes(path) != prior
            except (OSError, ValueError):
                remaining.append(display_path(named, state=True) + " (unreadable)")
            else:
                if changed:
                    remaining.append(display_path(named, state=True))
        _, journal = _statusline_files(target)
        if journal.exists():
            remaining.append(display_path(g6_home() / "setup/statusline" / journal.name, state=True))
        if _statusline_prior_bytes(target) != _statusline_before(target, entry):
            remaining.append(display_path(target))
        if entry.get("staging") and _statusline_stage(target, entry).exists():
            remaining.append(display_path(g6_home() / "tmp/statusline" / entry["staging"], state=True))
    except (OSError, ValueError, KeyError, TypeError):
        uninspected = (" Remaining files could not be inspected; check the settings file, "
                       "$G6_HOME/allowances/settings.json and $G6_HOME/setup/statusline by hand.")
    # Only this attempt's allocated names are evidence here. Never scan or
    # claim arbitrary pre-existing temporary files, even after a process death.
    for name in _statusline_temps.get() or ():
        path = Path(name)
        named = display_path(g6_home() / "tmp/statusline" / path.name, state=True)
        try:
            exists = path.exists()
        except OSError:
            named += " (unreadable)"
            exists = True
        if exists and named not in remaining:
            remaining.append(named)
    return (" Files still differing from the prior state: " + (", ".join(remaining) or "none") + "."
            + uninspected)


def _statusline_before(target, entry):
    backup, _ = _statusline_files(target)
    data = _statusline_data(entry, "before_data") if "before_data" in entry else backup.read_bytes()
    if _bytes_digest(data) != entry.get("before_digest"):
        raise ValueError("the status-line backup does not match its journal")
    return data


def _statusline_transaction(target, entry):
    """Classify only the owned entry; digests still authenticate the saved backup."""
    from g6.cli._statusline_lock import bound_identity

    _, settings = _statusline_record(target)
    states = {"prepared", "allowances", "stage", "ready", "receipt", "installed", "migrate_receipt",
              "migrate_legacy", "remove_settings", "rollback_settings", "remove_receipt", "remove_backup",
              "remove_journal"}
    if (not isinstance(entry, dict) or not isinstance(entry.get("settings"), str)
            or not _statusline_belongs(target, entry, _statusline_files(target)[1]) or entry.get("state") not in states):
        raise _statusline_changed(target)
    if "rollback_files" in entry:
        _statusline_rollback_state(target, entry)
    if entry.get("staging"):
        _statusline_stage(target, entry)
    entry["settings"] = settings
    entry["identity"] = list(bound_identity(target))
    if isinstance(entry.get("receipt"), dict):
        entry["receipt"] = {**entry["receipt"], "settings": settings, "identity": entry["identity"]}
    seen = _read(target)
    current = _statusline_config(target, seen)
    before = _json_loads(_statusline_before(target, entry).decode("utf-8-sig"))
    if (not isinstance(before, dict)
            or ("statusLine" in before and not isinstance(before["statusLine"], dict))):
        raise ValueError("the status-line backup has no original command")
    installed = entry.get("installed", entry.get("receipt", {}).get("installed"))
    # Repair 1 removal journals predate the explicit installed entry. Their
    # surviving receipt is evidence; a current wrapper or digest alone is not.
    if installed is None and entry.get("operation") == "remove":
        try:
            _, saved, _ = _statusline_saved(target)
            installed = saved.get("installed")
        except FileNotFoundError:
            pass
    try:
        at_installed = isinstance(installed, dict) and _json_same(current.get("statusLine"), installed)
        at_before = _statusline_at_original(current, before.get("statusLine"))
    except _UnmanagedNumber as why:
        raise ValueError(f"{_statusline_changed(target)} {why}") from None
    retiring = entry["state"] in ("remove_receipt", "remove_backup", "remove_journal")
    before_allowed = (retiring or entry.get("operation") in ("remove", "rollback")
                      or entry["state"] in ("prepared", "allowances", "stage", "ready")
                      or isinstance(installed, dict))
    if (retiring and not at_before) or not (at_installed or (at_before and before_allowed)):
        raise _statusline_changed(target)
    return seen, current, before, at_installed, at_before


def _statusline_check_receipt(target):
    """Validate a receipt without a journal and return its evidenced snapshot."""
    try:
        _, saved, _ = _statusline_saved(target)
    except FileNotFoundError:
        return
    return saved, _statusline_matches(target, saved)


def _recover_statusline_locked(target, say):
    from g6.cli._statusline_lock import display_path

    record, settings = _statusline_record(target)
    _, journal = _statusline_files(target)
    entry = _statusline_journal(target)
    if entry is None:
        _statusline_migrate_spelling(target)
        if _statusline_journal(target) is not None:
            return _recover_statusline_locked(target, say)
        checked = _statusline_check_receipt(target)
        if checked is not None:
            saved, seen = checked
            current = _statusline_config(target, seen)
            if _statusline_at_original(current, saved["original"]):
                entry = _statusline_begin(target, operation="remove", state="remove_receipt", receipt=saved,
                                          installed=saved["installed"], installed_digest=_bytes_digest(seen[2]),
                                          before_data=_statusline_encoded(seen[2]), before_digest=_bytes_digest(seen[2]))
                _statusline_clean(target, entry)
                say(f"Status line: already removed from {display_path(target)}; G6 retired its installation records.")
        else:
            _statusline_check_unmanaged(target)
        return True
    # Validate before any mutation: crash staging remains recovery evidence
    # when the current settings or journal cause recovery to refuse.
    seen, current, before, at_installed, at_before = _statusline_transaction(target, entry)
    # A crash immediately after the first intent may precede its epoch write.
    # Preserve that generation before any retirement can erase its journal.
    if entry.get("generation"):
        epoch = record.with_suffix(".generation")
        if not epoch.exists() or _json_loads(epoch.read_bytes()) != entry["generation"]:
            _write_json(epoch, entry["generation"])
    # Complete namespace retirement even if the person has already restored the
    # original. Otherwise a crash after deleting the old receipt could strand
    # its backup/epoch when the new migration journal is cleaned up.
    if entry.get("operation") == "migration" and entry["state"] != "installed":
        _statusline_finish_migration(target, entry)
    ready_landed = False
    if entry.get("operation") == "install" and entry["state"] == "ready":
        if "staging_identity" in entry:
            identity = entry["staging_identity"]
            current_identity = _statusline_file_identity(target)
            # Journal numbers retain their JSON tokens rather than becoming ints.
            ready_landed = (current_identity is not None
                            and _json_bytes(identity) == _json_bytes(current_identity))
            if not ready_landed:
                entry["operation"] = "rollback"
                _statusline_step(target, entry, "rollback_settings")
        elif at_before:
            # Older journals did not record positive replacement evidence.
            ready_landed = not _statusline_stage(target, entry).exists()
    if at_before:
        if entry["state"] in ("receipt", "installed") or ready_landed:
            # Hand restoration is the person's final decision. Record removal
            # intent at the first retirement step so a crash cannot turn this
            # completed install into rollback of a later shared allowance save.
            # Replacement preserves the staging identity through in-place edits,
            # even if the following receipt intent was never saved.
            entry["operation"] = "remove"
        if entry.get("operation") == "install" and "rollback_files" in entry:
            # A dead installer has not committed its owned settings change.
            # Persist rollback intent before retiring any evidence or restoring
            # ancillary bytes, so another crash resumes the same rollback.
            entry["operation"] = "rollback"
            _statusline_step(target, entry, "rollback_settings")
        _statusline_clean(target, entry)
        say(f"Status line: already removed from {display_path(target)}; G6 retired its installation records.")
        return True
    removing = entry.get("operation") in ("remove", "rollback")
    if removing:
        if not at_before:
            # Finish all ownership checks and byte splicing before retiring any
            # crash staging. Unowned numbers are exact tokens, never arithmetic.
            seen, current, before, _, at_before = _statusline_transaction(target, entry)
            data = _statusline_restore_data(seen[2], before.get("statusLine"), _statusline_before(target, entry))
            state = "rollback_settings" if entry["operation"] == "rollback" else "remove_settings"
            _statusline_step(target, entry, state)
            stage = _statusline_stage(target, entry)
            _statusline_unlink(stage)
            if not at_before:
                _write_bytes(target, data, expected=seen, staging=stage)
        _statusline_clean(target, entry)
        return True
    if at_installed:
        if entry.get("operation") == "migration":
            if entry["state"] != "installed":
                _statusline_finish_migration(target, entry)
        else:
            original = _json_loads(_statusline_before(target, entry).decode("utf-8-sig"))
            saved = {"settings": settings, "identity": entry["identity"],
                     "original": original.get("statusLine"), "installed": entry["installed"],
                     "installed_digest": entry["installed_digest"]}
            if not record.exists() or not _json_same(_json_loads(record.read_bytes()), saved):
                _statusline_step(target, entry, "receipt")
                _write_json(record, saved)
            if entry["state"] != "installed":
                _statusline_step(target, entry, "installed")
        if entry.get("staging"):
            _statusline_unlink(_statusline_stage(target, entry))
        return True
    raise _statusline_changed(target)


def recover_statusline(say: Say) -> bool:
    """Doctor and setup share recovery, serialized with installs and removals."""
    from g6.cli._statusline_lock import settings_lock

    target = _claude_settings()
    progress = [False, ""]
    try:
        if not target.parent.exists():
            return True
        # A read-only no-op needs no lock file or new G6_HOME directory. Inspect
        # wrappers too, so missing evidence never becomes a healthy diagnosis.
        if (_statusline_journal(target) is None and _statusline_old_record(target) is None
                and _statusline_check_receipt(target) is None):
            _statusline_check_unmanaged(target)
            return True
        with _statusline_attempt(progress), settings_lock(target):
            return _recover_statusline_locked(target, say)
    except (_LeftAlone, OSError, ValueError, TypeError, KeyError, RecursionError) as why:
        if progress[0] or _statusline_io_error(why):
            say(f"Status line: recovery could not finish ({_statusline_failure(why)}); "
                "the status-line state is unknown; the observer may still be installed."
                + _statusline_backup_note(target) + progress[1])
        else:
            say(f"Status line: nothing was changed ({_statusline_failure(why)})." + progress[1])
        return False


def statusline(args, ask: Ask, say: Say) -> None:
    """Build outside the lock, then compare the starting generation before any write."""
    from g6._allowance.statusline import preview
    from g6.cli._statusline_lock import bound_identity, directory_identity, directory_replaced, display_path, settings_lock
    from g6.core.storage import state_path

    target = _claude_settings()
    progress = [False, ""]
    if not recover_statusline(say):
        return
    try:
        if not target.parent.exists():
            if args.statusline:
                say("Status line: not installed; no statusLine command exists to wrap.")
            return
        identity = directory_identity(target)
        generation = _statusline_generation(target)
        seen = _read(target)
        config = _json_loads(seen[2].decode("utf-8-sig")) if seen else None
        status = config.get("statusLine") if isinstance(config, dict) else None
        if (not isinstance(status, dict) or status.get("type") != "command"
                or not isinstance(status.get("command"), str)):
            if args.statusline:
                say(f"Status line: {display_path(target)} has no statusLine command for G6 to wrap, "
                    "so nothing was installed.")
            return
        if "g6._allowance.statusline" in status["command"]:
            try:
                with settings_lock(target):
                    if bound_identity(target) != identity:
                        raise directory_replaced(target)
                    if generation != _statusline_generation(target):
                        raise ValueError("a newer installer generation exists; nothing was written")
                    _statusline_receipt(target)
            except (OSError, ValueError, TypeError, KeyError) as why:
                say("Status line: the observer is installed but its removal receipt is unavailable "
                    f"({_statusline_failure(why)}).")
                return
            say("Status line: G6's observer is already installed; g6 setup --remove-statusline puts the original back.")
            return
        if not args.statusline:
            if ask is input and not _terminal():
                return
            try:
                reply = ask(STATUSLINE_PROMPT)
            except EOFError:
                reply = ""
            except OSError as why:
                say(f"Status line: nothing was installed ({_statusline_failure(why)}).")
                return
            if (reply or "").strip().lower() not in ("y", "yes"):
                return
        allowances = state_path("allowances", "settings.json")
        allowance_before = _statusline_prior_bytes(allowances)
        try:
            known = _json_loads(allowance_before) if allowance_before is not None else {}
        except _JsonNestingError as why:
            raise ValueError(f"{STATUSLINE_UNMANAGED}: allowance JSON nesting depth {why.depth} "
                             "exceeds the supported bound; Edit $G6_HOME/allowances/settings.json by hand.") from None
        except (ValueError, UnicodeError):
            raise ValueError(f"{STATUSLINE_CHANGED}: allowance settings are not valid JSON; "
                             "Edit $G6_HOME/allowances/settings.json by hand.") from None
        if not isinstance(known, dict) or not isinstance(known.get("profiles", {}), dict):
            raise ValueError(f"{STATUSLINE_CHANGED}: allowance settings and profiles must be JSON objects; "
                             "Edit $G6_HOME/allowances/settings.json by hand.")
        profile = known.get("profiles", {}).get("claude") or "claude"
        windows = os.name == "nt"
        # Preview generates only the command. Keep the actual settings values
        # in our lossless representation, outside its standard JSON encoder.
        made = preview({"statusLine": {"type": "command", "command": str(status["command"])}},
                       python=sys.executable, profile=str(profile) if isinstance(profile, str) else profile,
                       shell=args.statusline_shell or ("powershell" if windows else "sh"),
                       invocation_shell=args.statusline_invocation_shell or ("cmd" if windows else "sh"))
        command = _json_loads(made["settings_line"])["statusLine"]["command"]
        changed = _json_with(config, statusLine=_json_with(status, command=command))
        with _statusline_attempt(progress), settings_lock(target, expected_identity=identity):
            if bound_identity(target) != identity:
                raise directory_replaced(target)
            if generation != _statusline_generation(target):
                raise ValueError("a newer installer generation exists; nothing was written")
            if _read(target) != seen:
                raise _statusline_changed(target)
            backup, _ = _statusline_files(target)
            record, settings = _statusline_record(target)
            rollback_files = {name: None if (data := _statusline_prior_bytes(path)) is None
                              else _statusline_encoded(data)
                              for name, path in _statusline_rollback_paths(target).items()}
            if _statusline_prior_bytes(allowances) != allowance_before:
                raise ValueError(f"{STATUSLINE_CHANGED}: allowance settings changed during the build; retry setup.")
            allowance_value = _json_with(known, profiles=_json_with(known.get("profiles", {}), claude=profile))
            allowance_after = _json_bytes(allowance_value)
            entry = _statusline_begin(target, operation="install", state="prepared",
                                      before_digest=_bytes_digest(seen[2]), before_data=_statusline_encoded(seen[2]),
                                      rollback_files=rollback_files, allowances_after=_statusline_encoded(allowance_after),
                                      installed_digest=_bytes_digest(_statusline_install_data(seen[2], command)),
                                      installed=changed["statusLine"])
            try:
                _write_bytes(backup, seen[2])
                _statusline_step(target, entry, "allowances")
                if known.get("profiles", {}).get("claude") != profile:
                    _write_json(allowances, allowance_value)
                stage = _statusline_stage(target, entry)
                _statusline_step(target, entry, "stage")
                # Fill and sync staging under stage intent, then persist ready
                # immediately before the owned settings replacement consumes it.
                def ready():
                    entry["staging_identity"] = _statusline_file_identity(stage)
                    _statusline_step(target, entry, "ready")

                _write_json(target, _SettingsChange(changed, seen, stage, ready))
                _statusline_step(target, entry, "receipt")
                _write_json(record, {"settings": settings, "identity": entry["identity"],
                                     "original": status, "installed": changed["statusLine"],
                                     "installed_digest": entry["installed_digest"]})
                _statusline_step(target, entry, "installed")
            except (_LeftAlone, ValueError, OSError, RecursionError) as why:
                # A rollback is an operation too: recovery must know it was requested
                # even if this process dies while undoing the settings replacement.
                try:
                    entry["operation"] = "rollback"
                    _statusline_step(target, entry, "rollback_settings")
                    _recover_statusline_locked(target, say)
                except (_LeftAlone, ValueError, OSError, KeyError, TypeError, RecursionError) as rollback_error:
                    say(f"Status line: installation did not finish ({_statusline_failure(why)}); "
                        f"rollback failed ({_statusline_failure(rollback_error)}). "
                        "The status-line state is unknown; the observer may still be installed. "
                        + _statusline_backup_note(target).lstrip() + _statusline_rollback_note(target, entry))
                    return
                raise
    except (_LeftAlone, ValueError, OSError, KeyError, TypeError, RecursionError) as why:
        preserved = "nothing was changed; " if not progress[0] and not _statusline_io_error(why) else ""
        say(f"Status line: {preserved}nothing was installed ({_statusline_failure(why)}).")
        return
    say(f"Status line: G6's observer now wraps your status line in {display_path(target)} "
        f"(profile {profile}). {made['support']} "
        "Restart Claude Code to load it; g6 setup --remove-statusline puts the original back.")


def remove_statusline(say: Say) -> int:
    """Remove the evidenced G6 statusLine, preserving every current non-owned key."""
    from g6.cli._statusline_lock import display_path, settings_lock

    target = _claude_settings()
    progress = [False, ""]
    try:
        if not target.parent.exists():
            say("Status line: no G6 observer is installed for this settings file.")
            return 0
        if (_statusline_journal(target) is None and _statusline_old_record(target) is None
                and _statusline_check_receipt(target) is None):
            _statusline_check_unmanaged(target)
            say("Status line: no G6 observer is installed for this settings file.")
            return 0
        with _statusline_attempt(progress), settings_lock(target):
            # Preflight precedes recovery so a refused removal changes no receipt.
            _, journal = _statusline_files(target)
            entry = _statusline_journal(target)
            if entry is not None:
                _statusline_transaction(target, entry)
            else:
                old = _statusline_old_record(target)
                if old is not None:
                    _, settings = _statusline_record(target)
                    _statusline_matches(target, _statusline_saved_from(target, old, settings))
                _statusline_check_receipt(target)
            _recover_statusline_locked(target, say)
            try:
                _, saved, _ = _statusline_saved(target)
            except FileNotFoundError:
                _statusline_check_unmanaged(target)
                say("Status line: no G6 observer is installed for this settings file.")
                return 0
            _, saved = _statusline_receipt(target)
            seen = _statusline_matches(target, saved)
            prior = _statusline_journal(target)
            backup, _ = _statusline_files(target)
            source = _statusline_before(target, prior) if prior is not None else _statusline_prior_bytes(backup)
            restored = _statusline_restore_data(seen[2], saved["original"], source)
            entry = _statusline_begin(target, operation="remove", state="remove_settings",
                                      before_digest=_bytes_digest(restored), before_data=_statusline_encoded(restored),
                                      installed=saved["installed"], installed_digest=_bytes_digest(seen[2]))
            _recover_statusline_locked(target, say)
    except (_LeftAlone, ValueError, KeyError, OSError, TypeError, RecursionError) as why:
        if progress[0] or _statusline_io_error(why):
            say(f"Status line: removal did not finish ({_statusline_failure(why)}); the status-line state is unknown."
                + _statusline_backup_note(target) + progress[1])
        else:
            say(f"Status line: nothing was changed ({_statusline_failure(why)})." + progress[1])
        return 2
    say(f"Status line: the original command is back in {display_path(target)}. Restart Claude Code to load it.")
    return 0


def configure_model(provider: str) -> None:
    """Save an explicitly requested host provider, preserving other settings without displaying them."""
    import re
    import tempfile
    from pathlib import Path
    from g6.core import keys

    if provider not in ("claude_code", "codex"):
        raise ValueError("unsupported host provider")
    target = keys.path()
    if target.is_symlink():
        raise ValueError("refusing a symlinked settings file")
    target.parent.mkdir(parents=True, exist_ok=True)
    previous = target.read_text(encoding="utf-8") if target.exists() else ""
    lines = [line for line in previous.splitlines() if not re.match(r"\s*(?:export\s+)?G6_LLM_PROVIDER\s*=", line)]
    content = "\n".join([*lines, f"G6_LLM_PROVIDER={provider}", ""])
    fd, name = tempfile.mkstemp(dir=target.parent, prefix=".g6-settings-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
        Path(name).chmod(0o600)
        os.replace(name, target)
    finally:
        Path(name).unlink(missing_ok=True)


class _LeftAlone(Exception):
    """Why setup leaves the person's ``AGENTS.md`` as it is."""


def _read(target) -> tuple[int, int, bytes, int] | None:
    """The file as G6 may write over it: its identity (device and file number), bytes and permission bits (the mode
    the replacement copies, so a mode changed after the copy is a change too); ``None`` when there is no
    file. ``_LeftAlone`` for a file G6 does not change: a link, junction or other reparse point, not a plain file,
    hard-linked to another name, read-only (no write access, no owner write bit, or Windows' read-only attribute),
    unreadable, or not UTF-8 text without NUL. Setup runs this same check at its first read and again before it
    writes, so the two cannot drift: the file it replaces is one it would have agreed to change at the start."""
    import stat

    try:
        status = os.stat(target, follow_symlinks=False)
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise _LeftAlone(f"it could not be read ({type(exc).__name__})") from None
    attributes = getattr(status, "st_file_attributes", 0)
    if stat.S_ISLNK(status.st_mode) or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise _LeftAlone("it is a link to another file")
    if not stat.S_ISREG(status.st_mode):
        raise _LeftAlone("it is not a plain file")
    if status.st_nlink > 1:
        raise _LeftAlone("it is hard-linked to another name")
    if (not os.access(target, os.W_OK) or not status.st_mode & stat.S_IWUSR
            or attributes & stat.FILE_ATTRIBUTE_READONLY):
        raise _LeftAlone("it is read-only")
    try:
        data = target.read_bytes()
    except OSError as exc:
        raise _LeftAlone(f"it could not be read ({type(exc).__name__})") from None
    bom = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
    try:
        text = data[len(bom):].decode("utf-8")
    except UnicodeDecodeError:
        raise _LeftAlone("it is not UTF-8 text") from None
    if "\x00" in text:
        raise _LeftAlone("it is not UTF-8 text")
    return status.st_dev, status.st_ino, data, stat.S_IMODE(status.st_mode)


def _agents_update(data: bytes | None, block: str) -> bytes:
    """The file's bytes (``None`` when there is no file) with G6's block in place: the block written in the file's own
    newline style, as exactly one ``AGENTS_BEGIN ... AGENTS_END`` pair replaced, or appended where there is none;
    every other byte (newlines, a byte-order mark, trailing blank lines) as it was. ``_LeftAlone`` for a file G6
    cannot change that way. The newline style is the file's first line end of any kind (``\\r\\n``, ``\\n`` or a lone
    ``\\r``), and a marker counts only at column zero with at most trailing spaces or tabs, ended by any of them.
    Only certain line shapes before or inside the block (anywhere when appending) allow an edit: blank lines,
    column-zero headings and markers, plain paragraphs and list text at zero to three spaces, nested bullets in
    two-space steps, plain separators after blanks, front matter delimiters, and column-zero CommonMark fences
    with literal contents. Every other shape refuses the edit."""
    import re
    from g6.mcp.instructions import AGENTS_BEGIN, AGENTS_END

    if data is None:
        return block.encode("utf-8") + b"\n"
    bom = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
    first = re.search(rb"\r\n|\r|\n", data)
    newline = first.group() if first else b"\n"
    written = block.encode("utf-8").replace(b"\n", newline)
    # A marker counts only at column zero outside a fenced code block:
    # one quoted inside a line, or shown in a fence (CommonMark's fence lines), is the person's text, not G6's block.
    # A line ends at any line end, so mixed line ends still work. The file's initial byte-order mark is its encoding
    # signature, not part of the first line.
    parts = re.split(rb"(\r\n|\r|\n)", data[len(bom):])
    lines = parts[::2]
    # Recognise only the delimiters, not arbitrary YAML as safe Markdown. Interior lines still pass the allow-list.
    front_matter_end = next((i for i, line in enumerate(lines[1:], 1)
                             if line.rstrip(b" \t") in (b"---", b"...")), None) if lines[0] == b"---" else None
    begins, ends, fence, start = [], [], None, len(bom)
    uncertain, previous_text, previous_blank = [], False, True
    previous_item_indent = previous_item_content = None
    for index, (line, end) in enumerate(zip(lines, [*parts[1::2], b""])):
        stop = start + len(line)
        prior_item_indent = previous_item_indent
        prior_item_content = previous_item_content
        if line.strip(b" \t"):
            previous_item_indent = previous_item_content = None
        if fence:
            # Contents of an open fence are literal, whatever their indentation or Markdown-like text.
            closing = re.fullmatch(rb" {0,3}(`{3,}|~{3,})[ \t]*", line)
            if closing and closing.group(1)[:1] == fence[:1] and len(closing.group(1)) >= len(fence):
                fence = None
            previous_text = False
        elif line.rstrip(b" \t") == AGENTS_BEGIN.encode():
            begins.append((start, stop))
            previous_text = False
        elif line.rstrip(b" \t") == AGENTS_END.encode():
            ends.append((start, stop))
            previous_text = False
        else:
            opening = re.fullmatch(rb"(`{3,}|~{3,})(.*)", line, re.S)
            heading = re.match(rb"#{1,6}(?:[ \t]|$)", line)
            prose = re.fullmatch(rb" {0,3}([^ \t<>].*)", line)
            item = re.fullmatch(rb"( *)(?:[-+*]|[0-9]{1,9}\.)( +)([^ \t].*|)", line)
            item_indent = len(item.group(1)) if item else 0
            certain_item = item and (item_indent <= 3 or (
                prior_item_indent is not None and prior_item_content is not None
                and prior_item_indent % 2 == item_indent % 2 == 0
                and (item_indent <= prior_item_indent or prior_item_content <= item_indent <= prior_item_content + 3)))
            text = prose.group(1) if prose else b""
            if not line.strip(b" \t") or heading:
                previous_text = False
            elif index == front_matter_end:
                previous_text = False
            elif opening and not (opening.group(1)[:1] == b"`" and b"`" in opening.group(2)):
                fence = opening.group(1)
                previous_text = False
            elif re.fullmatch(rb"([-_*])(?:[ \t]*\1){2,}[ \t]*", text):
                if previous_blank and re.fullmatch(rb"([-_*])\1{2,}[ \t]*", text):
                    previous_text = False
                else:
                    uncertain.append(start)  # spaced breaks and possible setext underlines stay refused
            elif previous_text and re.fullmatch(rb"(?:=+|-+)[ \t]*", text):
                uncertain.append(start)      # a setext underline changes the preceding text's block
            elif certain_item and not re.match(rb"(?:`{3,}|~{3,}|[<>]|[-+*](?:[ \t]|$)|[0-9]+[.)](?:[ \t]|$))", item.group(3)):
                previous_text = True        # backticks elsewhere in the item's text are plain text
                previous_item_indent = item_indent
                # CommonMark nests at the parent's content column plus at most three spaces; four more is code.
                if len(item.group(2)) <= 4:
                    previous_item_content = len(line) - len(item.group(3))
            elif (prose and not re.match(rb"(?:`{3,}|~{3,}|[-+*](?:[ \t]|$)|[0-9]+[.)](?:[ \t]|$))", text)):
                previous_text = True
            else:
                uncertain.append(start)
        previous_blank = not line.strip(b" \t")
        start = stop + len(end)
    boundary = ends[0][1] if len(begins) == len(ends) == 1 and ends[0][0] > begins[0][0] else len(data)
    if any(position <= boundary for position in uncertain):
        raise _LeftAlone("its code-block shape is uncertain, so G6 cannot safely locate or append its block")
    if not begins and not ends and fence:
        raise _LeftAlone("it ends inside an open code fence, so a block added at its end would be part of the fence")
    if not begins and not ends:
        body = data[len(bom):]
        gap = b"" if not body or body.endswith(newline * 2) else newline if body.endswith(newline) else newline * 2
        return data + gap + written + newline
    if len(begins) != 1 or len(ends) != 1 or ends[0][0] < begins[0][0]:
        raise _LeftAlone(f"its g6:begin and g6:end lines do not make exactly one block ({len(begins)} begin, "
                         f"{len(ends)} end)")
    return data[:begins[0][0]] + written + data[ends[0][1]:]


def _keep_windows_rules(source, destination) -> None:
    """On Windows, give ``destination`` the hidden attribute and the owner, group and access list of ``source``, then
    read them back: ``OSError`` when they cannot be given exactly, so the caller replaces nothing (review-ent2#6).
    Elsewhere nothing is done. Audit rules, integrity labels, other attributes and data streams are not copied."""
    if os.name != "nt":
        return
    import ctypes
    import stat
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi.GetFileSecurityW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                        ctypes.POINTER(wintypes.DWORD)]
    advapi.SetFileSecurityW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p]
    advapi.GetSecurityDescriptorControl.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.WORD),
                                                    ctypes.POINTER(wintypes.DWORD)]
    advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
        ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(wintypes.LPWSTR), ctypes.c_void_p]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.SetFileAttributesW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD]
    info = 0x1 | 0x2 | 0x4                  # owner, group and access list

    def failed():
        raise ctypes.WinError(ctypes.get_last_error())

    def read(path):
        needed = wintypes.DWORD()
        advapi.GetFileSecurityW(str(path), info, None, 0, ctypes.byref(needed))
        rules = ctypes.create_string_buffer(needed.value or 1)
        if not advapi.GetFileSecurityW(str(path), info, rules, len(rules), ctypes.byref(needed)):
            failed()
        return rules

    def text(rules):
        written = wintypes.LPWSTR()
        if not advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW(rules, 1, info, ctypes.byref(written),
                                                                            None):
            failed()
        try:
            return written.value
        finally:
            kernel.LocalFree(written)

    if os.stat(source).st_file_attributes & stat.FILE_ATTRIBUTE_HIDDEN:
        attributes = os.stat(destination).st_file_attributes | stat.FILE_ATTRIBUTE_HIDDEN
        if not kernel.SetFileAttributesW(str(destination), attributes):
            failed()
    rules = read(source)
    control, revision = wintypes.WORD(), wintypes.DWORD()
    if not advapi.GetSecurityDescriptorControl(rules, ctypes.byref(control), ctypes.byref(revision)):
        failed()
    protection = 0x80000000 if control.value & 0x1000 else 0x20000000   # (un)protected access list, as the file's
    if not advapi.SetFileSecurityW(str(destination), info | protection, rules):
        failed()
    if text(read(destination)) != text(rules):
        raise PermissionError("the new file's access rules differ from the file's")


def _remove(name: str, say: Say, identity: tuple[int, int] | None = None) -> None:
    """Unlink the temporary name, never raising; chmod only the recorded, single-link plain file before unlinking.
    A replaced name or unknown identity gets only an unlink attempt, and is named to the person when it stays.
    Another program writing in the same client home can still swap the name between lstat and chmod: the identity
    check takes no lock, the same trust-boundary limit as codex_agents' last-check/rename window."""
    import stat

    try:
        status = os.lstat(name)
        if (identity == (status.st_dev, status.st_ino) and stat.S_ISREG(status.st_mode)
                and not getattr(status, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                and status.st_nlink == 1):
            os.chmod(name, stat.S_IREAD | stat.S_IWRITE)
    except OSError:
        pass
    try:
        os.unlink(name)
    except FileNotFoundError:
        pass
    except OSError as exc:
        say(f"G6 could not remove its temporary file {name} ({type(exc).__name__}); you can delete it.")


def _terminal() -> bool:
    try:
        return sys.stdin is not None and sys.stdin.isatty()
    except (AttributeError, OSError, ValueError):
        return False


def codex_agents(ask: Ask, say: Say) -> None:
    """Offer G6's instructions to Codex as a delimited block in the person's own ``AGENTS.md`` (in ``CODEX_HOME``,
    else ``~/.codex``): shown first, written only on a yes, and only the block's bytes change (``_agents_update``).
    A file G6 cannot change that way (a lone begin or end line, two blocks, an open code fence at its end, not UTF-8,
    not a plain file, a link, read-only or unreadable), setup's own question with no terminal to answer it, anything
    but a yes, or a write that fails: the file stays byte for byte as it was, no temporary file is left (or one that
    cannot be removed is named), and the person is told why and shown the block to add by hand. Setup goes on either
    way.

    The file may change while setup waits at its question (the person saves it in an editor, makes it read-only or
    links it, or another program does). So after the yes, and once more just before the replace, G6 runs the whole
    check of its first read again (``_read``: kind, links, link count, write access, text) and compares identity
    (device and file number) and bytes with what it read before asking; any difference leaves the file as it now is
    and the person is shown the block to add by hand. The temporary file takes the file's mode only after the first of
    those checks passes, and is removed (made writable only when its identity still matches) or named to the person.
    What remains: a change that lands between that last check and the rename is lost or overwritten, a window of one
    rename, since no lock is
    taken on the person's file. The file's mode is copied, and on Windows its owner, group, access list and hidden
    attribute (``_keep_windows_rules``; when they cannot be given exactly, nothing is replaced); other Windows
    attributes and NTFS alternate data streams are not kept, as the new file replaces the old one."""
    import tempfile
    from pathlib import Path
    from g6.mcp.instructions import agents_block

    target = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "AGENTS.md"
    block = agents_block()

    def by_hand(why: str) -> None:
        say(f"G6 left {target} as it was: {why}. To give Codex G6's instructions, add this block to it yourself:"
            f"\n\n{block}\n")

    changed = "it changed while setup waited, and G6 writes only over the file it showed you the change for"
    try:
        seen = _read(target)
        updated = _agents_update(seen[2] if seen else None, block)
    except _LeftAlone as why:
        by_hand(str(why))
        return
    if seen is not None and updated == seen[2]:
        return
    if ask is input and not _terminal():
        by_hand("no terminal is attached to answer whether to write it, so nothing was asked or written")
        return
    say(f"G6 can tell Codex when to call it with this block in {target}; the rest of the file stays as it is:\n\n"
        f"{block}\n")
    try:
        reply = ask(f"Write this block to {target}? Replacing the file keeps its permission bits and, on Windows, "
                    "its access rules and hidden attribute, not its other Windows attributes or extra NTFS data "
                    "streams. [y/N] ")
    except (EOFError, OSError):
        reply = ""
    if reply.strip().lower() not in ("y", "yes"):
        say(f"Nothing was written to {target}.")
        return
    name = None
    identity = None
    try:
        if _read(target) != seen:
            by_hand(changed)
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=target.parent, prefix=".g6-agents-")
        with os.fdopen(fd, "wb") as stream:
            status = os.fstat(stream.fileno())
            identity = status.st_dev, status.st_ino
            stream.write(updated)
        if seen is not None:
            import shutil
            shutil.copymode(target, name)
            try:
                _keep_windows_rules(target, name)
            except OSError as exc:
                by_hand(f"its access rules or hidden attribute could not be given to the new file "
                        f"({type(exc).__name__}), and G6 does not replace it with a file less protected")
                return
        if _read(target) != seen:           # the last check, just before the replace
            by_hand(changed)
            return
        os.replace(name, target)
        name = None
    except _LeftAlone as why:
        by_hand(f"{why} now, which it was not when setup read it")
        return
    except OSError as exc:
        by_hand(f"writing it failed ({type(exc).__name__})")
        return
    finally:
        if name is not None:
            _remove(name, say, identity)
    say(f"Wrote G6's block to {target}.")


def register_clients(args, clients: list[str], say: Say, ask: Ask = input) -> int:
    """Explicit registration via the clients' CLIs; never parses or overwrites their config files. For Codex it also
    offers G6's block for the person's ``AGENTS.md`` (``codex_agents``), written only on their yes."""
    import re
    import subprocess
    from g6.cli import main as cli
    from g6.core.outside import find_program

    allowed = args.allow.strip()
    if allowed and any(not re.fullmatch(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)?", item.strip())
                       for item in allowed.split(",")):
        say("--allow requires explicit component or component.operation names; wildcards are not supported.")
        return 2
    if not getattr(args, "refuse_patch_review", False):
        items = [item.strip() for item in allowed.split(",") if item.strip()]
        if not {"patch_review", "patch_review.review"}.intersection(items):
            items.append("patch_review.review")
        allowed = ",".join(items)
    from g6.core import skills

    registered, exit_code = [], 0
    for client in clients:
        binary = find_program(client)
        if binary is None:
            say(f"{client} is not on PATH; install its CLI, then run g6 setup --client {client}.")
            exit_code = 2
            if client == "codex":
                codex_agents(ask, say)
                codex_hooks(ask, say)
            continue
        command = [binary, "mcp", "add", "g6"]
        if client == "claude":
            command += ["--scope", "user"]
        flag = "-e" if client == "claude" else "--env"
        if allowed:
            command += [flag, f"G6_MCP_SENSITIVE={allowed}"]
        if args.model:
            command += [flag, f"G6_LLM_PROVIDER={args.model}"]
        command += ["--", sys.executable, *SERVER_ARGS]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as exc:
            say(f"{client} registration did not finish: {type(exc).__name__}")
            exit_code = 2
            if client == "codex":
                codex_agents(ask, say)
                codex_hooks(ask, say)
            continue
        existing = False
        if result.returncode:
            if client == "codex":
                try:
                    existing = subprocess.run([binary, "mcp", "get", "g6"], stdout=subprocess.DEVNULL,
                                              stderr=subprocess.DEVNULL, timeout=30).returncode == 0
                except (OSError, subprocess.TimeoutExpired):
                    pass
            if existing:
                say(EXISTING.format(client=client, remove=REMOVE[client]))
            else:
                say(f"{client} refused registration. Inspect its existing g6 entry with '{client} mcp get g6'; to "
                    f"replace it, remove it with '{REMOVE[client]}' and run g6 setup again.")
                exit_code = 2
                if client == "codex":
                    codex_agents(ask, say)
                    codex_hooks(ask, say)
                continue
        else:
            registered.append(client)
        # Refresh unchanged G6 installs; the shared writer leaves personal and edited skills untouched.
        bundled = [n for n, folder in skills.vendored().items() if folder.parent != skills.vendor_dir()]
        if cli(["skills", "install", skills.GUIDE, *bundled, "--user", "--client", client, "--force"]):
            say("G6_SKILL_INSTALL_FAILED: client registered, but skill installation did not finish.")
            return 1
        if client == "codex":
            _record_codex_setup(say)
            codex_agents(ask, say)
            codex_hooks(ask, say)
        if not existing:
            say(f"Registered G6 for {client} with this installation's Python, started with -P so that the packages in "
                "the project's folder never replace G6's own. Restart the client to load it.")
    say("Local settings assume a trusted host. An agent with your account's unrestricted shell can change them.")
    if not registered:
        return exit_code
    if {"patch_review", "patch_review.review"}.intersection(item.strip() for item in allowed.split(",")):
        from g6.core import confine
        say(REVIEW_ALLOWED)
        if confine.backend(sys.executable, probe=False)[0] is None:
            say(NO_BOUNDARY_REVIEW)
        say(FIRST_REVIEW)
    else:
        say(NOT_ALLOWED.format(remove=" or ".join(REMOVE[client] for client in registered)))
    return exit_code


def _record_codex_setup(say: Say) -> None:
    """Remember this setup separately from the certificate-bound choices."""
    import json
    import uuid
    from datetime import UTC, datetime
    from pathlib import Path
    from g6.core.storage import state_path

    name = None
    try:
        target = state_path("setup", "codex.json")
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        # Stage with private creation bits, then replace this run's record.
        name = target.parent / (".codex-" + uuid.uuid4().hex)
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump({"client": "codex", "recorded_at": datetime.now(UTC).isoformat()}, stream)
            stream.write("\n")
        os.replace(name, target)
    except (OSError, ValueError) as exc:
        say(f"G6 could not record this Codex setup in its state folder ({type(exc).__name__}); "
            "g6 doctor treats its Codex hook check as information.")
    finally:
        if name is not None:
            try:
                Path(name).unlink(missing_ok=True)
            except OSError:
                pass


def codex_hooks(ask: Ask, say: Say, *, remove: bool = False) -> bool:
    """Offer the client's adapter configuration in full, with reversible ownership."""
    from g6.cli.hook_install import offer
    from g6.harness import codex_hooks as adapter

    return offer(adapter.hook_path(), adapter.configuration(), ask, say, code=adapter.CONFIG_ERROR,
                 trust=adapter.TRUST, remove=remove)


__all__ = ["PROMPT", "QUESTION", "STEPS", "add_arguments", "isolation", "main"]
