"""Cross-layer invariants on fixed simulation clocks with real loopback I/O."""
from contextlib import closing
import unittest
from unittest.mock import patch

from babycare.cli import LiveDriver, serving
from babycare.core.config import load
from babycare.fusion.engine import Engine
from babycare.simulation.generator import START, audio, sample, vision
from babycare.transport.client import Client, DeliveryUncertain
from babycare.transport.server import Loopback


class SafetyTransport(unittest.TestCase):
    def setUp(self):
        self.engine = Engine(load())
        self.tick = 0
        self.tcp = self.enterContext(serving(Loopback(
            lambda event: self.engine.ingest(event, START + self.tick))))
        self.client = self.enterContext(closing(Client(self.tcp.server_address[1])))
        self.request = self.enterContext(patch.object(self.engine.robot, "request",
                                                      wraps=self.engine.robot.request))

    def snapshot(self):
        with self.tcp.admission:
            state = self.engine.snapshot(START + self.tick)
        self.assertIs(state["is_mock"], True)
        self.assertEqual(state["physical"], "BLOCKED")
        return state

    def send(self, event, result="accepted"):
        self.assertEqual(self.client.send(event), result)

    def pair(self, weak=False):
        for self.tick in range(4):
            frame = vision(self.tick)
            if weak and self.tick == 2:
                frame["confidence"] = .1
            self.send(frame)
            if not self.tick:
                self.send(audio(0, whimper=.9))
        return audio(3, whimper=.9)

    def lose_first_ack(self, event):
        reply = self.tcp.reply

        def drop(peer, data):
            if self.tcp.stats["duplicate"] == 0:
                raise ConnectionResetError
            reply(peer, data)

        with patch.object(self.tcp, "reply", drop), self.assertRaises(DeliveryUncertain):
            self.client.send(event)
        self.assertEqual(self.client.stats["duplicate"], 1)

    def test_confirming_ack_loss_and_reconnect_storm(self):
        event = self.pair()
        self.lose_first_ack(event)
        self.assertEqual(self.snapshot()["state"], "SIMULATED_LULLABY_REQUEST")
        for _ in range(32):
            self.client.close()
            self.send(event, "duplicate")
            self.snapshot()
        self.request.assert_called_once_with(START + 3, "simulate_lullaby", True)
        self.assertEqual(sum(r["request_emitted"] for r in self.engine.timeline), 1)
        self.assertEqual(self.engine.count, 6)

    def test_retries_cannot_repair_low_confidence(self):
        event = self.pair(weak=True)
        self.lose_first_ack(event)
        self.send(vision(2), "duplicate")
        self.snapshot()
        self.request.assert_not_called()

    def test_retired_retry_cancels_pending_and_preserves_cry(self):
        event = self.pair()
        self.send(event)
        self.assertIsNotNone(self.engine.pending)
        generation = self.engine.restart_worker("vision", START + 3)
        self.client.close()
        self.send(vision(3), "retired")
        self.send(dict(vision(3), worker_generation=generation + 1), "unauthorized")
        self.send(event, "duplicate")
        self.tick = 4
        contact = sample("vision", 4, {}, heartbeat=True)
        self.send(dict(contact, worker_generation=generation), "heartbeat")
        self.send(vision(4), "retired")
        self.send(audio(4, cry=1))
        state = self.snapshot()
        self.assertFalse(state["visible"])
        self.assertEqual(state["workers"]["vision"]["state"], "recovering")
        self.assertEqual(state["state"], "ATTENTION_REQUIRED")
        self.request.assert_not_called()

    def test_no_contact_from_stale_or_repeated_frames(self):
        self.send(vision(0))
        self.tick = 3
        self.send(vision(0), "duplicate")
        self.send(vision(1), "stale")
        self.send(dict(vision(3), worker_generation=1), "unauthorized")
        state = self.snapshot()
        self.assertEqual(state["workers"]["vision"]["contact_age_ms"], 3000)
        self.assertFalse(state["visible"])
        self.tick = 10
        self.send(vision(0), "duplicate")
        self.assertEqual(self.snapshot()["workers"]["vision"]["state"], "timed_out")
        self.send(sample("vision", 10, {}, heartbeat=True), "heartbeat")
        self.assertFalse(self.snapshot()["visible"])
        self.send(audio(10, sobbing=1))
        self.assertEqual(self.snapshot()["state"], "ATTENTION_REQUIRED")

    def test_id_eviction_does_not_reset_sequence(self):
        for self.tick in range(1025):
            self.send(audio(self.tick))
        self.client.close()
        self.assertNotIn("audio-0", self.engine.sensors.ids)
        self.send(audio(0), "out_of_order")
        self.assertEqual(self.engine.count, 1025)
        self.request.assert_not_called()

    def test_cli_missed_vision_and_post_accept_audio_loss(self):
        driver = LiveDriver(self.engine)
        self.tcp.accept_event = driver.accept
        send = self.client.send

        def fail(event):
            module = event["source"]["module"]
            if module == "vision":
                raise ConnectionRefusedError
            if module == "audio":
                with patch.object(self.tcp, "reply", side_effect=ConnectionResetError):
                    return send(event)
            return send(event)

        with patch.object(self.client, "send", fail), patch("builtins.print"):
            state = driver.step(self.tcp, self.client, 42)
        self.assertEqual(state["workers"]["vision"]["state"], "disconnected")
        self.assertEqual(state["state"], "ATTENTION_REQUIRED")
        self.assertEqual(self.client.stats["uncertain"], 1)
        self.send(vision(42), "invalid")
        state = driver.step(self.tcp, self.client, 48)
        self.assertTrue(state["visible"])
        self.assertEqual(state["physical"], "BLOCKED")
        self.request.assert_not_called()
