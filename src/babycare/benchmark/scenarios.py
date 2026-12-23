"""Latent scripts and deterministic, separate observation corruption."""
from dataclasses import dataclass
from random import Random

from babycare.simulation.generator import audio, vision

HELD = (101, 211, 307, 401, 503, 601, 701, 809, 907, 1009)
DEV = (11, 23, 37, 47, 59)
NEGATIVE = "normal single repeated interrupted irregular absence pair".split()
SCRIPTS = NEGATIVE[:-1] + """
clean no_vision no_audio weak_vision weak_audio conflict delay stale reordered
duplicate skew disconnect noise combined gap boundary""".split()
FACTORS = dict(delay=[0, 1, 3, 10], loss=[0, .2, .5, .8], noise=[0, .1, .25, .5],
               lag=[0, 1, 2, 3], outage=[0, 3, 6, 12], threshold=[.05, .15, .3, .5],
               min_vision_confidence=[.3, .5, .7, .9], min_audio_confidence=[.3, .5, .7, .9])


@dataclass(frozen=True)
class World:
    present: bool
    sound: str

    @property
    def target(self):
        return self.present and self.sound in ("cry", "sobbing")


def world(name, t):
    if name == "absence" and 6 <= t < 12:
        return World(False, "cry")
    if name in NEGATIVE:
        windows = {"single": (6,), "repeated": (6, 9), "interrupted": (6, 9),
                   "irregular": (6, 10), "pair": (9, 12)}
        return World(True, "whimper" if t in windows.get(name, ()) else "quiet")
    start, end, second, stop = {"probe": (4, 13, 20, 26),
                                "combined": (7, 14, 21, 27)}.get(name, (6, 15, 21, 27))
    return World(True, "cry" if start <= t < end else
                 "sobbing" if second <= t < stop else "quiet")


def session(name, seed, *, delay=0, loss=0, noise=0, lag=0, outage=0):
    if name not in SCRIPTS + ["probe", "pair"]:
        raise ValueError(name)
    truth = [world(name, t) for t in range(30)]
    frames = [[] for _ in truth]
    outage = 6 if name == "disconnect" else outage
    lag = 1 if name == "skew" else lag
    noise = {"noise": .25, "combined": .18}.get(name, noise)

    def deliver(event, at):
        if at < len(frames) and drops.random() >= loss:
            frames[at].append(event)
            if name == "duplicate":
                frames[at].append(event.copy())

    for t, latent in enumerate(truth):
        rng = Random(f"{seed}-{name}-{t}")
        drops = Random(f"loss-{seed}-{name}-{t}")

        def score(base):
            return round(min(1, max(0, base + rng.uniform(-noise, noise))), 6)

        if t >= lag and name != "no_vision":
            capture = t - lag
            seen = truth[capture].present and name != "conflict"
            if name in ("interrupted", "combined") and capture == 7:
                seen = False
            frame = vision(capture, seen)
            frame["confidence"] = score(.35 if name == "weak_vision" else rng.uniform(.55, .98))
            deliver(frame, t)

        if name == "no_audio" or (t % 3 and not (name == "irregular" and t == 10)):
            continue
        if (name == "irregular" and t == 9 or name == "gap" and 9 <= t < 21
                or name == "combined" and t in (12, 15)):
            continue
        level = rng.uniform(.18, .62)
        quality = rng.uniform(.55, .98)
        distractor = name in ("weak_audio", "combined", "probe", "noise") and t in (3, 18)
        if name in ("weak_audio", "combined", "probe", "noise"):
            quality = rng.uniform(.23, .68)
            if distractor:
                level, quality = .32, .36  # spurious evidence during quiet
        if name == "boundary":
            level, quality = .15, .5
        label = latent.sound if latent.sound != "quiet" else "cry"
        if latent.sound == "quiet" and not distractor:
            level = rng.uniform(.01, .13)
        event = audio(t, **{label: score(level)})
        event["confidence"] = score(quality)
        wait = {"delay": 2, "stale": 10, "combined": 2}.get(name, delay)
        if name == "reordered" and t in (6, 15):
            wait = 4
        deliver(event, t + wait)
    links = {6: False, 6 + outage: True} if outage else {}
    return truth, [(links.get(t), events) for t, events in enumerate(frames)]
