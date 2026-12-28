"""Voice problems that could freeze, crash or silence JazAI. Sound devices are simulated here."""
import errno
import hashlib
import http.server
import importlib.util
import io
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "voice"))
sys.path.insert(0, str(Path(__file__).parent))

import jazai_voice_helper as h  # noqa: E402
from app.core import voice_client as vc  # noqa: E402
from test_voice_helper import FakeAudio, FakeSTT, FakeTTS, make_engine  # noqa: E402

HELPER = ROOT / "voice" / "jazai_voice_helper.py"


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class PortAudioError(Exception):
    pass


class FakeStream:
    def __init__(self, sd, fail_start=False):
        self.sd, self.fail_start, self.active, self.closed_by = sd, fail_start, True, []

    def start(self):
        if self.fail_start:
            raise PortAudioError("Error starting stream")
        self.sd.open.append(self)

    def stop(self, ignore_errors=True):
        self.active = False

    abort = stop

    def close(self, ignore_errors=True):
        self.closed_by.append(threading.get_ident())
        if self in self.sd.open:
            self.sd.open.remove(self)


class FakeSoundDevice:
    """The parts of the sounddevice module that the helper uses."""

    def __init__(self):
        self.open, self.current, self.refreshed = [], None, 0
        self.stale = False          # the device list is older than the last plug or unplug
        self.fail_start = False
        self.callback = None

    def _initialize(self):
        self.refreshed += 1
        self.stale = False

    def _terminate(self):
        assert not self.open, "PortAudio was closed while a stream was open"

    def _check(self):
        if self.stale:
            raise PortAudioError("Error opening stream: Invalid device [PaErrorCode -9996]")

    def play(self, samples, rate):
        self._check()
        self.current = FakeStream(self)
        self.current.start()

    def stop(self):
        if self.current is not None:
            self.current.stop()
            self.current.close()

    def wait(self):
        while self.current.active:
            time.sleep(0.01)

    def get_stream(self):
        return self.current

    def InputStream(self, callback=None, **_options):
        self._check()
        self.callback = callback
        self.last_input = FakeStream(self, self.fail_start)
        return self.last_input


class FakeNumpy:
    @staticmethod
    def zeros(count, dtype=None):
        return [0.0] * count

    @staticmethod
    def concatenate(chunks):
        return [value for chunk in chunks for value in chunk]


class Column(list):
    def copy(self):
        return Column(self)


class Block:
    def __init__(self, frames):
        self.frames = frames

    def __getitem__(self, _key):
        return Column([0.5] * self.frames)


def real_audio():
    sd = FakeSoundDevice()
    with patch.dict(sys.modules, {"sounddevice": sd, "numpy": FakeNumpy()}):
        return h.SoundDeviceAudio(), sd


class Playback(unittest.TestCase):
    def test_stop_never_closes_the_stream_from_a_second_thread(self):
        audio, sd = real_audio()
        event = threading.Event()
        player = threading.Thread(target=audio.play, args=([0.0] * 24000, 24000, event))
        player.start()
        while not sd.open:
            time.sleep(0.005)
        event.set()
        audio.stop()
        self.assertEqual(sd.open, [])           # it is quiet when stop() returns
        player.join(30)
        self.assertEqual(set(sd.current.closed_by), {player.ident})

    def test_unplugged_device_does_not_block_speech_for_ever(self):
        audio, sd = real_audio()                # this stream stays "active": the end is never reported
        with patch.object(h, "time", Mock(monotonic=Mock(side_effect=[0.0, 0.0, 99.0, 99.0]))):   # not the clock of other threads
            player = threading.Thread(target=audio.play, args=([0.0] * 240, 24000, threading.Event()), daemon=True)
            player.start()
            player.join(30)
        self.assertFalse(player.is_alive())
        self.assertEqual(sd.open, [])

    def test_device_list_is_read_again_after_a_headset_change(self):
        audio, sd = real_audio()
        sd.stale = True
        audio.start_recording(16000, 30)
        self.assertEqual(sd.refreshed, 1)
        audio.stop_recording()
        self.assertEqual(sd.open, [])

    def test_failed_microphone_start_is_closed(self):
        audio, sd = real_audio()
        sd.fail_start = True
        with self.assertRaises(PortAudioError):
            audio.start_recording(16000, 30)
        self.assertTrue(sd.last_input.closed_by)

    def test_recording_is_kept_when_the_device_disappears(self):
        audio, sd = real_audio()
        audio.start_recording(16000, 30)
        sd.callback(Block(100), 100, None, None)
        sd.last_input.active = False            # unplugged: no more sound arrives
        self.assertEqual(len(audio.stop_recording()), 100)

    def test_no_sound_system_does_not_stop_the_helper(self):
        with patch.object(h, "SoundDeviceAudio", side_effect=OSError("PortAudio library not found")):
            engine = h.VoiceEngine(FakeTTS, FakeSTT, h.open_audio())
        self.assertEqual(engine.transcribe([0.0] * 16000), "hello jazai")    # the companion still works
        with self.assertRaisesRegex(RuntimeError, "Sound is not available"):
            engine.start_recording()
        self.assertFalse(engine.recording)


class Speaking(unittest.TestCase):
    def test_stop_also_drops_speech_that_waits(self):
        engine = make_engine()
        started, go = threading.Event(), threading.Event()

        def play(samples, _rate, _event):
            engine.audio.played.append(len(samples))
            started.set()
            go.wait(60)

        engine.audio.play = play
        first = threading.Thread(target=engine.speak, args=("One.",))
        first.start()
        self.assertTrue(started.wait(30))
        second = threading.Thread(target=engine.speak, args=("Two.",))
        second.start()
        time.sleep(1)                           # until it waits for its turn
        engine.stop_speaking()
        go.set()
        first.join(30)
        second.join(30)
        self.assertEqual(len(engine.audio.played), 1)

    def test_a_part_with_nothing_to_say_is_skipped(self):
        class Picky(FakeTTS):
            def create(self, text, voice):
                if "---" in text:
                    raise ValueError("Nothing to synthesize")
                return super().create(text, voice)

        engine = h.VoiceEngine(Picky, FakeSTT, FakeAudio())
        text = "First. " + "-" * 300 + " " + "Last " * 60
        self.assertGreaterEqual(engine.speak(text), 1)
        self.assertTrue(engine.synthesize(text)[1])
        self.assertEqual(engine.synthesize("---")[1], b"")

    def test_half_an_emoji_is_harmless(self):
        h.clean_for_speech("hi \ud83d there").encode("utf-8")

    def test_words_are_not_cut_in_two(self):
        words = "extraordinary " * 60
        self.assertEqual({w for chunk in h.split_sentences(words) for w in chunk.split()}, {"extraordinary"})

    def test_speaking_does_not_wait_for_the_hearing_model(self):
        release = threading.Event()
        engine = h.VoiceEngine(FakeTTS, lambda: release.wait(60) and FakeSTT(), FakeAudio())
        loading = threading.Thread(target=engine.warm_up)
        loading.start()
        time.sleep(0.1)
        speaker = threading.Thread(target=engine.speak, args=("Hello.",))
        speaker.start()
        speaker.join(30)
        self.assertFalse(speaker.is_alive())
        release.set()
        loading.join(30)


class Recording(unittest.TestCase):
    def test_microphone_closes_by_itself_and_can_be_used_again(self):
        engine = make_engine()
        with patch.object(h, "MAX_RECORD_SECONDS", 0.1):
            engine.start_recording()            # JazAI crashes here: "stop" never comes
            deadline = time.time() + 30
            while engine.recording and time.time() < deadline:
                time.sleep(0.02)
        self.assertFalse(engine.recording)
        engine.start_recording()
        self.assertEqual(engine.stop_recording(), "hello jazai")

    def test_words_before_the_time_limit_are_kept(self):
        engine = make_engine()
        with patch.object(h, "MAX_RECORD_SECONDS", 0.05):
            engine.start_recording()
            time.sleep(0.4)
        self.assertEqual(engine.stop_recording(), "hello jazai")
        self.assertEqual(engine.stop_recording(), "")

    def test_two_quick_presses_open_one_microphone(self):
        engine = make_engine()
        opened, results = [], []

        def slow_start(_rate, _seconds):
            opened.append(1)
            time.sleep(0.2)

        engine.audio.start_recording = slow_start

        def press():
            try:
                engine.start_recording()
                results.append("ok")
            except RuntimeError:
                results.append("busy")

        presses = [threading.Thread(target=press) for _ in range(2)]
        [p.start() for p in presses]
        [p.join(30) for p in presses]
        self.assertEqual((len(opened), sorted(results)), (1, ["busy", "ok"]))
        engine.stop_recording()


class ServerStart(unittest.TestCase):
    def test_the_port_is_not_shared_on_windows(self):
        spec = importlib.util.spec_from_file_location("helper_on_windows", HELPER)
        module = importlib.util.module_from_spec(spec)
        with patch.object(sys, "platform", "win32"):
            spec.loader.exec_module(module)
        server = module.serve(None, "t", free_port())
        try:
            self.assertFalse(server.allow_reuse_address)
        finally:
            server.server_close()

    def test_start_does_not_look_up_the_computer_name(self):
        with patch("socket.getfqdn", side_effect=AssertionError("slow name lookup")):
            h.serve(make_engine(), "t", free_port()).server_close()

    def test_second_helper_stops_before_it_touches_the_token(self):
        port = free_port()
        first = h.serve(make_engine(), "t" * 40, port)
        try:
            with patch.object(h, "open_audio", FakeAudio), patch.object(h, "use_system_certificates"), \
                    patch.object(h, "load_or_create_token") as token, patch.object(h.VoiceEngine, "warm_up") as warm, \
                    patch("sys.stderr", io.StringIO()):
                self.assertEqual(h.main(["--port", str(port)]), h.PORT_IN_USE)
            token.assert_not_called()
            warm.assert_not_called()
        finally:
            first.server_close()

    def test_damaged_token_is_replaced(self):
        for damage in (b"\0" * 43, b"\xff\xfe" * 30):
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "voice.token"
                path.write_bytes(damage)
                token = h.load_or_create_token(path)
                self.assertRegex(token, r"^[A-Za-z0-9_-]{32,}$")

    def test_strange_token_header_is_refused(self):
        port = free_port()
        server = h.serve(make_engine(), "t" * 40, port)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=30) as raw:
                raw.sendall(b"GET /status HTTP/1.0\r\nHost: 127.0.0.1:%d\r\nX-JazAI-Token: \xe9\r\n\r\n" % port)
                self.assertIn(b"401", raw.recv(200))
        finally:
            server.shutdown()
            server.server_close()

    def test_helper_ends_when_jazai_is_gone(self):
        code = ("import sys, time; sys.path.insert(0, %r); import jazai_voice_helper as h; "
                "h.exit_with_parent(int(sys.argv[1])); time.sleep(60); sys.exit(9)" % str(HELPER.parent))
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait(90)
        self.assertEqual(subprocess.run([sys.executable, "-c", code, str(gone.pid)], timeout=150).returncode, 0)


class Models(unittest.TestCase):
    def test_hearing_model_on_this_computer_is_used_without_the_internet(self):
        model = Mock()
        with patch.dict(sys.modules, {"faster_whisper": types.SimpleNamespace(WhisperModel=model)}):
            h.WhisperSTT()
            self.assertEqual([c.kwargs.get("local_files_only") for c in model.call_args_list], [True])
            model.reset_mock()
            model.side_effect = [RuntimeError("Unable to open file 'model.bin'"), Mock()]
            h.WhisperSTT()
            self.assertFalse(model.call_args_list[-1].kwargs.get("local_files_only"))

    def test_dropped_download_is_tried_again(self):
        data = b"voice" * 1000
        files = {"a.bin": (hashlib.sha256(data).hexdigest(), len(data))}
        with tempfile.TemporaryDirectory() as folder, patch.object(h, "MODEL_FILES", files), \
                patch.object(h.urllib.request, "urlopen", side_effect=[io.BytesIO(data[:99]), io.BytesIO(data)]), \
                patch.object(h.time, "sleep"), patch("sys.stdout", io.StringIO()):
            h.download_models(Path(folder))
            self.assertEqual((Path(folder) / "a.bin").read_bytes(), data)

    def test_full_disk_leaves_no_partial_file(self):
        full = Mock(side_effect=OSError(errno.ENOSPC, "No space left on device"))
        with tempfile.TemporaryDirectory() as folder, patch.object(h, "MODEL_FILES", {"a.bin": ("0", 10)}), \
                patch.object(h.urllib.request, "urlopen", return_value=MagicMock(
                    __enter__=lambda self: self, __exit__=lambda *_: False, read=full)) as fetch, \
                patch("sys.stdout", io.StringIO()):
            with self.assertRaisesRegex(SystemExit, "Could not download a.bin"):
                h.download_models(Path(folder))
            self.assertEqual(os.listdir(folder), [])
        self.assertEqual(fetch.call_count, 1)       # trying again does not help

    def test_file_held_by_a_virus_scanner(self):
        with patch.object(h.os, "replace", side_effect=[PermissionError(5, "Access is denied"), None]) as move, \
                patch.object(h.time, "sleep"):
            h.replace_file("a", "b")
        self.assertEqual(move.call_count, 2)

    def test_espeak_gets_a_path_it_can_read_for_any_user_name(self):
        class EspeakAPI:
            @staticmethod
            def _data_path_argument(data_path, version, tempdir=None):
                return str(data_path).encode("utf-8")

        api = types.ModuleType("phonemizer.backend.espeak.api")
        api.EspeakAPI = EspeakAPI
        before = os.getcwd()
        with tempfile.TemporaryDirectory() as folder, \
                patch.dict(sys.modules, {name: types.ModuleType(name) for name in
                                         ("phonemizer", "phonemizer.backend", "phonemizer.backend.espeak")}), \
                patch.dict(sys.modules, {"phonemizer.backend.espeak.api": api}):
            data = Path(folder) / "Jos\u00e9" / "espeak-ng-data"
            data.mkdir(parents=True)
            try:
                h.use_plain_espeak_path()
                given = EspeakAPI._data_path_argument(data, (1, 52))
                self.assertTrue(given.isascii())
                self.assertTrue(os.path.samefile(given.decode("ascii"), data))
            finally:
                os.chdir(before)


class Client(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.port = free_port()
        for patcher in (patch.dict(os.environ, {"LOCALAPPDATA": self.folder.name}),
                        patch.object(vc, "BASE", "http://127.0.0.1:%d" % self.port),
                        patch.object(vc, "_started", False), patch.object(vc, "_register", None)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_helper(self):
        engine = make_engine()
        server = h.serve(engine, h.load_or_create_token(vc.token_file()), self.port)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return engine

    def test_same_exit_code_for_a_used_port(self):
        self.assertEqual(vc.PORT_IN_USE, h.PORT_IN_USE)

    def test_long_reply_in_another_alphabet_is_accepted(self):
        self.run_helper()
        for text in ("\u4f60\u597d" * 2500, "\U0001f389" * 5000):
            vc.speak(text, "bf_emma")

    def test_proxy_settings_are_not_used(self):
        self.run_helper()
        dead = "http://127.0.0.1:%d" % free_port()
        with patch.dict(os.environ, {"HTTP_PROXY": dead, "http_proxy": dead, "NO_PROXY": "", "no_proxy": ""}):
            self.assertTrue(vc.available())
            vc.speak("Hello.")

    def test_another_program_on_the_port_is_not_the_helper(self):
        class Other(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", self.port), Other)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            self.assertFalse(vc.available())
        finally:
            server.shutdown()
            server.server_close()

    def test_a_helper_that_ends_at_once_is_not_waited_for(self):
        process = Mock(poll=Mock(return_value=1))
        with patch.object(vc, "installed", return_value=True), patch.object(vc.subprocess, "Popen", return_value=process):
            begin = time.time()
            self.assertFalse(vc.start_helper(wait=60))
        self.assertLess(time.time() - begin, 30)     # on Windows each look at a closed port takes 1.5 seconds

    def test_the_helper_is_told_who_started_it(self):
        with patch.object(vc, "installed", return_value=True), \
                patch.object(vc.subprocess, "Popen", side_effect=OSError) as start:
            vc.start_helper()
        command = start.call_args.args[0]
        self.assertEqual(command[command.index("--parent") + 1], str(os.getpid()))
        self.assertEqual(start.call_args.kwargs["cwd"], str(vc.local_dir()))   # not the program folder: it must stay replaceable

    def test_crashed_helper_is_started_again(self):
        h.load_or_create_token(vc.token_file())
        registered = []
        register = registered.append

        def start(*_args, **_options):
            self.engine = self.run_helper()
            return Mock(poll=Mock(return_value=None))

        with patch.object(vc, "installed", return_value=True), patch.object(vc.subprocess, "Popen", side_effect=start):
            with patch.object(vc, "_started", True), patch.object(vc, "_register", register):
                vc.start_listening()
        self.assertTrue(self.engine.recording)
        self.assertEqual(len(registered), 1)

    def test_nothing_is_started_when_voice_was_never_on(self):
        h.load_or_create_token(vc.token_file())
        with patch.object(vc.subprocess, "Popen") as start:
            with self.assertRaises(vc.VoiceError):
                vc.speak("Hello.")
        start.assert_not_called()

    def test_damaged_token_file_is_reported_plainly(self):
        vc.token_file().parent.mkdir(parents=True)
        vc.token_file().write_bytes(b"\xff\xfe\xff")
        with self.assertRaises(vc.VoiceError):
            vc.speak("Hello.")

    def test_settings_file_held_for_a_moment(self):
        real, calls = Path.replace, []

        def replace(path, target):
            calls.append(path)
            if len(calls) == 1:
                raise PermissionError(5, "Access is denied")
            return real(path, target)

        with patch.object(Path, "replace", replace):
            vc.save_settings({"speak_replies": True})
        self.assertTrue(vc.load_settings()["speak_replies"])


if __name__ == "__main__":
    unittest.main()
