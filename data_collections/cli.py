import argparse
import json
import shlex
import sqlite3
import sys

from data_collections.service import CollectionService

# Errors a single command can raise without stopping the rest of the input.
COMMAND_ERRORS = (PermissionError, LookupError, ValueError, sqlite3.Error)


def main(argv=None, stdin=None, stdout=None, stderr=None):
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr

    parser = argparse.ArgumentParser(prog="data_collections")
    parser.add_argument("--db", required=True, help="path to the SQLite database")
    args = parser.parse_args(argv)

    service = CollectionService(args.db)
    failed = False
    for line_number, line in enumerate(stdin, start=1):
        try:
            tokens = shlex.split(line)
        except ValueError as error:
            print(f"line {line_number}: {error}", file=stderr)
            failed = True
            continue

        if tokens and not run_command(service, tokens, line_number, stdout, stderr):
            failed = True

    return 1 if failed else 0


def run_command(service, tokens, line_number, stdout, stderr):
    """Run one command. Return False if it should count as a batch failure."""
    command, args = tokens[0], tokens[1:]

    try:
        if command == "UR":
            _require_args(command, args, minimum=2)
            service.register_user(args[0], _split_roles(args[1:]))
        elif command == "C":
            _require_args(command, args, minimum=3)
            service.create_collection(args[0], args[1], args[2], args[3:])
        elif command == "E":
            _require_args(command, args, minimum=2)
            service.replace_references(args[0], args[1], args[2:])
        elif command == "U":
            _require_args(command, args, minimum=3, maximum=3)
            service.update_value(args[0], args[1], args[2])
        elif command == "R":
            _require_args(command, args, minimum=2, maximum=2)
            try:
                value = service.read_value(args[0], args[1])
            except PermissionError as error:
                # Denied reads produce blank data without marking the batch as failed.
                print(f"{args[0]}:", file=stdout)
                _report(stderr, line_number, command, error)
                return True
            _print_result(stdout, args[0], value)
        elif command == "V":
            _require_args(command, args, minimum=2, maximum=2)
            try:
                values = service.collect_values(args[0], args[1])
            except PermissionError as error:
                # Denied reads produce blank data without marking the batch as failed.
                print(f"{args[0]}:", file=stdout)
                _report(stderr, line_number, command, error)
                return True
            _print_result(stdout, args[0], dict(sorted(values.items())))
        elif command == "L":
            _require_args(command, args, minimum=2, maximum=2)
            descendants = service.list_descendants(args[0], args[1])
            _print_result(stdout, args[0], descendants)
        else:
            raise ValueError(f"unknown command {command!r}")
    except COMMAND_ERRORS as error:
        _report(stderr, line_number, command, error)
        return False

    return True


def _print_result(stdout, user_id, data):
    print(f"{user_id}: {json.dumps(data, ensure_ascii=False)}", file=stdout)


def _report(stderr, line_number, command, error):
    print(f"line {line_number}: {command}: {_describe(error)}", file=stderr)


def _require_args(command, args, minimum, maximum=None):
    if len(args) < minimum or (maximum is not None and len(args) > maximum):
        raise ValueError(f"wrong number of arguments for {command}")


def _split_roles(tokens):
    # Roles may be given as separate arguments, comma-separated, or both.
    # References are not split: each argument is one complete collection ID.
    return [role for token in tokens for role in token.split(",") if role]


def _describe(error):
    if isinstance(error, KeyError):
        return f"collection {error.args[0]!r} not found"
    return str(error)
