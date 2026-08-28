"""Optional, versioned JSONL events for the Python command-line workers."""

import json
import sys
from typing import TextIO


class CliEventWriter:
    """Write opt-in JSONL events without changing the legacy CLI output."""

    _RESERVED_FIELDS = frozenset({"schemaVersion", "event"})

    def __init__(self, enabled: bool, stream: TextIO):
        self.enabled = enabled
        self.stream = stream

    def emit(self, event_name: str, **payload) -> None:
        """Serialize exactly one versioned event and flush the stream."""
        reserved = self._RESERVED_FIELDS.intersection(payload)
        if reserved:
            raise ValueError(
                "payload cannot overwrite reserved field(s): %s"
                % ", ".join(sorted(reserved))
            )
        if not self.enabled:
            return

        document = {"schemaVersion": 1, "event": event_name, **payload}
        self.stream.write(
            json.dumps(document, ensure_ascii=False, separators=(",", ":")) + "\n"
        )
        self.stream.flush()


def add_events_jsonl_argument(parser) -> None:
    """Register the shared opt-in event flag on an argparse parser."""
    parser.add_argument(
        "--events-jsonl",
        action="store_true",
        help="Emite eventos JSONL versionados junto da saida humana.",
    )


def writer_from_args(args, stream: TextIO | None = None) -> CliEventWriter:
    """Build a writer from a parser result, using stdout by default."""
    return CliEventWriter(args.events_jsonl, sys.stdout if stream is None else stream)
