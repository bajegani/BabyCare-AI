from math import dist, pi, radians
from random import Random
import unittest
from babycare.vision.geometry import vertices, from_vertices


class Geometry(unittest.TestCase):
    def test_orientation(self):
        self.assertEqual(vertices([5, 6, 8, 4, 0]), [(1, 4), (9, 4), (9, 8), (1, 8)])
        corners = vertices([0, 0, 8, 2, pi/4])
        self.assertGreater(corners[0][0], 0)
        self.assertLess(corners[0][1], 0)

    def test_roundtrip(self):
        rng = Random(87)
        angles = [-90, -89, -45, 0, 45, 89] + [rng.uniform(-90, 90) for _ in range(200)]
        for angle in angles:
            for width in (2, 99, 100):
                original = vertices([123, 242, 100, width, radians(angle)])
                rebuilt = vertices(from_vertices(original))
                for p in original:
                    self.assertLess(min(dist(p, q) for q in rebuilt), 1e-4)

    def test_invalid(self):
        for box in ([1, 2], [4, 4, 2, 1e-30, 0], [1, 2, 3, 0, 0], [1, 2, 2, 3, 0],
                    [1, 2, 3, 2, pi/2], [float("inf"), 1, 3, 2, 0]):
            with self.assertRaises(ValueError):
                vertices(box)
        for points in ([(0, 0)]*4, [(0, 0), (1, 1), (0, 1), (1, 0)],
                       [(0, 0), (3, 0), (2, 2), (0, 2)]):
            with self.assertRaises(ValueError):
                from_vertices(points)
