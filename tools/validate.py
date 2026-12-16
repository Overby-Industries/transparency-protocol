#!/usr/bin/env python3
"""Validate OTB-1 records against schema/otb-1.schema.json.

Usage:
    python tools/validate.py [--expect-invalid] [file_or_dir ...]

With no arguments, validates every *.json file under examples/.

A *.json file holds one record. A *.jsonl file holds one record per line,
which is the natural shape for a published ledger file:

    python tools/validate.py ledger-2025.jsonl

--expect-invalid flips the check: every record given must FAIL validation.
That is how tests/invalid/ is run, so a schema change that quietly starts
accepting a malformed record is caught the same way one that breaks a good
example is.

Timestamps are checked as real RFC 3339 instants, not just as strings of
the right shape: 2025-02-30T00:00:00Z is rejected. JSON Schema leaves
"format" optional for validators to enforce; this one enforces it. It also
reads "pattern" the way JSON Schema defines it, as an ECMA-262 regular
expression, where "$" means the very end of the string.
"""
import importlib.util
import json
import re
import sys
from pathlib import Path

try:
    import jsonschema
except ImportError:
    print("Missing dependency: pip install jsonschema", file=sys.stderr)
    sys.exit(2)

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = REPO_ROOT / "schema" / "otb-1.schema.json"

# Timestamps are parsed by telemetry-protocol's validator (the
# deps/telemetry-protocol submodule), the same rules libotf1 and so libotb1
# apply: OTB-1 writes times exactly as OTF-1 does, and keeping one copy of
# the rules means a fix reaches every format at once. It is loaded under its
# own name, since it is also called validate.py.
_OTF1_VALIDATE = REPO_ROOT / "deps" / "telemetry-protocol" / "tools" / "validate.py"


def _load_timestamp_rules():
    if not _OTF1_VALIDATE.exists():
        print("The telemetry-protocol submodule is missing, and its validator parses "
              "timestamps. Fetch it with: git submodule update --init", file=sys.stderr)
        sys.exit(2)
    spec = importlib.util.spec_from_file_location("otf1_validate", _OTF1_VALIDATE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_otf1_validate = _load_timestamp_rules()


def parse_timestamp_ms(text):
    """An OTB-1 timestamp as milliseconds since the Unix epoch, or None.

    telemetry-protocol's parse_timestamp_ms, the Python twin of libotf1's
    parseTimestamp, which libotb1 uses: uppercase T, 'Z' or a numeric
    offset, optional fraction (truncated to milliseconds), and a date and
    time that actually exist. A seconds value of 60 is allowed, for a leap
    second. An instant whose UTC year is outside 0000 to 9999, such as
    9999-12-31T23:59:59-01:00, is refused, since it cannot be written back.
    """
    return _otf1_validate.parse_timestamp_ms(text)


def load_schema():
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        return json.load(f)


def _ecma_pattern(validator, pattern, instance, schema):
    """The "pattern" keyword, read as JSON Schema defines it.

    Patterns are ECMA-262 regular expressions, where "$" matches only at
    the very end of the string. Python's "$" also matches just before a
    trailing newline, which would let the id "INV-2025-0001\n" through.
    """
    if not validator.is_type(instance, "string"):
        return
    anchored = pattern
    if pattern.endswith("$") and not pattern.endswith("\\$"):
        anchored = pattern[:-1] + "\\Z"
    if not re.search(anchored, instance):
        yield jsonschema.ValidationError(f"{instance!r} does not match {pattern!r}")


_Validator = jsonschema.validators.extend(
    jsonschema.Draft202012Validator, {"pattern": _ecma_pattern})


def make_validator(schema=None):
    """The OTB-1 validator: the schema, with timestamps actually checked."""
    schema = schema or load_schema()
    jsonschema.Draft202012Validator.check_schema(schema)
    formats = jsonschema.FormatChecker(formats=())

    @formats.checks("date-time")
    def _is_timestamp(value):
        # "format" constrains strings only; other types are the business of
        # the "type" keyword.
        return not isinstance(value, str) or parse_timestamp_ms(value) is not None

    return _Validator(schema, format_checker=formats)


def problems(validator, record):
    """Human-readable validation errors for one record; empty if it is valid."""
    errors = sorted(validator.iter_errors(record), key=lambda e: list(map(str, e.path)))
    return [
        f"  {'/'.join(str(p) for p in err.path) or '<root>'}: {err.message}"
        for err in errors
    ]


def collect_targets(args):
    if not args:
        return sorted((REPO_ROOT / "examples").glob("*.json"))
    targets = []
    for arg in args:
        p = Path(arg)
        if p.is_dir():
            targets.extend(sorted(p.glob("*.json")))
            targets.extend(sorted(p.glob("*.jsonl")))
        else:
            targets.append(p)
    return targets


def load_records(path):
    """Yield (label, record, parse_error) for every record in a file."""
    with open(path, encoding="utf-8") as f:
        if path.suffix == ".jsonl":
            for number, line in enumerate(f, start=1):
                if not line.strip():
                    continue
                label = f"{path}:{number}"
                try:
                    yield label, json.loads(line), None
                except json.JSONDecodeError as exc:
                    yield label, None, f"not valid JSON: {exc}"
        else:
            try:
                yield str(path), json.load(f), None
            except json.JSONDecodeError as exc:
                yield str(path), None, f"not valid JSON: {exc}"


def main():
    args = sys.argv[1:]
    expect_invalid = "--expect-invalid" in args
    args = [a for a in args if a != "--expect-invalid"]

    validator = make_validator()

    targets = collect_targets(args)
    if not targets:
        print("No files to validate.")
        return 0

    checked = 0
    failures = 0
    for path in targets:
        # A ledger file can hold thousands of records; print one line per file
        # for those and one line per record only when something is wrong.
        quiet = path.suffix == ".jsonl"
        file_checked = 0
        file_failures = 0
        for label, record, parse_error in load_records(path):
            checked += 1
            file_checked += 1
            if parse_error:
                messages = [f"  <root>: {parse_error}"]
            else:
                messages = problems(validator, record)
            is_invalid = bool(messages)

            if expect_invalid:
                if is_invalid:
                    if not quiet:
                        print(f"OK   {label}  (rejected, as it should be)")
                else:
                    failures += 1
                    file_failures += 1
                    print(f"FAIL {label}  (accepted, but must be rejected)")
            elif is_invalid:
                failures += 1
                file_failures += 1
                print(f"FAIL {label}")
                for message in messages:
                    print(message)
            elif not quiet:
                print(f"OK   {label}")

        if quiet and not file_failures:
            print(f"OK   {path}  ({file_checked} records)")

    if failures:
        print(f"\n{failures} of {checked} record(s) failed the check.")
        return 1
    if expect_invalid:
        print(f"\nAll {checked} record(s) rejected by OTB-1, as expected.")
    else:
        print(f"\nAll {checked} record(s) valid against OTB-1.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
