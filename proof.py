"""Offline Knolo round trip. Node CLIs run with an isolated home per invocation."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from threading import Timer

from examples import demo
from testshift import ReportError, compare, inspect, load

ROOT = Path(__file__).resolve().parent
PROOF = ROOT / "proof"
BINS = ROOT / "node_modules" / "@knolo"
IMAGE = "skills.v5"
TOPICS = ("stillred", "maskedbreak", "newbreak", "lostcase", "nowunrun",
          "kindchange", "deltaok", "invalidinput")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(value, out, indent=2, sort_keys=True)
        out.write("\n")


def local_check(runs, receipt):
    """A private mix-up check. Keep the record with the trusted CI job."""
    # Preserve BEFORE/AFTER order. Ignore XML layout, timings and log text.
    states = [sorted(run.items()) for run in runs]
    payload = json.dumps(states, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return {"format": "test-shift-pair-v1", "pairSha256": sha256(payload).hexdigest(),
            "receiptSha256": sha256(receipt).hexdigest()}


def save_case(folder, runs, receipt):
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    with (folder / "receipt.json").open("xb") as out:
        out.write(receipt)
    write(folder / "check.json", local_check(runs, receipt))


def load_case(folder, runs):
    receipt = (folder / "receipt.json").read_bytes()
    require(read(folder / "check.json") == local_check(runs, receipt),
            "Local pair or exported receipt changed")
    return receipt


class Sandbox:
    def __init__(self, home):
        self.home = home
        self.config = home / "mcp.json"
        self.image = home / IMAGE
        self.env = {k: v for k, v in os.environ.items() if k.upper() in
                    ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "LANG")}
        self.env.update({k: str(home) for k in ("HOME", "USERPROFILE", "TEMP", "TMP", "TMPDIR")})

    def command(self, tool, *args):
        name = "knolo" if tool == "cli" else f"knolo-{tool}"
        return ["node", BINS / tool / "bin" / (name + ".mjs"), *args]

    def run(self, tool, *args):
        proc = subprocess.run(self.command(tool, *args), cwd=self.home, env=self.env,
                              encoding="utf-8", capture_output=True, timeout=45)
        if proc.returncode:
            raise RuntimeError(f"{tool} {args[0]} failed: {proc.stderr[:500]}")
        return json.loads(proc.stdout)

    def build(self):
        """Only the eight named Markdown files enter the disposable publisher."""
        cards = self.home / "cards"
        managed = self.home / "managed"
        managed.mkdir()
        for topic in TOPICS:
            (cards / topic).mkdir(parents=True)
            source = ROOT / "cards" / topic / "SKILL.md"
            require(not source.is_symlink(), "Expected a regular Markdown file")
            text = source.read_text(encoding="utf-8")
            (cards / topic / "SKILL.md").write_bytes(text.encode("utf-8"))
        config = self.home / "box.json"
        self.run("box", "init", "--config", config, "--agent", "publisher",
                 "--skills", cards, "--managed-skills", managed)
        self.run("box", "build", "--config", config)
        dest = self.home / "share"
        dest.mkdir()
        export = self.run("box", "export", "--config", config, "--out", dest,
                          "--license", "Apache-2.0")
        require(export["ok"] and not export["overrides"], "Box export failed")
        [item] = export["images"]
        require(item["scope"] == "skills" and item["chunks"] == len(TOPICS),
                "Unexpected image contents")
        self.pin = {"byteSha256": item["sha256"], "stateRoot": item["stateRoot"]}
        shutil.copyfile(dest / IMAGE, self.image)
        shutil.copyfile(self.home / ".knolo/box/policy.json", self.home / "policy.json")

    def copy_saved(self):
        self.pin = read(PROOF / "pin.json")
        for name in (IMAGE, "policy.json"):
            shutil.copyfile(PROOF / name, self.home / name)

    def mount(self):
        result = self.run("cli", "mount", "add", "sha256:" + self.pin["byteSha256"],
                          "--path", self.image, "--policy", self.home / "policy.json",
                          "--config", self.config, "--id", "cards", "--agent", "comparison",
                          "--audit-dir", self.home / "audit")
        require(result["ok"], "Could not mount cards")

    @contextmanager
    def server(self):
        # Bound each response separately so CLI work on a slow drive cannot
        # consume the time available to a later MCP request.
        child = subprocess.Popen(self.command("mcp", "--config", self.config),
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 cwd=self.home, env=self.env, text=True, encoding="utf-8")
        serial = 0

        def send(method, params, notify=False):
            nonlocal serial
            serial += 1
            msg = dict(jsonrpc="2.0", method=method, params=params)
            if not notify:
                msg["id"] = serial
            child.stdin.write(json.dumps(msg) + "\n")
            child.stdin.flush()
            if notify:
                return
            timer = Timer(45, child.kill)
            timer.start()
            try:
                for line in child.stdout:
                    reply = json.loads(line)
                    if reply.get("id") == serial:
                        require("error" not in reply, f"MCP request failed: {method}")
                        return reply["result"]
                raise RuntimeError("MCP session ended unexpectedly")
            finally:
                timer.cancel()

        def call(name, **args):
            reply = send("tools/call", {"name": name, "arguments": args})
            require(not reply.get("isError"), f"{name} failed")
            return reply["structuredContent"]

        try:
            send("initialize", dict(protocolVersion="2025-11-25", capabilities={},
                                    clientInfo=dict(name="test-shift", version="1.0")))
            send("notifications/initialized", {}, notify=True)
            yield call
        finally:
            child.stdin.close()
            try:
                child.wait(timeout=4)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
            child.stdout.close()

    def fetch(self, call, topic):
        require(topic in TOPICS, "A fixed topic is required")
        result = call("knolo_search", imageIds=["cards"], query=topic)
        [hit], [receipt] = result["hits"], result["receipts"]
        for row in (hit, receipt):
            require(row["imageId"] == "cards" and row["stateRoot"] == self.pin["stateRoot"],
                    "Search and receipt must refer to this mount")
        card = call("knolo_get", imageId="cards", objectId=hit["objectId"],
                    stateRoot=self.pin["stateRoot"])
        body = card["content"].split("\n\n", 1)[1].strip()
        source = (ROOT / "cards" / topic / "SKILL.md").read_text(encoding="utf-8").strip()
        require(body == source and card["objectId"] == hit["objectId"], "Rule text differs")
        record = receipt["receiptId"]
        require(re.fullmatch(r"qr_[0-9a-f]+", record), "Unexpected receipt id")
        path = self.home / f"{topic}.json"
        self.run("cli", "receipt", "export", record, "--config", self.config,
                 "--out", path, "--redact")
        bundle = read(path)
        require(bundle["receipt"]["receiptId"] == record, "Unrelated export")
        require(bundle["receipt"]["returned"][0]["objectId"] == hit["objectId"],
                "Receipt does not identify this hit")
        return path, body

    def check(self, path, topic):
        bundle = read(path)
        verify = self.run("cli", "receipt", "verify", path, "--pack", self.image)
        cite = self.run("cli", "receipt", "cite", path, "--pack", self.image)
        require(verify["ok"] and verify["decision"] == "allow" and verify["redactedCaller"],
                "Expected an allowed query with the caller redacted")
        require(cite["pack"] == bundle["pack"] == self.pin, "Wrong pack pin")
        require(all(verify[k] == v for k, v in self.pin.items()), "Wrong verified pin")
        record = bundle["receipt"]
        require(record["imageId"] == "cards" and record["hitCount"] == 1,
                "Wrong mount or result count")
        require(record["query"] == topic, "Valid receipt, wrong guidance")
        require(record["receiptId"] == verify["receiptId"], "Unexpected verified receipt")
        return {"verify": verify, "cite": cite}


def process(mode, sandbox):
    cases = demo()
    require(sorted(r["topic"] for r in cases.values()) == sorted(TOPICS), "Scenario gap")
    if mode == "verify":
        sandbox.copy_saved()
        require(read(PROOF / "examples.json") == cases, "Scenario output drifted")
        expected = read(PROOF / "outputs.json")
        for topic in TOPICS:
            result = sandbox.check(PROOF / f"{topic}.json", topic)
            require(result == expected[topic], "Saved CLI output drifted")
            print("verified", topic, result["verify"]["receiptId"])
        # A valid receipt for carry must still be rejected on the swap case.
        try:
            sandbox.check(PROOF / "stillred.json", cases["swap"]["topic"])
        except ValueError as exc:
            if str(exc) != "Valid receipt, wrong guidance":
                raise
            print("rejected cross-pair: verified stillred cannot explain swap")
        else:
            raise AssertionError("A valid but unrelated receipt was accepted")
        return
    sandbox.build()
    if mode == "replay":
        require(sandbox.pin == read(PROOF / "pin.json"), "Rebuild pin differs")
        require(sandbox.image.read_bytes() == (PROOF / IMAGE).read_bytes(), "Rebuild bytes differ")
        require(read(sandbox.home / "policy.json") == read(PROOF / "policy.json"),
                "Rebuilt policy differs")
    sandbox.mount()
    outputs = {}
    with sandbox.server() as call:
        for label, row in cases.items():
            topic = row["topic"]
            path, _ = sandbox.fetch(call, topic)
            outputs[topic] = sandbox.check(path, topic)
            print(label, row["action"], topic, outputs[topic]["verify"]["receiptId"])
    if mode == "record":
        PROOF.mkdir(exist_ok=False)
        write(PROOF / "pin.json", sandbox.pin)
        write(PROOF / "outputs.json", outputs)
        write(PROOF / "examples.json", cases)
        for name in [IMAGE, "policy.json", *(k + ".json" for k in TOPICS)]:
            shutil.copyfile(sandbox.home / name, PROOF / name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["verify", "replay", "record", "explain", "match"])
    parser.add_argument("roots", nargs="*", type=Path)
    files = parser.add_mutually_exclusive_group()
    files.add_argument("--receipt", type=Path, help="portable receipt, checks only the topic")
    files.add_argument("--case-dir", type=Path, help="private comparison and receipt, new for explain")
    args = parser.parse_args()
    pair = args.mode in {"explain", "match"}
    if len(args.roots) != (2 if pair else 0):
        parser.error("explain and match each require BEFORE AFTER")
    if args.mode == "match" and not (args.receipt or args.case_dir):
        parser.error("match requires --receipt FILE or --case-dir DIR")
    if not pair and (args.receipt or args.case_dir):
        parser.error("--receipt and --case-dir only apply to explain and match")
    with tempfile.TemporaryDirectory(prefix="test-shift-") as home:
        sandbox = Sandbox(Path(home).resolve())
        if pair:
            if args.case_dir:
                try:
                    runs = tuple(load(root) for root in args.roots)
                except (ReportError, OSError):
                    raise SystemExit("A private case needs two valid report trees.") from None
                row = compare(*runs)
            else:
                row = inspect(*args.roots)
            sandbox.copy_saved()
            if args.mode == "match":
                try:
                    if args.case_dir:
                        # The CLI must see the same bytes that passed the local check.
                        raw = load_case(args.case_dir, runs)
                        path = sandbox.home / "checked.json"
                        path.write_bytes(raw)
                    else:
                        path = args.receipt.resolve()
                    proof = sandbox.check(path, row["topic"])
                except (ValueError, RuntimeError, OSError, KeyError, TypeError,
                        subprocess.TimeoutExpired):
                    if args.case_dir:
                        raise SystemExit("Rejected receipt or comparison. Check the inputs.") from None
                    raise SystemExit("Rejected: receipt unavailable, invalid or for different guidance.") from None
                if args.case_dir:
                    proof["scope"] = "pair"
                print(json.dumps(dict(comparison=row, **proof), indent=2))
                return
            sandbox.mount()
            with sandbox.server() as call:
                bundle, text = sandbox.fetch(call, row["topic"])
                proof = sandbox.check(bundle, row["topic"])
                if args.case_dir:
                    try:
                        save_case(args.case_dir, runs, bundle.read_bytes())
                    except FileExistsError:
                        raise SystemExit("Choose a new case directory. Existing files preserved.") from None
                    except OSError:
                        raise SystemExit("Could not save the complete private case.") from None
                elif args.receipt:
                    try:
                        with args.receipt.open("xb") as output:
                            output.write(bundle.read_bytes())
                    except FileExistsError:
                        raise SystemExit("Choose a new receipt path. Existing file preserved.") from None
            print(json.dumps(dict(comparison=row, guidance=text, **proof), indent=2))
        else:
            process(args.mode, sandbox)


if __name__ == "__main__":
    main()
