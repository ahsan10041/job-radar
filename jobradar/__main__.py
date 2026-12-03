from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from jobradar.config import ConfigError, load_settings
from jobradar.mailer import send_email
from jobradar.pipeline import Hooks, run, write_outputs
from jobradar.scoring import make_gemini_generate

log = logging.getLogger("jobradar")


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="jobradar", description="Daily filtered job digest.")
    sub = parser.add_subparsers(dest="command", required=True)
    run_cmd = sub.add_parser("run", help="Search, filter, score and email today's matches.")
    run_cmd.add_argument("--config", default="config/settings.yaml", type=Path)
    run_cmd.add_argument("--out", default="out", type=Path, help="Folder for digest.html, digest.txt and jobs.json.")
    run_cmd.add_argument("--dry-run", action="store_true", help="Do not send email and do not update the seen-jobs state.")
    run_cmd.add_argument("--no-email", action="store_true", help="Skip the email but still update the seen-jobs state.")
    run_cmd.add_argument("-v", "--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    for noisy in ("JobSpy", "jobspy", "urllib3", "httpx", "google_genai"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    try:
        settings = load_settings(args.config)
    except (ConfigError, FileNotFoundError, KeyError) as exc:
        log.error("Configuration problem: %s", exc)
        return 2

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    hooks = Hooks(generate=make_gemini_generate(api_key) if api_key else None)
    result = run(settings, hooks=hooks)
    write_outputs(result, args.out)
    log.info("Digest: %s", result.digest.subject)

    if args.dry_run:
        log.info("Dry run: digest written to %s, nothing sent, state unchanged", args.out)
        return 0

    send = not args.no_email and (result.digest.shown > 0 or settings.digest.send_when_empty)
    if send:
        sender = os.environ.get("GMAIL_ADDRESS", "").strip()
        password = os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
        recipient = os.environ.get("DIGEST_TO", "").strip() or sender
        if not sender or not password:
            log.error("GMAIL_ADDRESS and GMAIL_APP_PASSWORD must be set to send the digest")
            return 1
        try:
            send_email(sender, password, recipient, result.digest.subject, result.digest.text, result.digest.html)
        except Exception as exc:
            log.error("Sending the digest failed: %s", exc)
            return 1
        log.info("Digest emailed to %s", recipient)

    result.commit_state()
    log.info("State saved with %d entries", len(result.store))
    return 0


if __name__ == "__main__":
    sys.exit(main())
