import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from .analyze import analyze, shims

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "node_modules/.bin/tgcloud"
RUNTIME = ROOT / "runtime"


def invoke(args, cwd, stdin=None, cloud=False):
    env = {
        k: os.environ[k]
        for k in ("PATH", "HOME", "TMPDIR", "LANG", "SYSTEMROOT")
        if k in os.environ
    }
    if cloud:
        token = os.getenv("TGCLOUD_TOKEN")
        if not token:
            raise ValueError("Set TGCLOUD_TOKEN to the Serverless CLI Access token")
        env["TGCLOUD_TOKEN"] = token
    result = subprocess.run(
        args, cwd=cwd, env=env, input=stdin, text=True, capture_output=True, timeout=180
    )
    log = result.stdout + result.stderr
    if cloud:
        log = log.replace(token, "[redacted]")
        log = "\n".join(
            line
            for line in log.splitlines()
            if not line.lstrip().startswith("> tgpy_replay(")
        )
    if result.returncode:
        raise ValueError(log[-1800:] or "Command failed")
    return log if cloud else result.stdout


def materialize(folder, report, files, username):
    if not CLI.exists():
        raise ValueError("Install tools first: npm ci --ignore-scripts")
    lib = folder / "tgcloud/lib"
    handlers = folder / "tgcloud/handlers"
    tasks = folder / "tgcloud/tasks"
    for d in (lib, handlers, tasks):
        d.mkdir(parents=True)
    (folder / ".tgcloud").mkdir(mode=0o700)
    (folder / ".gitignore").write_text(".tgcloud/\n")
    (folder / "package.json").write_text('{"private":true,"type":"module"}\n')
    (folder / "tgcloud.jsonc").write_text("{}\n")
    (folder / "report.json").write_text(json.dumps(report, indent=2))
    runtime = invoke(["node", "cli/runtime.mjs"], ROOT).strip()
    shutil.copyfile(ROOT / runtime, lib / "python.js")
    settings = dict(
        username=username,
        inject=report["inject"],
        fsm=report["fsm"],
        env={k: "TGCloud" for k in ("BOT_TOKEN", "TOKEN", "TELEGRAM_BOT_TOKEN")},
    )
    app = dict(settings=settings, entry=report["entry"], files={**files, **shims()})
    (lib / "app.js").write_text(
        "export default " + json.dumps(app, ensure_ascii=False) + ";\n"
    )
    for f in ("engine.js", "host.js"):
        shutil.copyfile(RUNTIME / f, lib / f)
    shutil.copyfile(RUNTIME / "replay.js", tasks / "tgpy_replay.js")
    (tasks / "tgpy_identity.js").write_text("""import {api} from 'sdk'
export default async function(){const {id,username}=await api.getMe({});return {id,username}}
""")
    for kind in report["handlers"]:
        (handlers / (kind + ".js")).write_text(
            "import {handle} from '../lib/host.js'\nexport default async function(event){await handle('"
            + kind
            + "',event)}\n"
        )


def scenarios(path):
    if not path:
        return [], []
    cases = json.loads(path.read_text())
    if not isinstance(cases, list) or not cases:
        raise ValueError("Expected a non-empty JSON array of cases")
    events = []
    for i, c in enumerate(cases, 1):
        if not isinstance(c, dict) or not isinstance(c.get("expect"), list):
            raise ValueError(f"Case {i} needs an expect array")
        if "event" in c:
            events.append(dict(kind=c["kind"], event=c["event"]))
            continue
        uid = c.get("user", 1)
        user = dict(id=uid, first_name="Ada", is_bot=False)
        msg = {
            "chat": dict(id=uid, type="private"),
            "from": user,
            "message_id": i,
            "date": 1700000000,
            "text": c.get("text", ""),
        }
        if "callback" in c:
            events.append(
                dict(
                    kind="callback_query",
                    event={
                        "from": user,
                        "id": str(i),
                        "chat_instance": "test",
                        "message": msg,
                        "data": c["callback"],
                    },
                )
            )
        elif "text" in c:
            events.append(dict(kind="message", event=msg))
        else:
            raise ValueError(f"Case {i} needs text, callback or event")
    for event, case in zip(events, cases):
        if "http" in case:
            event["http"] = case["http"]
    return events, [c["expect"] for c in cases]


def replay(folder, events):
    payload = dict(cases=[dict(kind="check", event={})] + events)
    output = invoke(
        [
            "node",
            str(ROOT / "cli/replay.mjs"),
            str(folder / "tgcloud/tasks/tgpy_replay.js"),
        ],
        folder,
        json.dumps(payload),
    )
    actions = json.loads(output)
    if actions[0]:
        raise ValueError(
            "Bot makes outbound calls at startup; these would repeat on every event"
        )
    return actions[1:]


def verify(actions, expected):
    for i, (got, want) in enumerate(zip(actions, expected, strict=True), 1):
        if len(got) != len(want) or any(
            not isinstance(w, dict)
            or not w
            or any(k not in g or g[k] != v for k, v in w.items())
            for g, w in zip(got, want)
        ):
            raise ValueError(f"Case {i} mismatch: expected {want!r}, got {got!r}")


def main():
    parser = argparse.ArgumentParser(
        prog="tgpy",
        description="Run supported Python Telegram bots in Telegram Serverless",
    )
    parser.add_argument(
        "command", choices=["check", "build", "test", "cloud-test", "deploy"]
    )
    parser.add_argument("entry", type=Path)
    parser.add_argument(
        "--cases",
        type=Path,
        help="JSON scenarios; defaults to cases.json next to entry",
    )
    parser.add_argument(
        "--out", type=Path, default=Path("out"), help="New build directory"
    )
    parser.add_argument(
        "--vendor",
        type=Path,
        help="Directory containing reviewed Python module sources",
    )
    parser.add_argument("--username", default="test_bot", help="Bot username without @")
    parser.add_argument("--target", type=int, help="Expected bot ID for deployment")
    parser.add_argument(
        "--json", action="store_true", help="Machine-readable check report"
    )
    args = parser.parse_args()
    try:
        report, files = analyze(args.entry, args.vendor)
        if args.json and args.command == "check":
            print(json.dumps(report, indent=2))
        else:
            print(
                f"{' + '.join(report['framework'])} | {len(files)} source files | {', '.join(report['handlers'])}",
                flush=True,
            )
            for warning in report["warnings"]:
                print("Warning:", warning, file=sys.stderr)
            for error in report["errors"]:
                print("Blocked:", error, file=sys.stderr)
        if report["errors"]:
            sys.exit(1)
        if args.command == "check":
            return
        path = args.cases or args.entry.resolve().with_name("cases.json")
        if args.command == "build" and not args.cases:
            path = None
        events, expected = scenarios(path)
        for case in events:
            if case["kind"] not in report["handlers"]:
                raise ValueError("No handler for " + case["kind"])
        if args.command == "deploy":
            if args.username == "test_bot" or not re.fullmatch(
                r"[A-Za-z0-9_]{5,32}", args.username
            ):
                raise ValueError("Provide the actual --username before deploying")
            if not args.target or not os.getenv("TGCLOUD_TOKEN", "").startswith(
                "app" + str(args.target) + ":"
            ):
                raise ValueError(
                    "Deployment requires --target BOT_ID matching TGCLOUD_TOKEN"
                )
            if not any(expected) or set(report["handlers"]) != {
                e["kind"] for e in events
            }:
                raise ValueError(
                    "Cover every handler and assert a response before deployment"
                )
        with tempfile.TemporaryDirectory(prefix="tgpy-") as tmp:
            folder = Path(tmp)
            materialize(folder, report, files, args.username)
            actions = replay(folder, events)
            verify(actions, expected)
            print(f"MicroPython startup OK | {len(events)} cases passed", flush=True)
            if args.command == "build":
                if args.out.exists():
                    raise ValueError("Output exists; choose a fresh --out path")
                shutil.copytree(folder, args.out)
                print("Built", args.out)
            if args.command in ("cloud-test", "deploy"):

                def cloud(*argv):
                    result = invoke([str(CLI), *argv], folder, cloud=True)
                    print(result.strip(), flush=True)
                    return result

                info = cloud("run", "tasks/tgpy_identity")
                payload = json.dumps(
                    {"cases": events, "expected": actions}, ensure_ascii=False
                )
                if len(payload.encode()) > 100000:
                    raise ValueError(
                        "Cloud test payload exceeds 100 KB; use smaller synthetic cases"
                    )
                result = cloud("run", "tasks/tgpy_replay", payload)
                if f"TGPY_OK_{len(events)}" not in result:
                    raise ValueError("Cloud test result was not confirmed")
                if args.command == "deploy":
                    if not re.search(
                        r'\bid["\x27]?\s*:\s*' + str(args.target) + r"\b", info
                    ):
                        raise ValueError("Unable to verify target bot ID")
                    found = re.search(
                        r"""username["']?\s*:\s*["']([a-zA-Z0-9_]+)["']""", info
                    )
                    if not found or found[1].lower() != args.username.lower():
                        raise ValueError("Unexpected Telegram username")
                    cloud("fetch")
                    cloud("status")
                    cloud("push", "tgcloud/lib", "tgcloud/handlers")
                    cloud("webhook")
    except (
        ValueError,
        OSError,
        subprocess.TimeoutExpired,
        KeyError,
        TypeError,
    ) as error:
        parser.exit(1, "tgpy: " + str(error) + "\n")
