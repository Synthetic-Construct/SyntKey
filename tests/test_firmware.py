from pathlib import Path
import subprocess
import tempfile
import unittest

from syntkey.protocol import KEYS, Op, Response, Result, encode, text_chunks

ROOT = Path(__file__).resolve().parents[1]


class FirmwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="syntkey-test-")
        cls.binary = Path(cls.temp.name) / "controller"
        subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                        "-fsanitize=undefined", "-fno-sanitize-recover=all",
                        "-I", str(ROOT / "firmware/include"), str(ROOT / "tests/firmware_native.cpp"),
                        "-o", str(cls.binary)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_controller_safety_and_partial_failures(self):
        subprocess.run([self.binary], check=True)

    def test_python_frames_are_understood_by_real_cpp_controller(self):
        payloads = [b""] + text_chunks("Hello Traveler " * 3)
        commands = [encode(Op.STATUS, 1)]
        commands += [encode(Op.TEXT, i + 2, p) for i, p in enumerate(payloads[1:])]
        commands += [encode(Op.KEY, len(commands) + 1, bytes([KEYS["TAB"]]))]
        commands += [encode(Op.RELEASE, len(commands) + 1)]
        commands += [commands[-1]]  # Replay is rejected, never silently re-executed.
        process = subprocess.run([self.binary, "--wire"], input="\n".join(c.hex() for c in commands) + "\n",
                                 text=True, capture_output=True, check=True)
        responses = [Response.decode(bytes.fromhex(line)) for line in process.stdout.splitlines()]
        self.assertEqual(len(responses), len(commands))
        self.assertTrue(all(r.result == Result.OK for r in responses[:-1]))
        self.assertEqual(responses[-1].result, Result.STALE_ID)
        self.assertEqual(sum(r.completed for r in responses if r.op == Op.TEXT), 45)

    def test_remote_control_disables_and_enables_real_cpp_controller(self):
        commands = [encode(Op.CONTROL, 1, b"\x00"), encode(Op.TEXT, 2, b"Hi"),
                    encode(Op.CONTROL, 3, b"\x01"), encode(Op.TEXT, 4, b"Hi"),
                    encode(Op.CONTROL, 5, b"\x00"), encode(Op.TEXT, 6, b"Hi")]
        process = subprocess.run([self.binary, "--wire"], input="\n".join(c.hex() for c in commands) + "\n",
                                 text=True, capture_output=True, check=True)
        responses = [Response.decode(bytes.fromhex(line)) for line in process.stdout.splitlines()]
        self.assertEqual([r.result for r in responses],
                         [Result.OK, Result.NOT_ARMED, Result.OK, Result.OK, Result.OK, Result.NOT_ARMED])
        self.assertEqual([r.completed for r in responses], [0, 0, 0, 2, 0, 0])
