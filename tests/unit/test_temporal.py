"""Deterministic C2 counterexamples and the C3-A simulation contract."""
from itertools import permutations
import unittest
from unittest.mock import patch

from babycare.core.config import load
from babycare.core.events import utc
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START, audio, pose, sample, speech, vision


def at(event, ms, published=None):
    """Keep integer source sequences while moving the synthetic clocks."""
    return dict(event, capture_time_utc=utc(START + ms / 1000),
                timestamp_utc=utc(START + (ms if published is None else published) / 1000),
                monotonic_ns=ms * 1_000_000)


def whimper(tick):
    return audio(tick, whimper=.15)


def send(engine, offset, *events):
    for event in events:
        outcome = engine.ingest(event, START + offset)
        if outcome != "accepted":
            raise AssertionError(outcome)


def first_window():
    engine = Engine(load())
    send(engine, 0, vision(0), whimper(0))
    send(engine, 1, vision(1))
    send(engine, 2, vision(2))
    return engine


class TemporalReview(unittest.TestCase):
    def test_f01_expired_vision_breaks_continuity(self):
        for poll in (False, True):
            with self.subTest(poll=poll):
                engine = Engine(load())
                send(engine, 0, vision(0), whimper(0))
                if poll:
                    self.assertEqual(engine.snapshot(START + 2)["state"], "DATA_STALE")
                send(engine, 3, vision(3), whimper(3))
                state = engine.snapshot(START + 3)
                self.assertEqual(state["state"], "WHIMPER_CANDIDATE")
                self.assertEqual(state["robot"], "IDLE")

    def test_f01_future_vision_cannot_support_delayed_audio(self):
        engine = Engine(load())
        send(engine, 3, vision(3), whimper(0), whimper(3))
        self.assertEqual(engine.snapshot(START + 3)["robot"], "IDLE")

    def test_f03_all_same_tick_orders(self):
        results = set()
        for events in permutations((pose(0), speech(0), vision(0), whimper(0))):
            engine = Engine(load())
            send(engine, 0, *events)
            first = engine.snapshot(START)["state"]
            send(engine, 1, vision(1))
            send(engine, 2, vision(2))
            send(engine, 3, whimper(3), vision(3))
            results.add((first, engine.snapshot(START + 3)["state"]))
        self.assertEqual(results, {("WHIMPER_CANDIDATE", "SIMULATED_LULLABY_REQUEST")})

    def test_f03_audio_first_cannot_preempt_visibility_loss(self):
        for events in permutations((whimper(3), vision(3, False))):
            with self.subTest(first=events[0]["source"]["module"]):
                engine = first_window()
                send(engine, 3, *events)
                state = engine.snapshot(START + 3)
                self.assertEqual(state["robot"], "IDLE")
                self.assertEqual(state["state"], "MONITORING")

    def test_f04_capture_spacing(self):
        for ms in (2998, 2999, 3000, 3001, 3002):
            with self.subTest(ms=ms):
                engine = first_window()
                send(engine, ms / 1000, at(vision(3), ms), at(whimper(3), ms))
                expected = ("SIMULATED_LULLABY_REQUEST" if 2999 <= ms <= 3001
                            else "WHIMPER_CANDIDATE")
                self.assertEqual(engine.snapshot(START + ms / 1000)["state"], expected)

    def test_q06_snapshot_advances_processing_clock(self):
        engine = Engine(load())
        engine.snapshot(START + 10)
        with self.assertRaises(ValueError):
            engine.ingest(audio(9), START + 9)
        with self.assertRaises(ValueError):
            engine.snapshot(START + 9)


class Ingress(unittest.TestCase):
    def test_four_clocks_and_queue_expiry(self):
        engine = Engine(load())
        event = at(audio(0, cry=.9), 1, 200)
        self.assertEqual(engine.ingest(event, START + 10, arrival=START + .5), "accepted")
        frame = engine.snapshot(START + 10)
        self.assertEqual(frame["state"], "ATTENTION_REQUIRED")
        record = frame["timeline"][0]
        self.assertEqual([record[key] for key in ("capture_time_utc", "timestamp_utc",
                                                  "received_utc", "processed_utc")],
                         [utc(START + t) for t in (.001, .2, .5, 10)])
        self.assertEqual(engine.snapshot(START + 10.001)["state"], "DATA_STALE")
        other = Engine(load())
        self.assertEqual(other.ingest(event, START + 10.001, arrival=START + .5), "stale")
        self.assertEqual(other.snapshot(START + 10.001)["state"], "AUDIO_UNAVAILABLE")

    def test_invalid_times_do_not_advance_clock_or_store_evidence(self):
        engine = Engine(load())
        for bad in (True, -1, "1", float("nan"), float("inf"), START + .0001, 10**20):
            with self.subTest(clock=bad):
                with self.assertRaises(ValueError):
                    engine.snapshot(bad)
                with self.assertRaises(ValueError):
                    engine.ingest(audio(0), bad)
                with self.assertRaises(ValueError):
                    engine.ingest(audio(0), START, arrival=bad)
        for event, arrival in ((at(audio(0), 500, 300), .5),
                               (at(audio(0), 0, 500), .4), (audio(0), 2)):
            with self.assertRaises(ValueError):
                engine.ingest(event, START + 1, arrival=START + arrival)
        self.assertEqual(engine.snapshot(START)["count"], 0)

    def test_source_regressions_and_retransmission(self):
        engine = Engine(load())
        send(engine, 3, at(audio(2, cry=1), 2000, 3000))
        for event, reply in (
                (audio(1), "out_of_order"),
                (at(audio(3), 1000, 3000), "out_of_order"),
                (at(audio(3), 2500, 2800), "out_of_order"),
                (dict(audio(3), monotonic_ns=1), "out_of_order"),
                (at(audio(3), 2000, 3000), "duplicate"),
                (dict(audio(3), event_id="audio-2"), "duplicate"),
                (dict(audio(3), sequence=3), "duplicate")):
            with self.subTest(event=event["event_id"], reply=reply):
                self.assertEqual(engine.ingest(event, START + 3), reply)
        state = engine.snapshot(START + 3)
        self.assertEqual(state["state"], "ATTENTION_REQUIRED")
        self.assertEqual(state["count"], 1)
        send(engine, 3, audio(3))

    def test_freshness_limits_all_sources(self):
        for factory, ttl in ((vision, 2), (audio, 10), (pose, 10), (speech, 10)):
            event = factory(0)
            source = event["source"]["module"]
            with self.subTest(source=source):
                engine = Engine(load())
                send(engine, ttl - .001, event)
                self.assertEqual(engine.snapshot(START + ttl - .001)["health"][source], "ok")
                self.assertEqual(engine.snapshot(START + ttl)["health"][source], "stale")
                self.assertEqual(Engine(load()).ingest(event, START + ttl), "stale")

    def test_large_jump_and_fresh_recovery(self):
        engine = first_window()
        send(engine, 1000, vision(1000), whimper(1000))
        self.assertEqual(engine.snapshot(START + 1000)["state"], "WHIMPER_CANDIDATE")
        self.assertEqual(engine.ingest(audio(0), START + 1000), "duplicate")
        self.assertEqual(engine.snapshot(START + 1000)["robot"], "IDLE")


class Alignment(unittest.TestCase):
    def test_delayed_matching_vision_and_idempotent_request(self):
        engine = first_window()
        with patch.object(engine.robot, "request", wraps=engine.robot.request) as request:
            send(engine, 3, whimper(3))
            self.assertEqual(engine.snapshot(START + 3)["robot"], "IDLE")
            send(engine, 3.5, vision(3))
            frame = engine.snapshot(START + 3.5)
            self.assertEqual(frame["state"], "SIMULATED_LULLABY_REQUEST")
            self.assertEqual(engine.ingest(vision(3), START + 3.5), "duplicate")
            self.assertEqual(engine.ingest(whimper(3), START + 3.5), "duplicate")
            self.assertEqual(engine.snapshot(START + 3.5), frame)
            send(engine, 4, pose(4), vision(4), speech(4))
            request.assert_called_once_with(START + 3.5, "simulate_lullaby", True)

    def test_delayed_audio_uses_continuous_history(self):
        for interrupted in (True, False):
            with self.subTest(interrupted=interrupted):
                engine = Engine(load())
                for t in range(5):
                    send(engine, t, vision(t, visible=not (interrupted and t == 1)))
                send(engine, 4, whimper(0), whimper(3))
                expected = "WHIMPER_CANDIDATE" if interrupted else "SIMULATED_LULLABY_REQUEST"
                self.assertEqual(engine.snapshot(START + 4)["state"], expected)

    def test_vision_expiry_boundary_and_late_backfill(self):
        for delay in (1.999, 2):
            with self.subTest(delay=delay):
                engine = Engine(load())
                send(engine, 0, vision(0), whimper(0))
                send(engine, delay, vision(1))
                send(engine, 2, vision(2))
                send(engine, 3, vision(3), whimper(3))
                expected = "SIMULATED_LULLABY_REQUEST" if delay < 2 else "WHIMPER_CANDIDATE"
                self.assertEqual(engine.snapshot(START + 3)["state"], expected)

    def test_intervening_observation_or_failed_heartbeat(self):
        for interruption in (vision(1, False), audio(1), audio(1, cry=.9),
                             audio(1, status="error"), sample("vision", 1, {}, "error", heartbeat=True)):
            with self.subTest(source=interruption["event_id"]):
                engine = Engine(load())
                send(engine, 0, vision(0), whimper(0))
                send(engine, 1, interruption)
                if interruption["source"]["module"] == "audio":
                    send(engine, 1, vision(1))
                send(engine, 2, vision(2))
                send(engine, 3, vision(3), whimper(3))
                self.assertEqual(engine.snapshot(START + 3)["robot"], "IDLE")

    def test_healthy_contact_does_not_bridge_visibility_gap(self):
        engine = Engine(load())
        send(engine, 0, vision(0), whimper(0))
        contact = sample("vision", 1, {}, heartbeat=True)
        self.assertEqual(engine.ingest(contact, START + 1), "heartbeat")
        send(engine, 2, vision(2))
        send(engine, 3, vision(3), whimper(3))
        self.assertEqual(engine.snapshot(START + 3)["robot"], "IDLE")

    def test_audio_ttl_expires_first_capture_before_delayed_confirmation(self):
        for now in (3.999, 4):
            with self.subTest(now=now):
                engine = Engine(load({"audio_stale_s": 4}))
                send(engine, 0, vision(0), whimper(0))
                for t in range(1, 4):
                    send(engine, t, vision(t))
                send(engine, now, whimper(3))
                expected = "SIMULATED_LULLABY_REQUEST" if now < 4 else "WHIMPER_CANDIDATE"
                self.assertEqual(engine.snapshot(START + now)["state"], expected)

    def test_missing_window_expires_candidate_while_audio_is_healthy(self):
        engine = first_window()
        send(engine, 3, vision(3))
        self.assertEqual(engine.snapshot(START + 3.001)["state"], "WHIMPER_CANDIDATE")
        self.assertEqual(engine.snapshot(START + 3.002)["state"], "MONITORING")
        for t in range(4, 8):
            send(engine, t, vision(t))
        send(engine, 7, whimper(3))
        self.assertEqual(engine.snapshot(START + 7)["robot"], "IDLE")

    def test_pose_as_of_vision_and_speech_only_health(self):
        engine = Engine(load())
        send(engine, 0, pose(0), speech(0, "SYNTHETIC_PHRASE"))
        send(engine, 1, vision(1), audio(1))
        send(engine, 2, pose(2))
        state = engine.snapshot(START + 2)
        self.assertEqual(state["points"], pose(0)["payload"]["keypoints"])
        self.assertEqual(engine.sensors.payload("speech"), {})
        self.assertNotIn("SYNTHETIC_PHRASE", str(state))
        send(engine, 4, vision(4))
        state = engine.snapshot(START + 4)
        self.assertEqual(state["points"], [])
        self.assertFalse(state["degraded"])
        send(engine, 5, sample("pose", 5, {}, "missing"), vision(5))
        self.assertEqual(engine.snapshot(START + 5)["points"], [])

    def test_snapshots_and_inputs_are_detached(self):
        engine = Engine(load())
        event = vision(0)
        send(engine, 0, event, audio(0, cry=1), pose(0))
        frame = engine.snapshot(START)
        event["payload"]["detections"].clear()
        frame["timeline"][0].clear()
        frame["audio"]["cry"] = 0
        frame["points"][0].clear()
        frame["detections"].clear()
        again = engine.snapshot(START)
        self.assertTrue(again["visible"])
        self.assertEqual(again["state"], "ATTENTION_REQUIRED")
        self.assertTrue(again["timeline"][0]["is_mock"])
        self.assertEqual(again["points"], pose(0)["payload"]["keypoints"])

    def test_dense_stream_eviction_and_replay_protection(self):
        engine = Engine(load())
        send(engine, 0, vision(0), whimper(0))
        for i in range(1, 601):
            send(engine, i / 1000, at(pose(i), i), at(whimper(i), i))
        self.assertEqual(len(engine.sensors.ids), 1024)
        self.assertEqual(len(engine.sensors.poses), 16)
        self.assertEqual(len(engine.whimpers), 2)
        self.assertEqual(len(engine.timeline), 12)
        self.assertNotIn("audio-0", engine.sensors.ids)
        self.assertEqual(engine.ingest(whimper(0), START + .6), "out_of_order")
        self.assertEqual(engine.snapshot(START + .6)["points"], [])
        self.assertEqual(engine.snapshot(START + .6)["robot"], "IDLE")

    @patch("socket.socket", side_effect=AssertionError("unexpected socket"))
    @patch("subprocess.Popen", side_effect=AssertionError("unexpected process"))
    def test_permuted_confirmation_emits_one_mock_request(self, process, sock):
        for events in permutations((whimper(3), vision(3), pose(3), speech(3, "move"))):
            engine = first_window()
            with patch.object(engine.robot, "request", wraps=engine.robot.request) as request:
                send(engine, 3, *events)
                state = engine.snapshot(START + 3)
                self.assertEqual(state["state"], "SIMULATED_LULLABY_REQUEST")
                self.assertEqual(state["physical"], "BLOCKED")
                self.assertTrue(state["is_mock"])
                self.assertEqual(sum(r["request_emitted"] for r in state["timeline"]), 1)
                send(engine, 4, vision(4))
                self.assertEqual(engine.snapshot(START + 4)["robot"], "SIMULATED_LULLABY")
                request.assert_called_once_with(START + 3, "simulate_lullaby", True)
        process.assert_not_called()
        sock.assert_not_called()

    def test_expired_evidence_cannot_be_restored_by_backdated_vision(self):
        engine = Engine(load())
        send(engine, 0, vision(0))
        send(engine, 1, whimper(1))
        engine.snapshot(START + 2)
        send(engine, 2, vision(1))
        self.assertEqual(engine.snapshot(START + 2)["state"], "MONITORING")
        send(engine, 2, vision(2))
        send(engine, 3, vision(3))
        send(engine, 4, vision(4), whimper(4))
        self.assertEqual(engine.snapshot(START + 4)["robot"], "IDLE")

    def test_pending_pair_cannot_preempt_next_tick_cry(self):
        for events in permutations((audio(4, cry=1), vision(4))):
            with self.subTest(first=events[0]["event_id"]):
                engine = first_window()
                send(engine, 2.5, at(vision(3), 2500))
                send(engine, 3, whimper(3))
                send(engine, 4, *events)
                state = engine.snapshot(START + 4)
                self.assertEqual(state["state"], "ATTENTION_REQUIRED")
                self.assertEqual(state["robot"], "IDLE")

    def test_explicit_and_implicit_tick_close_are_equivalent(self):
        for close in ("explicit", "snapshot", "advance"):
            with self.subTest(close=close):
                records = []
                engine = first_window()
                engine.log = records.append
                send(engine, 3, whimper(3), vision(3), pose(3), speech(3))
                self.assertEqual(engine.robot.state(START + 3), "IDLE")
                if close == "explicit":
                    engine.finish_tick()
                    engine.finish_tick()
                elif close == "snapshot":
                    engine.snapshot(START + 3)
                send(engine, 4, vision(4))
                self.assertEqual(engine.snapshot(START + 4)["robot"], "SIMULATED_LULLABY")
                self.assertEqual([r["source"] for r in records],
                                 ["audio", "vision", "pose", "speech", "vision"])
                self.assertEqual(sum(r["request_emitted"] for r in records), 1)
                self.assertTrue(records[3]["request_emitted"])
                self.assertEqual(engine.robot.end, START + 23)
