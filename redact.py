#!/usr/bin/env python3
"""Offline content redaction engine — command line entry point.

    echo "text" | python redact.py                 redact stdin
    python redact.py -f notes.txt                  redact a file
    python redact.py -f notes.txt --explain        show every detection
    python redact.py --serve                       local web UI on 127.0.0.1
    python redact.py --self-test                   run the test suite
    python redact.py --bench                       latency benchmark

No network. No model. Python standard library only.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from engine.pipeline import redact          # noqa: E402
from engine.profanity import DEFAULT_TIERS  # noqa: E402


def _tiers(args) -> frozenset[str]:
    tiers = set(DEFAULT_TIERS)
    if args.mild:
        tiers.add("mild")
    if args.no_profanity:
        return frozenset()
    return frozenset(tiers)


def _explain(result) -> None:
    print("\n--- detections " + "-" * 50, file=sys.stderr)
    if not result.spans:
        print("  (none)", file=sys.stderr)
    for span in result.spans:
        shown = span.replacement or f"[{span.category}]"
        print(f"  {span.start:>5}-{span.end:<5} {span.category:<12} "
              f"{span.text!r:<30} -> {shown!r}", file=sys.stderr)
        print(f"  {'':>11} conf={span.confidence:<5} {span.note}", file=sys.stderr)
    counts = ", ".join(f"{k}={v}" for k, v in sorted(result.counts().items()))
    print(f"\n  {counts or 'nothing detected'}", file=sys.stderr)
    print(f"  {result.elapsed_ms:.2f} ms", file=sys.stderr)


def cmd_redact(args) -> int:
    if args.file:
        text = Path(args.file).read_text(encoding="utf-8")
    elif args.text:
        text = args.text
    else:
        text = sys.stdin.read()

    result = redact(text, tiers=_tiers(args), strict=args.strict,
                    mask_profanity=not args.no_profanity)

    if args.json:
        print(json.dumps({
            "redacted": result.redacted,
            "elapsed_ms": round(result.elapsed_ms, 3),
            "counts": result.counts(),
            "spans": [{"start": s.start, "end": s.end, "category": s.category,
                       "text": s.text, "confidence": s.confidence,
                       "note": s.note} for s in result.spans],
        }, indent=2))
    else:
        print(result.redacted)

    if args.explain:
        _explain(result)
    return 0


def cmd_serve(args) -> int:
    """Local web UI.

    Binds to 127.0.0.1 — the loopback interface. Nothing leaves the machine
    and the port is not reachable from the network. This is still a fully
    offline tool; the browser is just a nicer textarea than a terminal.

    The UI calls back into this same engine rather than reimplementing the
    rules in JavaScript. One engine, one set of tests, no chance of the two
    drifting apart.
    """
    import http.server
    import socketserver

    ui_file = HERE / "ui" / "index.html"

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):          # quiet
            pass

        def _send(self, code, body, ctype):
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self._send(200, ui_file.read_text(encoding="utf-8"),
                           "text/html; charset=utf-8")
            else:
                self._send(404, "not found", "text/plain")

        def do_POST(self):
            if self.path != "/api/redact":
                self._send(404, "not found", "text/plain")
                return
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length) or b"{}")
            tiers = set(DEFAULT_TIERS)
            if payload.get("mild"):
                tiers.add("mild")
            result = redact(
                payload.get("text", ""),
                tiers=frozenset(tiers),
                strict=bool(payload.get("strict")),
                mask_profanity=not payload.get("no_profanity"),
            )
            self._send(200, json.dumps({
                "redacted": result.redacted,
                "elapsed_ms": round(result.elapsed_ms, 3),
                "counts": result.counts(),
                "spans": [{"start": s.start, "end": s.end,
                           "category": s.category, "text": s.text,
                           "confidence": s.confidence, "note": s.note}
                          for s in result.spans],
            }), "application/json")

    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", args.port), Handler) as httpd:
        print(f"offline UI  ->  http://127.0.0.1:{args.port}")
        print("bound to loopback only; ctrl-c to stop")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print()
    return 0


def main() -> int:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("text", nargs="?", help="text to redact (or use stdin / -f)")
    p.add_argument("-f", "--file", help="read input from a file")
    p.add_argument("--json", action="store_true", help="emit JSON with spans")
    p.add_argument("--explain", action="store_true",
                   help="print every detection and why, to stderr")
    p.add_argument("--mild", action="store_true",
                   help="also mask mild profanity (damn, hell, crap)")
    p.add_argument("--no-profanity", action="store_true",
                   help="identifiers only")
    p.add_argument("--strict", action="store_true",
                   help="require checksums; drop context-only identifier matches")
    p.add_argument("--serve", action="store_true", help="start the local web UI")
    p.add_argument("--port", type=int, default=8711)
    p.add_argument("--self-test", action="store_true")
    p.add_argument("--bench", action="store_true")
    p.add_argument("--eval", action="store_true")
    args = p.parse_args()

    if args.self_test:
        from tests import self_test
        return self_test.main()
    if args.bench:
        from tests import benchmark
        return benchmark.main()
    if args.eval:
        from tests import evaluate
        return evaluate.main()
    if args.serve:
        return cmd_serve(args)
    return cmd_redact(args)


if __name__ == "__main__":
    sys.exit(main())