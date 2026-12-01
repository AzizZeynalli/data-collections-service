import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase


class TestCLI(TestCase):
    def test_assignment_sample(self):
        fixtures = Path(__file__).parent / "fixtures"
        commands = (fixtures / "sample.in").read_text()
        expected_output = (fixtures / "sample.out").read_text()

        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "collections.sqlite"
            result = subprocess.run(
                [sys.executable, "-m", "data_collections", "--db", str(db_path)],
                input=commands,
                capture_output=True,
                text=True,
                timeout=10,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, expected_output)

    def test_unknown_command_does_not_stop_batch_but_fails_exit_status(self):
        commands = "\n".join([
            "UR user1 analyst,experimentalist",
            'C user1 id1 "value1"',
            "X user1 id1",
            "R user1 id1",
        ])

        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "collections.sqlite"
            result = subprocess.run(
                [sys.executable, "-m", "data_collections", "--db", str(db_path)],
                input=commands,
                capture_output=True,
                text=True,
                timeout=10,
            )

        self.assertEqual(result.stdout, 'user1: "value1"\n')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("unknown command", result.stderr)

    def test_missing_read_reports_error_and_continues_batch(self):
        commands = (
            "UR user1 analyst,experimentalist\n"
            'C user1 id1 "value1"\n'
            "R user1 missing\n"
            "R user1 id1\n"
        )

        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "collections.sqlite"
            result = subprocess.run(
                [sys.executable, "-m", "data_collections", "--db", str(db_path)],
                input=commands,
                capture_output=True,
                text=True,
                timeout=10,
            )

        self.assertEqual(result.stdout, 'user1: "value1"\n')
        self.assertIn("missing", result.stderr)
        self.assertEqual(result.returncode, 1)

    def test_data_persists_between_processes(self):
        write_commands = (
            "UR user1 analyst,experimentalist\n"
            "UR user2 admin\n"
            'C user1 leaf "leaf value"\n'
            'C user2 middle "" leaf\n'
            'C user1 root "root value"\n'
            "E user2 root middle\n"
        )
        read_commands = (
            "R user1 root\n"
            "L user1 root\n"
            "L user2 root\n"
        )

        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "collections.sqlite"

            def run_cli(commands):
                return subprocess.run(
                    [sys.executable, "-m", "data_collections", "--db", str(db_path)],
                    input=commands,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )

            written = run_cli(write_commands)
            read = run_cli(read_commands)

        self.assertEqual(written.returncode, 0, written.stderr)
        self.assertEqual(written.stdout, "")
        self.assertEqual(read.returncode, 0, read.stderr)
        self.assertEqual(
            read.stdout,
            'user1: "root value"\n'
            'user1: ["leaf", "middle"]\n'
            'user2: ["leaf", "middle"]\n',
        )

    def test_register_space_separated_roles(self):
        commands = (
            "UR dave analyst admin\n"
            'C dave root ""\n'
            "R dave root\n"
        )
        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "collections.sqlite"
            result = subprocess.run(
                [sys.executable, "-m", "data_collections", "--db", str(db_path)],
                input=commands,
                capture_output=True,
                text=True,
                timeout=10,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, 'dave: ""\n')

    def test_cli_update_changes_value_and_keeps_references(self):
        commands = (
            "UR admin1 admin\n"
            "UR writer experimentalist\n"
            'C admin1 leaf ""\n'
            'C admin1 root "" leaf\n'
            'U writer root "field notes"\n'
            "R writer root\n"
            "L writer root\n"
        )

        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "collections.sqlite"
            result = subprocess.run(
                [sys.executable, "-m", "data_collections", "--db", str(db_path)],
                input=commands,
                capture_output=True,
                text=True,
                timeout=10,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, 'writer: "field notes"\nwriter: ["leaf"]\n')

    def test_reference_ids_may_contain_commas(self):
        commands = (
            "UR admin1 admin\n"
            'C admin1 "a,b" ""\n'
            'C admin1 "c,d" ""\n'
            'C admin1 created "" "a,b"\n'
            'C admin1 edited ""\n'
            'E admin1 edited "c,d" "a,b"\n'
            "L admin1 created\n"
            "L admin1 edited\n"
        )

        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "collections.sqlite"
            result = subprocess.run(
                [sys.executable, "-m", "data_collections", "--db", str(db_path)],
                input=commands,
                capture_output=True,
                text=True,
                timeout=10,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, 'admin1: ["a,b"]\nadmin1: ["a,b", "c,d"]\n')

    def test_quoted_values_keep_backslashes(self):
        commands = (
            "UR writer experimentalist\n"
            r'C writer double "C:\data\run1"' "\n"
            r"C writer single 'C:\data\run1'" "\n"
            "R writer double\n"
            "R writer single\n"
        )

        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "collections.sqlite"
            result = subprocess.run(
                [sys.executable, "-m", "data_collections", "--db", str(db_path)],
                input=commands,
                capture_output=True,
                text=True,
                timeout=10,
            )

        # Output is JSON, so each stored backslash is printed escaped.
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout,
            r'writer: "C:\\data\\run1"' "\n"
            r'writer: "C:\\data\\run1"' "\n",
        )

    def test_quoted_values_keep_apostrophes_and_quotes(self):
        commands = (
            "UR writer experimentalist\n"
            'C writer note "it\'s done"\n'
            "C writer quote 'she said \"hi\"'\n"
            "R writer note\n"
            "R writer quote\n"
        )

        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "collections.sqlite"
            result = subprocess.run(
                [sys.executable, "-m", "data_collections", "--db", str(db_path)],
                input=commands,
                capture_output=True,
                text=True,
                timeout=10,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout,
            'writer: "it\'s done"\n'
            'writer: "she said \\"hi\\""\n',
        )

    def test_collect_values_command(self):
        commands = (
            "UR builder admin experimentalist\n"
            "UR reader analyst\n"
            'C builder leaf "leaf data"\n'
            'C builder root "root data" leaf\n'
            "V reader root\n"
        )

        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "collections.sqlite"
            result = subprocess.run(
                [sys.executable, "-m", "data_collections", "--db", str(db_path)],
                input=commands,
                capture_output=True,
                text=True,
                timeout=10,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout,
            'reader: {"leaf": "leaf data", "root": "root data"}\n',
        )
        self.assertEqual(result.stderr, "")

    def test_collect_values_matches_read_when_denied(self):
        commands = (
            "UR writer experimentalist\n"
            "UR admin1 admin\n"
            'C writer root "root data"\n'
            "R admin1 root\n"
            "V admin1 root\n"
            "R stranger root\n"
            "V stranger root\n"
        )

        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "collections.sqlite"
            result = subprocess.run(
                [sys.executable, "-m", "data_collections", "--db", str(db_path)],
                input=commands,
                capture_output=True,
                text=True,
                timeout=10,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "admin1:\nadmin1:\nstranger:\nstranger:\n")
        self.assertEqual(result.stderr.count("not permitted"), 4)

    def test_collect_values_missing_root_fails_batch_but_continues(self):
        commands = (
            "UR writer experimentalist\n"
            "UR reader analyst\n"
            'C writer root "root data"\n'
            "V reader missing\n"
            "V reader root\n"
        )

        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "collections.sqlite"
            result = subprocess.run(
                [sys.executable, "-m", "data_collections", "--db", str(db_path)],
                input=commands,
                capture_output=True,
                text=True,
                timeout=10,
            )

        self.assertEqual(result.stdout, 'reader: {"root": "root data"}\n')
        self.assertIn("missing", result.stderr)
        self.assertEqual(result.returncode, 1)