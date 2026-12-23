"""Historical five-class index lookup only. No annotation conversion."""
from babycare.vision.classes import canonical as v2_index

LEGACY = (0, 1, 2, 3, 4)


def canonical(index, count=5):
    if type(count) is not int or count != len(LEGACY) or v2_index(index) >= count:
        raise ValueError("invalid V1 class mapping")
    return LEGACY[index]


def legacy_status(index):
    return "supported" if v2_index(index) in LEGACY else "unsupported"
