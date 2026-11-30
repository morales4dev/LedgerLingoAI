import argparse
import asyncio
from collections.abc import Sequence
from contextlib import contextmanager
import json
import sys
import traceback
from typing import Iterator

from ledgerlingo.agent import AgentError, interpret_query
from ledgerlingo.config import SettingsError, load_settings
from ledgerlingo.dimension_lookup import DimensionLookupError
from ledgerlingo.models import QueryInterpretation
from ledgerlingo.orchestrator import process_question
from ledgerlingo.tracing import TraceEvent, TraceSession, TraceSink, TraceSinkError


async def _run_question(
    question: str,
    debug: bool = False,
    trace_sink: TraceSink | None = None,
) -> str:
    settings = load_settings()
    if trace_sink is None:
        return await process_question(question, settings, debug=debug)
    return await process_question(
        question,
        settings,
        debug=debug,
        trace_sink=trace_sink,
    )


async def _run_interpretation(
    question: str,
    trace_sink: TraceSink | None = None,
) -> QueryInterpretation:
    settings = load_settings()
    if trace_sink is None:
        return await interpret_query(question, settings)
    return await interpret_query(question, settings, trace_sink=trace_sink)


class _TraceOutput:
    def __init__(self, trace_file: str | None) -> None:
        self._file = open(trace_file, "x", encoding="utf-8") if trace_file else None

    def __call__(self, event: TraceEvent) -> None:
        json_event = json.dumps(
            event.model_dump(mode="json"),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        turn = f" turn={event.turn}" if event.turn is not None else ""
        print(f"[{event.sequence:04d}] {event.name}{turn}", file=sys.stderr)
        print(
            json.dumps(event.data, ensure_ascii=False, indent=2, sort_keys=True),
            file=sys.stderr,
            flush=True,
        )
        if self._file is not None:
            self._file.write(json_event + "\n")
            self._file.flush()

    def close(self) -> None:
        if self._file is not None:
            self._file.close()


@contextmanager
def _trace_output(
    enabled: bool,
    trace_file: str | None,
) -> Iterator[TraceSink | None]:
    if not enabled:
        yield None
        return

    output = _TraceOutput(trace_file)
    try:
        yield TraceSession(output)
    finally:
        output.close()


def _exit_with_error(
    parser: argparse.ArgumentParser,
    error: Exception,
    debug: bool,
) -> None:
    if debug:
        traceback.print_exception(error)
        parser.exit(status=1)
    parser.exit(status=1, message=f"ledgerlingo: error: {error}\n")


def main(argv: Sequence[str] | None = None) -> int:
    arguments = list(argv) if argv is not None else sys.argv[1:]
    if arguments and arguments[0] == "interpret":
        parser = argparse.ArgumentParser(
            prog="ledgerlingo interpret",
            description="Inspect a natural-language interpretation as JSON.",
        )
        parser.add_argument(
            "question",
            help="Question to interpret without validation or calculation.",
        )
        parser.add_argument(
            "--debug",
            action="store_true",
            help="Print the full exception traceback if interpretation fails.",
        )
        parser.add_argument(
            "--trace",
            action="store_true",
            help="Print detailed agent events to stderr.",
        )
        parser.add_argument(
            "--trace-file",
            metavar="PATH",
            help="Also write the trace as JSON Lines to a new file.",
        )
        args = parser.parse_args(arguments[1:])
        if args.trace_file is not None and not args.trace:
            parser.error("--trace-file requires --trace.")
        try:
            with _trace_output(args.trace, args.trace_file) as trace_sink:
                interpretation = asyncio.run(
                    _run_interpretation(args.question, trace_sink=trace_sink)
                )
        except FileExistsError:
            parser.error(f"trace file already exists: {args.trace_file}")
        except (AgentError, DimensionLookupError, SettingsError, TraceSinkError) as error:
            _exit_with_error(parser, error, args.debug)
        except OSError as error:
            _exit_with_error(parser, error, args.debug)
        print(interpretation.model_dump_json(indent=2))
        return 0

    parser = argparse.ArgumentParser(description="Ask LedgerLingo a question.")
    parser.add_argument("question", help="Question to send to the agent.")
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Print the full exception traceback if processing fails.",
    )
    parser.add_argument(
        "--trace",
        action="store_true",
        help="Print detailed agent events to stderr.",
    )
    parser.add_argument(
        "--trace-file",
        metavar="PATH",
        help="Also write the trace as JSON Lines to a new file.",
    )
    args = parser.parse_args(arguments)
    if args.trace_file is not None and not args.trace:
        parser.error("--trace-file requires --trace.")

    try:
        with _trace_output(args.trace, args.trace_file) as trace_sink:
            answer = asyncio.run(
                _run_question(
                    args.question,
                    debug=args.debug,
                    trace_sink=trace_sink,
                )
            )
    except FileExistsError:
        parser.error(f"trace file already exists: {args.trace_file}")
    except (AgentError, SettingsError, TraceSinkError) as error:
        _exit_with_error(parser, error, args.debug)
    except OSError as error:
        _exit_with_error(parser, error, args.debug)

    print(answer)
    return 0
