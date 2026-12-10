# SPDX-License-Identifier: Apache-2.0
"""The ``g6`` command line: ``init``, ``setup``, ``components``, ``find``, ``describe``, ``invoke``, ``home``, ``bundle``,
``doctor``, ``skills``."""
from __future__ import annotations

from g6.core import fs_probe as _fs_probe

from g6.core.decoder_limits import json_value as _decode_json

import argparse
import json
import sys
from pathlib import Path

from g6.cli._capture import invocation_lock


def _print(value: object) -> None:
    print(json.dumps(value, indent=2, default=str))


def _bundle(args: argparse.Namespace) -> int:
    from g6.bundles import AWAITING_CERTIFICATE, awaiting_certificate, catalog
    from g6.bundles.server import serve

    bundles = catalog()
    if not args.bundle_id:
        for b in bundles.values():
            held = f" ({AWAITING_CERTIFICATE})" if awaiting_certificate(b) else ""
            print(f"{b.id:16} {b.title}{held} — {b.summary}")
        return 0
    if args.bundle_id not in bundles:
        print(f"unknown bundle {args.bundle_id!r}; run 'g6 bundle' to list them", file=sys.stderr)
        return 2
    serve(bundles[args.bundle_id], port=args.port, open_browser=not args.no_browser)
    return 0


def _state(args: argparse.Namespace) -> int:
    from g6.core import snapshots

    try:
        if args.state_cmd == "ls":
            for s in snapshots.list_snapshots():
                print(f"{s.name}  {s.files} files  {s.size} bytes")
        elif args.state_cmd == "snapshot":
            s = snapshots.snapshot(args.label)
            print(f"saved snapshot {s.name} ({s.files} files)")
        elif args.state_cmd == "rollback":
            restored, safety = snapshots.rollback(args.name)
            print(f"restored {restored.name}; the previous state is saved as {safety.name}")
        else:
            print(f"exported to {snapshots.export(args.path)} (API keys left out)")
    except (FileNotFoundError, FileExistsError, KeyError, ValueError) as exc:
        print(exc.args[0] if exc.args else exc, file=sys.stderr)
        return 1
    return 0


def _superpowers_plugin(home: Path) -> bool:
    """Whether Claude Code already has the superpowers plugin, so its skills need no second copy."""
    plugins = home / ".claude" / "plugins"
    if any(_fs_probe.is_dir(p) for p in plugins.glob("cache/*/superpowers")):
        return True
    try:
        return "superpowers@" in (plugins / "installed_plugins.json").read_text(encoding="utf-8")
    except OSError:
        return False


def _skills(args: argparse.Namespace) -> int:
    from g6.skills.install import KEPT, NOT_INSTALLED, install_files, recover_installs, source_files, with_records

    if args.skills_cmd == "install":
        dest = (Path.home() if args.user else Path.cwd()) / f".{args.client}" / "skills"
        try:
            recover_installs(dest, children=True)
        except OSError as exc:
            print(f"G6_SKILL_INSTALL_FAILED: {exc}", file=sys.stderr)
            return 1
    from g6.core import skills

    try:
        components = {c: skills.skill_name(c) for c in skills.components_with_skills()}
        vendored = skills.vendored()
    except OSError as exc:
        print(f"G6_SKILL_INSTALL_FAILED: {exc}", file=sys.stderr)
        return 1
    if args.skills_cmd == "list":
        print(f"{skills.GUIDE:36} which G6 step fits each point of an agent's work (installed by default)")
        for component, name in components.items():
            print(f"{name:36} the {component} component's own skill")
        for name in vendored:
            source = vendored[name].parent.name
            detail = ("superpowers, for a coding agent's lifecycle (--with-superpowers)" if source == "superpowers"
                      else f"{source}, bundled skill")
            print(f"{name:36} {detail}")
        return 0

    sources = {skills.GUIDE: skills.guide_dir(), **{name: skills.skill_dir(c) for c, name in components.items()},
               **vendored}
    if args.all:
        wanted = [skills.GUIDE, *components.values(),
                  *(n for n, folder in vendored.items() if folder.parent != skills.vendor_dir())]
    elif args.names:
        unknown = [n for n in args.names if n not in components and n not in sources]
        if unknown:
            print(f"no skill called {', '.join(unknown)}; 'g6 skills list' shows them all", file=sys.stderr)
            return 2
        wanted = [components.get(n, n) for n in args.names]
    else:
        wanted = [skills.GUIDE]
    if args.with_superpowers:
        if _superpowers_plugin(Path.home()):
            print("The superpowers plugin is installed, so its skills are not copied a second time.")
        else:
            wanted += [n for n in skills.vendored("superpowers") if n not in wanted]

    dest = (Path.home() if args.user else Path.cwd()) / f".{args.client}" / "skills"
    failed = False
    for name in wanted:
        target = dest / name
        try:
            files = source_files(sources[name])
            if name in vendored:
                files = with_records(files, vendored[name].parent)
            identity = (f"vendor/{vendored[name].parent.name}/{name}" if name in vendored else f"g6/{name}")
            code = install_files(files, target, skill_id=identity)
        except OSError as exc:
            print(f"{name}: G6_SKILL_INSTALL_FAILED: {exc}", file=sys.stderr)
            failed = True
            continue
        first = code.split(": ", 1)[0]
        if first == NOT_INSTALLED:
            print(f"{name}: {code}: nothing was installed; an earlier attempt's cleanup has not finished. "
                  f"Close any program that holds files under {target.parent} open, then run the command again.",
                  file=sys.stderr)
            failed = True
            continue
        detail = "left as is; personal or edited skill" if first == KEPT else f"installed in {target}"
        print(f"{name}: {code}: {detail}")
        if first == KEPT:
            flags = (" --user" if args.user else "") + (f" --client {args.client}" if args.client != "claude" else "")
            print(f"{name}: not refreshed: {target} is not a copy G6 installed, or it was changed since. "
                  f"To get this version's copy, move or remove that folder, then run: g6 skills install {name}{flags}")
    return 1 if failed else 0


def _doctor_report(args: argparse.Namespace) -> int:
    from g6.cli.doctor import E_WRITE_FAILED, diagnostic_report, write_report

    if not args.report:
        print("--keep-caller-text and --write go with --report <traceback file>", file=sys.stderr)
        return 2
    try:
        text = Path(args.report).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        print(f"cannot read {args.report}: {exc.strerror or exc}", file=sys.stderr)
        return 2
    built = diagnostic_report(text, keep_caller_text=args.keep_caller_text)
    written = write_report(built, dry_run=not args.write)
    _print({"report": built, "write": written})
    return 1 if built["completion_state"] == "blocked-escalated" or written["code"] == E_WRITE_FAILED else 0


def _parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="g6", description="Open-source harness engineering for AI agents.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init", help="create the local state folder ($G6_HOME, default ~/.g6)")
    from g6.cli import setup

    setup.add_arguments(sub.add_parser("setup", help="your choices for this computer, asked once (run it yourself; "
                                                     "an agent should not)"))
    sub.add_parser("home", help="print the state folder")
    wf = sub.add_parser("workflow", help="inspect a frozen workflow (a person confirms and approves it only in an MCP "
                                         "client's dialog)")
    wf.add_argument("operation", choices=("inspect", "confirm", "approve"))
    wf.add_argument("name")
    wf.add_argument("digest", nargs="?", default="")
    wf.add_argument("--as", dest="person", default="", help="not used: a name comes only from an MCP client's dialog")
    wf.add_argument("--candidate", default="", help="not used: approval is given in an MCP client's dialog")
    sub.add_parser("components", help="list installed components")
    f = sub.add_parser("find", help="rank components for a task description")
    f.add_argument("query")
    f.add_argument("--limit", type=int, default=5)
    d = sub.add_parser("describe", help="maturity, ops and dependencies of a component")
    d.add_argument("component")
    i = sub.add_parser("invoke", help="run one op of a component", description=(
        "Run one op. G6 captures Python output until process exit and reports counts only. "
        "Writes below Python (os.write on fd 1/2, C extensions and child processes) are outside this capture. "
        "See docs/cli-output.md."))
    i.add_argument("component")
    i.add_argument("op")
    i.add_argument("params", nargs="?", default="{}", help="JSON object of op parameters")
    i.add_argument("--json", action="store_true", help="print one JSON reply envelope")
    st = sub.add_parser("state", help="snapshot, list, roll back or export the state folder")
    st_sub = st.add_subparsers(dest="state_cmd", required=True)
    st_sub.add_parser("ls", help="list snapshots")
    sn = st_sub.add_parser("snapshot", help="save the current state")
    sn.add_argument("--label", default="")
    rb = st_sub.add_parser("rollback", help="restore a snapshot (the current state is snapshotted first)")
    rb.add_argument("name")
    ex = st_sub.add_parser("export", help="write the state to a zip for sharing (API keys left out)")
    ex.add_argument("path")
    doc = sub.add_parser("doctor", help="check this installation (read-only, no network)")
    doc.add_argument("--json", action="store_true")
    doc.add_argument("--report", metavar="TRACEBACK_FILE",
                     help="build a local error report from a saved Python traceback (caller text stripped; sent "
                          "nowhere)")
    doc.add_argument("--keep-caller-text", action="store_true",
                     help="keep messages, names and paths in the report, with secrets, e-mail addresses and home "
                          "folders masked")
    doc.add_argument("--write", action="store_true",
                     help="write the report under $G6_HOME/diagnostics (without it nothing is written)")
    b = sub.add_parser("bundle", help="open a ready-made bundle in your browser (no id: list them)")
    b.add_argument("bundle_id", nargs="?")
    b.add_argument("--port", type=int, default=0)
    b.add_argument("--no-browser", action="store_true")
    sk = sub.add_parser("skills", help="list G6's skills, or copy them into an agent's skills folder")
    sk_sub = sk.add_subparsers(dest="skills_cmd", required=True)
    sk_sub.add_parser("list", help="list the skills G6 ships")
    si = sk_sub.add_parser("install", help="copy skills into ./.claude/skills (with no names: the using-g6 skill)")
    si.add_argument("names", nargs="*", help="using-g6, a component (e.g. coding_agent_gate) or a skill name")
    si.add_argument("--all", action="store_true", help="the guide, component skills and other bundles; "
                    "Superpowers uses --with-superpowers")
    si.add_argument("--with-superpowers", action="store_true",
                    help="also the superpowers skills for a coding agent (skipped if the superpowers plugin is there)")
    si.add_argument("--user", action="store_true", help="into ~/.claude/skills, for every project")
    si.add_argument("--client", choices=("claude", "codex"), default="claude", help="client skill directory")
    si.add_argument("--force", action="store_true", help="accepted for older scripts and changes nothing: "
                    "an unchanged G6 install is always refreshed, a personal or edited skill is always kept")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Run a CLI call, restoring any capture it installs before returning."""
    with invocation_lock:
        return _main(argv)


def _main(argv: list[str] | None = None) -> int:
    args = _parse_arguments(argv)

    if args.cmd == "workflow":
        from g6.metaharness.surface import Surface, dialog_only
        # a person confirms and approves in an MCP client's dialog and nowhere else: this command records neither
        result = Surface().inspect(args.name) if args.operation == "inspect" else dialog_only(args.operation)
        _print(result)
        return 1 if result.get("completion_state") == "blocked-escalated" else 0

    if args.cmd == "setup":
        from g6.cli import setup

        return setup.main(args)
    if args.cmd == "bundle":
        return _bundle(args)
    if args.cmd == "skills":
        return _skills(args)
    if args.cmd == "state":
        return _state(args)
    if args.cmd == "doctor" and (args.report or args.keep_caller_text or args.write):
        return _doctor_report(args)
    if args.cmd == "doctor":
        from g6.cli.doctor import render, report, run_checks

        checks = run_checks()
        print(json.dumps(report(checks), indent=2) if args.json else render(checks))
        return 1 if report(checks)["status"] == "fail" else 0

    if args.cmd == "invoke":
        from g6.cli._capture import capture_invocation

        with capture_invocation() as capture:
            return _invoke(args, capture)

    from g6.core import discovery
    from g6.core.registry import get_registry
    from g6.core.storage import g6_home

    if args.cmd == "init":
        home = g6_home()
        home.mkdir(parents=True, exist_ok=True)
        print(f"G6 state folder ready: {home}")
        return 0
    if args.cmd == "home":
        print(g6_home())
        return 0
    if args.cmd == "components":
        _print(get_registry().names())
        return 0
    if args.cmd == "find":
        _print(discovery.find(args.query, args.limit))
        return 0
    if args.cmd == "describe":
        info = discovery.describe(args.component)
        _print(info)
        return 0 if info.get("available") else 1


def _invoke(args, capture) -> int:
    from g6.core.door import SENSITIVE_ENV, allowed_sensitive, blocked_reply, invoke_checked
    from g6.core.consent_registry import GuardedRegistry
    from uuid import uuid4

    # The same checked call as g6_invoke and g6.invoke: a verified stands only when G6's own re-check reproduces it, a
    # sensitive op runs only when the person lists it in G6_MCP_SENSITIVE, and a blocked reply exits 1.
    name = f"{args.component}.{args.op}"
    request_id = uuid4().hex[:12]

    diagnostic, output = capture.diagnostic, capture.output

    def failed(message: str, door_reply: dict | None = None, *, code: str = "G6_E_INVOKE_FAILED",
               exit_code: int = 1) -> int:
        error = f"[{code}] {message}"
        reply_request_id = (door_reply.get("request_id") or request_id) if door_reply else request_id
        failure = blocked_reply(error, request_id=reply_request_id)
        if door_reply and door_reply.get("run_id"):
            failure["run_id"] = door_reply["run_id"]
        if args.json:
            if not output(json.dumps(failure, indent=2, default=str)):
                return 1
        else:
            diagnostic(f"{error} completion_state: blocked-escalated")
        return exit_code

    try:
        params = _decode_json(args.params)
    except (ValueError, RecursionError, MemoryError):
        return failed("G6: params must be valid JSON.", code="G6_E_INVALID_PARAMS", exit_code=2)

    try:
        reply = invoke_checked(args.component, args.op, params, allow=allowed_sensitive(), registry=GuardedRegistry(),
                               request_id=request_id,
                               how_to_allow=f"Only the person who runs G6 can allow it, by listing {name} (or "
                                            f"{args.component}) in {SENSITIVE_ENV} where they run g6.")
    except KeyboardInterrupt:
        raise
    except BaseException:  # noqa: BLE001 - op failures must not expose library or exception text
        return failed(f"G6: component {args.component!r}, op {args.op!r} failed while running.")
    if "result" not in reply and not args.json:
        diagnostic(reply["error"])
        return 1
    try:
        encoded = json.dumps(reply if args.json else reply["result"], indent=2, default=str)
    except KeyboardInterrupt:
        raise
    except BaseException:  # noqa: BLE001 - JSON encoding may run a result object's own code
        return failed(f"G6: component {args.component!r}, op {args.op!r}: the result could not be written as JSON.", reply)
    if not output(encoded):
        return 1
    return 0 if reply["ok"] else 1


def entrypoint(argv: list[str] | None = None) -> int:
    """Console ownership continues after main returns, through interpreter shutdown."""
    from g6._warnings import install_process_warning_policy

    with invocation_lock:
        # Parsing imports setup before invocation capture starts. Only the owned
        # process entry changes warning policy; embedding main() leaves it alone.
        install_process_warning_policy()
        return _entrypoint(argv)


def _entrypoint(argv: list[str] | None = None) -> int:
    # Parse before capturing so argparse's help and usage errors keep their streams.
    args = _parse_arguments(argv)
    if args.cmd != "invoke":
        return main(argv)

    import atexit
    from g6.cli._capture import InvokeCapture, current_capture

    capture = current_capture()
    owns_capture = capture is None
    if owns_capture:
        capture = InvokeCapture()
        # Registered before resolving the op, so the op's exit callbacks run first.
        atexit.register(capture.report_late)
    try:
        return main(argv)
    except KeyboardInterrupt:
        if owns_capture:
            atexit.unregister(capture.report_late)
            capture.restore()
        raise


if __name__ == "__main__":
    raise SystemExit(entrypoint())
