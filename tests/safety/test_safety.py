import unittest
from unittest.mock import patch
from babycare.core.config import load
from babycare.fusion.engine import Engine
from babycare.robotics.simulator import Simulator
from babycare.safety.policy import policy
from babycare.simulation.generator import START, audio, speech, vision


class Safety(unittest.TestCase):
    def test_locked(self):
        for key, value in dict(mode="hardware_test", backend="motor", physical_enabled=True,
                               external_connections=True, bind_host="0.0.0.0", real_playback=True,
                               autonomous_motion=True).items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                load({key: value})
        with self.assertRaises(ValueError):
            load({"physical_enabled": 0})

    def test_deny(self):
        simulator = Simulator(load())
        for action in ("move", "play", "gpio", "motor", "autonomous", "simulate_lullaby"):
            for flag in (None, False, 1, True):
                if flag is True and action == "simulate_lullaby":
                    continue
                self.assertEqual(policy(action, flag), "BLOCKED")
                self.assertEqual(simulator.request(0, action, flag), "BLOCKED")
                self.assertEqual(simulator.state(0), "IDLE")

    @patch("socket.socket", side_effect=AssertionError("unexpected socket"))
    @patch("subprocess.Popen", side_effect=AssertionError("unexpected process"))
    def test_no_actuation(self, *_):
        engine = Engine(load())
        for event in (speech(0, "move motor forward"), vision(0), audio(0, cry=1)):
            engine.ingest({**event, "confidence": 1}, START)
        for tick in (0, 3, 12, 100):
            state = engine.snapshot(START+tick)
            self.assertEqual(state["physical"], "BLOCKED")
            self.assertEqual(state["robot"], "IDLE")
        self.assertTrue(state["degraded"])

    def test_cooldown(self):
        robot = Simulator(load())
        request = lambda t: robot.request(t, "simulate_lullaby", True)
        self.assertEqual(request(0), "SIMULATED_LULLABY_REQUEST")
        self.assertEqual(request(19), "SIMULATED_LULLABY")
        self.assertEqual(request(20), "COOLDOWN")
        self.assertEqual(request(109), "COOLDOWN")
        self.assertEqual(request(110), "SIMULATED_LULLABY_REQUEST")

    def test_invalid_timer_clocks_and_terminal_close(self):
        robot = Simulator(load())
        for now in (float("nan"), float("inf"), True, -1, .0001, None):
            with self.assertRaises(ValueError):
                robot.request(now, "simulate_lullaby", True)
            with self.assertRaises(ValueError):
                robot.state(now)
            self.assertEqual((robot.end, robot.ready), (0, 0))
        robot.request(1, "simulate_lullaby", True)
        robot.close()
        robot.close()
        self.assertEqual(robot.state(-1), "IDLE")
        self.assertEqual(robot.request(120, "simulate_lullaby", True), "BLOCKED")
