"""Original image pixels. Clockwise vertices, positive angles point upwards."""
from math import atan2, cos, dist, isfinite, pi, sin


def numbers(values, size):
    if not isinstance(values, (tuple, list)) or len(values) != size or any(
        type(x) not in (float, int) or abs(x) > 1e9 or not isfinite(x) for x in values
    ):
        raise ValueError("invalid coordinates")


def vertices(box):
    numbers(box, 5)
    x, y, length, width, angle = box
    if not (length >= width > 0 and -pi/2 <= angle < pi/2):
        raise ValueError("invalid oriented rectangle")
    c, s = cos(angle), sin(angle)
    points = [(x + a*c + b*s, y - a*s + b*c)
              for a, b in ((-length/2, -width/2), (length/2, -width/2),
                           (length/2, width/2), (-length/2, width/2))]
    # Positive side lengths can still collapse after floating-point translation.
    if len(set(points)) != 4 or length * width == 0:
        raise ValueError("degenerate rectangle")
    first = min(range(4), key=lambda i: points[i][::-1])
    return points[first:] + points[:first]


def from_vertices(points):
    if not isinstance(points, (list, tuple)) or len(points) != 4:
        raise ValueError("four corners required")
    for point in points:
        numbers(point, 2)
    a, b, c, d = points
    length, width = dist(a, b), dist(b, c)
    if width > length:
        a, b = b, c
        length, width = width, length
    angle = (atan2(a[1]-b[1], b[0]-a[0]) + pi/2) % pi - pi/2
    box = [sum(axis)/4 for axis in zip(*points)] + [length, width, angle]
    expected = vertices(box)
    # Allow cyclic shifts for horizontal edges affected by rounding.
    if not any(all(dist(points[i], expected[(i+j) % 4]) < 1e-6 for i in range(4))
               for j in range(4)):
        raise ValueError("expected clockwise rectangle")
    return box
