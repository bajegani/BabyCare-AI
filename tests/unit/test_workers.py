"""Worker supervision with fixed synthetic clocks and no real processes."""
from io import BytesIO
import unittest
from unittest.mock import patch

from babycare.cli import replay
from babycare.core.config import load
from babycare.core.events import decode, encode
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START, audio, pose, sample, speech, vision
from babycare.transport.server import exchange


def heartbeat(module, tick, status="ok"):
    return dict(sample(module, tick, {}, status, heartbeat=True),
                event_id=f"{module}-hb-{tick}")


class WorkerReview(unittest.TestCase):
    def test_f05_heartbeat_only_differs_from_never_seen(self):
        live, unseen = Engine(load()), Engine(load())
        self.assertEqual(live.ingest(heartbeat("audio", 0), START), "heartbeat")
        current, missing = live.snapshot(START), unseen.snapshot(START)
        self.assertEqual(current["evidence"], missing["evidence"])
        self.assertNotEqual(current.get("workers"), missing.get("workers"))
        self.assertEqual(current["workers"]["audio"]["state"], "recovering")

    def test_q07_live_with_stale_audio_differs_from_silence(self):
        live, silent = Engine(load()), Engine(load())
        for engine in (live, silent):
            engine.ingest(audio(0, cry=1), START)
        self.assertEqual(live.ingest(heartbeat("audio", 9), START + 9), "heartbeat")
        left, right = live.snapshot(START + 10), silent.snapshot(START + 10)
        self.assertEqual(left["evidence"]["audio"], "stale")
        self.assertEqual(right["evidence"]["audio"], "stale")
        self.assertNotEqual(left.get("workers"), right.get("workers"))
        self.assertTrue(left["workers"]["audio"]["alive"])
        self.assertEqual(right["workers"]["audio"]["state"], "timed_out")

    def test_heartbeat_age_independent_of_detection_ttl(self):
        engine = Engine(load())
        self.assertEqual(engine.ingest(heartbeat("vision", 0), START + 3), "heartbeat")
        self.assertFalse(engine.snapshot(START + 3)["visible"])

    def test_failure_contact_at_same_capture_revokes_support(self):
        engine = Engine(load())
        engine.ingest(vision(0), START)
        fault = dict(heartbeat("vision", 0, "error"), sequence=2)
        reply = engine.ingest(fault, START)
        self.assertFalse(engine.snapshot(START)["visible"], reply)
        self.assertEqual(reply, "accepted")

    def test_q03_counter_reset_requires_authorized_restart(self):
        engine = Engine(load())
        engine.ingest(audio(8), START + 8)
        reset = dict(audio(9, cry=1), sequence=0, monotonic_ns=0)
        self.assertEqual(engine.ingest(reset, START + 9), "out_of_order")
        self.assertTrue(hasattr(engine, "restart_worker"), "no authorized reset path")
        generation = engine.restart_worker("audio", START + 9)
        self.assertEqual(engine.ingest(dict(reset, worker_generation=generation),
                                       START + 9), "accepted")
        self.assertEqual(engine.snapshot(START + 9)["state"], "ATTENTION_REQUIRED")


def tagged(event, generation, seq=0):
    return dict(event, worker_generation=generation, sequence=seq, monotonic_ns=seq * 10**9)


class Scenario(unittest.TestCase):
    def setUp(self):
        self.engine = Engine(load({"worker_timeout_s": 4}))

    def send(self, tick, event, result="accepted"):
        self.assertEqual(self.engine.ingest(event, START + tick), result)

    def snapshot(self, tick):
        state = self.engine.snapshot(START + tick)
        self.assertTrue(state["is_mock"])
        self.assertEqual(state["physical"], "BLOCKED")
        return state

    def worker(self, tick, module="audio"):
        return self.snapshot(tick)["workers"][module]


class Liveness(Scenario):
    def test_seeded_replay_distinguishes_stale_pose_from_audio_silence(self):
        frames = list(replay(Engine(load()), 109))
        pose_worker = frames[84]["workers"]["pose"]
        self.assertTrue(pose_worker["alive"])
        self.assertEqual(pose_worker["freshness"], "stale")
        self.assertEqual(pose_worker["heartbeat_age_ms"], 0)
        self.assertEqual(frames[100]["workers"]["audio"]["state"], "timed_out")
        self.assertEqual(frames[108]["workers"]["audio"]["state"], "running")

    def test_timeout_masks_age_fresh_cry_and_heartbeat_cannot_restore_it(self):
        self.send(0, audio(0, cry=1))
        self.assertEqual(self.snapshot(3.999)["state"], "ATTENTION_REQUIRED")
        self.assertEqual(self.worker(4)["state"], "timed_out")
        self.assertEqual(self.worker(4)["freshness"], "fresh")
        self.assertTrue(self.worker(4)["connected"])
        self.assertFalse(self.worker(4)["alive"])
        self.assertEqual(self.snapshot(4)["audio"], {})
        self.send(4, heartbeat("audio", 3), "stale")
        self.send(5, heartbeat("audio", 5), "heartbeat")
        self.assertTrue(self.worker(5)["alive"])
        self.assertEqual(self.snapshot(5)["evidence"]["audio"], "unavailable")
        self.send(6, audio(6, sobbing=.15))
        self.assertEqual(self.snapshot(6)["state"], "ATTENTION_REQUIRED")

    def test_delayed_heartbeat_expires_from_capture_not_processing(self):
        self.send(3.999, heartbeat("audio", 0), "heartbeat")
        self.assertEqual(self.worker(3.999)["deadline_in_ms"], 1)
        self.assertEqual(self.worker(4)["state"], "timed_out")
        self.send(4, heartbeat("audio", 0), "duplicate")
        self.assertFalse(self.worker(4)["alive"])
        self.send(4, heartbeat("pose", 0), "stale")
        self.assertEqual(self.worker(4, "pose")["state"], "unseen")

    def test_observations_are_contact_and_do_not_fake_heartbeat(self):
        self.send(0, audio(0))
        self.send(3, audio(3))
        self.assertTrue(self.worker(5)["alive"])
        self.assertIsNone(self.worker(5)["heartbeat_age_ms"])
        self.assertEqual(self.worker(5)["contact_age_ms"], 2000)
        self.send(5, heartbeat("audio", 2), "out_of_order")
        self.assertEqual(self.worker(7)["state"], "timed_out")

    def test_healthy_heartbeat_does_not_extend_observation_or_error(self):
        self.send(0, vision(0))
        self.send(1, heartbeat("vision", 1), "heartbeat")
        self.assertEqual(self.worker(2, "vision")["freshness"], "stale")
        self.assertTrue(self.worker(2, "vision")["alive"])
        self.assertFalse(self.snapshot(2)["visible"])
        self.send(3, vision(3))
        self.send(4, heartbeat("vision", 4, "error"))
        self.assertEqual(self.worker(4, "vision")["state"], "degraded")
        self.send(4, dict(heartbeat("vision", 4), sequence=6, event_id="ok-again"), "stale")
        self.assertFalse(self.snapshot(4)["visible"])
        self.send(5, heartbeat("vision", 5), "heartbeat")
        self.assertEqual(self.worker(5, "vision")["state"], "recovering")
        self.assertFalse(self.snapshot(5)["visible"])

    def test_disconnected_rejects_frames_and_reconnect_preserves_order(self):
        self.send(1, audio(1, cry=1))
        self.engine.set_connected("audio", False, START + 2)
        self.send(3, audio(3), "disconnected")
        self.send(3, heartbeat("audio", 3), "disconnected")
        self.assertFalse(self.worker(3)["connected"])
        self.assertIsNone(self.worker(3)["alive"])
        self.engine.set_connected("audio", True, START + 4)
        self.assertTrue(self.worker(4)["connected"])
        self.assertIsNone(self.worker(4)["alive"])
        self.send(4, audio(3), "stale")
        self.send(4, tagged(audio(4), 0), "out_of_order")
        self.send(4, heartbeat("audio", 4), "heartbeat")
        self.assertEqual(self.snapshot(4)["state"], "AUDIO_UNAVAILABLE")
        self.send(5, audio(5, cry=1))
        self.assertEqual(self.snapshot(5)["state"], "ATTENTION_REQUIRED")

    def test_failure_isolation_and_recovery(self):
        for event in (vision(0), audio(0, cry=1), pose(0), speech(0, "move")):
            self.send(0, event)
        for module in ("vision", "speech", "pose"):
            self.engine.set_connected(module, False, START + 1)
        self.assertEqual(self.snapshot(1)["state"], "ATTENTION_REQUIRED")
        self.assertEqual(self.snapshot(1)["points"], [])
        self.send(2, audio(2, sobbing=.15))
        self.assertTrue(self.snapshot(2)["degraded"])
        self.assertEqual(self.snapshot(2)["state"], "ATTENTION_REQUIRED")
        for module in ("vision", "speech", "pose"):
            self.engine.set_connected(module, True, START + 2)
        for event in (vision(2), speech(2), pose(2)):
            self.send(2, event)
        self.assertFalse(self.snapshot(2)["degraded"])

    def test_pose_restart_clears_alignment_history(self):
        self.send(0, vision(0))
        self.send(0, pose(0))
        self.assertTrue(self.snapshot(0)["points"])
        self.engine.restart_worker("pose", START + 1)
        self.send(1, tagged(pose(1), 1))
        self.assertEqual(self.snapshot(1)["points"], [])
        self.send(1, vision(1))
        self.assertEqual(self.snapshot(1)["points"], pose(1)["payload"]["keypoints"])

    def test_disconnect_or_restart_cancels_same_group_proposal(self):
        for change in ("disconnect", "restart"):
            for module in ("audio", "vision", "speech", "pose"):
                with self.subTest(change=change, module=module):
                    self.engine = Engine(load())
                    self.send(0, audio(0, whimper=1))
                    for t in range(4):
                        self.send(t, vision(t))
                    self.send(3, audio(3, whimper=1))
                    self.assertIsNotNone(self.engine.pending)
                    if change == "disconnect":
                        self.engine.set_connected(module, False, START + 3)
                    else:
                        self.engine.restart_worker(module, START + 3)
                    s = self.snapshot(3)
                    expected = module in ("speech", "pose")
                    self.assertEqual(s["robot"] == "SIMULATED_LULLABY", expected)
                    self.assertEqual(sum(r["request_emitted"] for r in s["timeline"]), int(expected))
                    self.assertEqual(s, self.snapshot(3))

    def test_simultaneous_timeouts_and_heartbeat_only_recovery(self):
        for event in (vision(0), audio(0, cry=1), pose(0), speech(0)):
            self.send(0, event)
        for module, record in self.snapshot(4)["workers"].items():
            self.assertEqual(record["state"], "timed_out")
            self.send(4, heartbeat(module, 4), "heartbeat")
        s = self.snapshot(4)
        self.assertTrue(all(w["state"] == "recovering" for w in s["workers"].values()))
        self.assertEqual(s["state"], "AUDIO_UNAVAILABLE")
        self.assertFalse(s["visible"])


class Restart(Scenario):
    def test_wire_generation_optional_and_strict(self):
        for event in (vision(0), tagged(audio(0), 0), tagged(heartbeat("speech", 1), 2147483647)):
            self.assertEqual(decode(encode(event)), event)
        for value in (True, -1, 2147483648, .5, None, "1"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.engine.ingest(tagged(audio(0), value), START)
        with self.assertRaises(ValueError):
            self.engine.ingest(dict(audio(0), session_id="unrelated"), START)
        with self.assertRaises(ValueError):
            self.engine.ingest(dict(audio(0), restart=True), START)
        self.send(0, tagged(audio(0), 1), "unauthorized")
        self.assertEqual(self.worker(0)["generation"], 0)

    def test_generation_change_rejects_retired_traffic_before_order_checks(self):
        self.send(0, audio(0, cry=1))
        self.assertEqual(self.engine.restart_worker("audio", START + 1), 1)
        self.assertEqual(self.worker(1)["freshness"], "missing")
        self.send(1, audio(0), "retired")
        self.send(1, tagged(audio(0, cry=1), 1), "stale")
        self.send(1, tagged(heartbeat("audio", 1), 1), "heartbeat")
        self.assertEqual(self.snapshot(1)["state"], "AUDIO_UNAVAILABLE")
        self.send(2, tagged(dict(audio(2, cry=1), event_id="audio-0"), 1, 1))
        self.assertEqual(self.worker(2)["state"], "running")
        before = self.snapshot(2)
        self.send(2, dict(audio(2), sequence=9999), "retired")
        self.send(2, tagged(heartbeat("audio", 2, "error"), 0, 10000), "retired")
        self.send(2, tagged(audio(2), 2), "unauthorized")
        self.assertEqual(before, self.snapshot(2))
        self.assertEqual(before["timeline"][-1]["worker_generation"], 1)

    def test_generation_across_ndjson_retry(self):
        self.engine.restart_worker("audio", START)
        sink = BytesIO()
        fresh = encode(tagged(audio(0, sobbing=1), 1))
        frames = encode(audio(0)) + fresh * 2 + encode(tagged(audio(0), 2))
        exchange(BytesIO(frames), sink, lambda e: self.engine.ingest(e, START))
        self.assertEqual(sink.getvalue(), b"retired\naccepted\nduplicate\nunauthorized\n")
        self.assertEqual(self.snapshot(0)["count"], 1)
        self.assertEqual(self.snapshot(0)["state"], "ATTENTION_REQUIRED")

    def test_no_whimper_pair_across_restart_and_fresh_recovery(self):
        for module in ("vision", "audio"):
            with self.subTest(module=module):
                self.engine = Engine(load())
                self.send(0, audio(0, whimper=1))
                self.send(0, vision(0))
                self.engine.restart_worker(module, START + 1)
                self.send(1, tagged(heartbeat(module, 1), 1), "heartbeat")
                for t in range(1, 7):
                    self.send(t, tagged(vision(t), int(module == "vision"), t + 1))
                    if t in (3, 6):
                        self.send(t, tagged(audio(t, whimper=1), int(module == "audio"), t + 1))
                        self.assertEqual(self.snapshot(t)["state"], "WHIMPER_CANDIDATE" if t == 3
                                         else "SIMULATED_LULLABY_REQUEST")

    def test_restart_recovery_requires_valid_observation_and_keeps_confidence(self):
        self.engine.restart_worker("audio", START)
        self.send(0, tagged(heartbeat("audio", 0), 1), "heartbeat")
        self.send(1, tagged(audio(1, status="error"), 1, 1))
        self.assertEqual(self.worker(1)["attempt"], 1)
        with self.assertRaises(ValueError):
            self.engine.ingest(tagged(dict(audio(2), is_mock=False), 1, 2), START + 2)
        self.assertEqual(self.worker(2)["state"], "degraded")
        self.send(2, tagged(dict(audio(2, cry=1), confidence=.1), 1, 2))
        self.assertEqual(self.worker(2)["attempt"], 0)
        self.assertEqual(self.snapshot(2)["state"], "EVIDENCE_UNCERTAIN")
        self.send(3, tagged(audio(3, cry=1), 1, 3))
        self.assertEqual(self.snapshot(3)["state"], "ATTENTION_REQUIRED")

    def test_exact_backoff_boundaries_and_exhaustion(self):
        self.engine.restart_worker("audio", START)
        self.send(3, tagged(heartbeat("audio", 3), 1), "heartbeat")
        for tick, state, generation, delay in (
                (3.999, "recovering", 1, 1), (4, "backoff", 1, 1000),
                (5, "starting", 2, 4000), (9, "backoff", 2, 2000),
                (10.999, "backoff", 2, 1), (11, "starting", 3, 4000),
                (15, "exhausted", 3, None), (1000, "exhausted", 3, None)):
            w = self.worker(tick)
            self.assertEqual((w["state"], w["generation"], w["deadline_in_ms"]),
                             (state, generation, delay))
            with self.assertRaises(ValueError):
                self.engine.restart_worker("audio", START + tick)
        self.send(1000, tagged(audio(1000), 3), "retired")
        with self.assertRaises(ValueError):
            self.engine.set_connected("audio", True, START + 1000)
        self.send(1000, vision(1000))
        self.assertTrue(self.snapshot(1000)["visible"])

    def test_recovery_on_second_attempt_cannot_revive_first(self):
        self.engine.restart_worker("audio", START)
        self.send(4, tagged(audio(4), 1), "retired")
        self.send(5, tagged(audio(5), 1), "retired")
        self.send(5, tagged(audio(4), 2), "stale")
        self.send(5, tagged(audio(5, cry=1), 2))
        self.assertEqual(self.worker(5)["attempt"], 0)
        self.assertEqual(self.snapshot(5)["state"], "ATTENTION_REQUIRED")
        self.assertEqual(self.worker(9)["state"], "timed_out")
        self.assertEqual(self.worker(20)["generation"], 2)

    def test_clock_jump_matches_fine_grained_backoff_with_cap(self):
        cfg = load(dict(worker_timeout_s=1, restart_attempts=8, restart_backoff_s=5))
        first, second = Engine(cfg), Engine(cfg)
        for engine in (first, second):
            engine.restart_worker("pose", START)
        for tick in range(8):
            state = first.snapshot(START + tick)
        self.assertEqual(state["workers"]["pose"]["deadline_in_ms"], 8000)
        for tick in range(8, 201):
            state = first.snapshot(START + tick)
        self.assertEqual(state, second.snapshot(START + 200))
        self.assertEqual(state["workers"]["pose"]["generation"], 8)
        self.assertEqual(state["workers"]["pose"]["state"], "exhausted")

    def test_control_validation_and_reconnect_cannot_extend_attempt(self):
        for key in ("worker_timeout_s", "restart_attempts", "restart_backoff_s"):
            for value in (True, 0, 1.5, 601):
                with self.assertRaises(ValueError):
                    load({key: value})
        with self.assertRaises(ValueError):
            self.engine.set_connected("audio", 1, START + 2)
        with self.assertRaises(ValueError):
            self.engine.restart_worker("motor", START + 2)
        self.engine.restart_worker("audio", START)
        self.engine.set_connected("audio", False, START + 1)
        self.engine.set_connected("audio", True, START + 3)
        with self.assertRaises(ValueError):
            self.engine.set_connected("audio", True, START + 2)
        self.assertEqual(self.worker(4)["state"], "backoff")

    @patch("socket.socket", side_effect=AssertionError("unexpected socket"))
    @patch("subprocess.Popen", side_effect=AssertionError("unexpected process"))
    def test_many_generations_bounded_replay_and_no_side_effects(self, process, sock):
        def run():
            engine = Engine(load())
            for tick in range(1100):
                generation = engine.restart_worker("audio", START + tick)
                event = tagged(dict(audio(tick, cry=1), event_id="reused"), generation)
                self.assertEqual(engine.ingest(event, START + tick), "accepted")
                state = engine.snapshot(START + tick)
                self.assertEqual(state["state"], "ATTENTION_REQUIRED")
                self.assertEqual(state["robot"], "IDLE")
                self.assertEqual(state["physical"], "BLOCKED")
                self.assertTrue(state["is_mock"])
                yield state
            self.assertEqual(len(engine.sensors.workers), 4)
            self.assertEqual(len(engine.sensors.last), 1)
            self.assertEqual(len(engine.sensors.ids), 1024)
            self.assertEqual(len(engine.timeline), 12)
            self.assertEqual(engine.ingest(tagged(audio(1100), 1), START + 1100), "retired")
        for left, right in zip(run(), run(), strict=True):
            self.assertEqual(left, right)
        process.assert_not_called()
        sock.assert_not_called()

    def test_idle_jump_past_both_timeouts_matches_polling(self):
        # The earlier worker timeout determines the interruption boundary.
        def run(poll):
            self.engine = Engine(load(dict(worker_timeout_s=4, visibility_s=6)))
            self.send(0, vision(0))
            if poll:
                self.snapshot(4)
            self.send(6, vision(4))
            self.send(6, audio(4, whimper=1))
            self.send(7, vision(7))
            self.send(7, audio(7, whimper=1))
            return self.snapshot(7)["state"]
        self.assertEqual(run(True), "SIMULATED_LULLABY_REQUEST")
        self.assertEqual(run(False), "SIMULATED_LULLABY_REQUEST")

    def test_ack_loss_after_processing_does_not_repeat_simulation(self):
        class LostAck:
            def write(self, data):
                raise BrokenPipeError

        self.engine.restart_worker("audio", START)
        self.send(0, tagged(audio(0, whimper=1), 1))
        for t in range(4):
            self.send(t, vision(t))
        frame = encode(tagged(audio(3, whimper=1), 1, 1))

        def accept(event):
            reply = self.engine.ingest(event, START + 3)
            self.engine.finish_tick()
            return reply

        with patch.object(self.engine.robot, "request", wraps=self.engine.robot.request) as request:
            with self.assertRaises(BrokenPipeError):
                exchange(BytesIO(frame), LostAck(), accept)
            sink = BytesIO()
            exchange(BytesIO(frame), sink, accept)
            self.assertEqual(sink.getvalue(), b"duplicate\n")
            request.assert_called_once_with(START + 3, "simulate_lullaby", True)
            self.assertEqual(sum(r["request_emitted"] for r in self.snapshot(3)["timeline"]), 1)

    def test_failure_requires_observation_captured_after_fault(self):
        self.send(1, heartbeat("audio", 1, "error"))
        self.send(1, dict(audio(1, cry=1), sequence=3), "stale")
        self.assertEqual(self.snapshot(1)["state"], "AUDIO_UNAVAILABLE")
        self.send(2, audio(2, cry=1))
        self.assertEqual(self.snapshot(2)["state"], "ATTENTION_REQUIRED")
