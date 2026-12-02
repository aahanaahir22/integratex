"""Verify the intake, dispatcher, and worker parent chain in console exports."""
import argparse
import json
import re
import time
from pathlib import Path


SPAN = re.compile(r'\{\s*"name":\s*"(stripe\.intake|outbox\.dispatch|workflow\.execute)"')


def spans(paths, run_id):
    decoder = json.JSONDecoder()
    result = {}
    for path in paths:
        data = path.read_text()
        for match in SPAN.finditer(data):
            try:
                span, _ = decoder.raw_decode(data[match.start():])
            except json.JSONDecodeError:
                continue
            if span["attributes"].get("integratex.run_id") == run_id:
                result.setdefault(span["name"], []).append(span)
    return result


def linked(parent, child):
    return (
        parent["context"]["trace_id"] == child["context"]["trace_id"]
        and parent["context"]["span_id"] == child["parent_id"]
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("logs", nargs="+", type=Path)
    args = parser.parse_args()
    end = time.monotonic() + 15
    while time.monotonic() < end:
        result = spans(args.logs, args.run_id)
        for intake in result.get("stripe.intake", []):
            for dispatch in result.get("outbox.dispatch", []):
                if linked(intake, dispatch) and any(
                    linked(dispatch, worker) for worker in result.get("workflow.execute", [])
                ):
                    print("Verified one trace across Stripe intake, outbox dispatch, and worker execution")
                    return
        time.sleep(0.1)
    parser.exit(1, "Could not find the linked intake, dispatcher, and worker spans\n")


if __name__ == "__main__":
    main()
