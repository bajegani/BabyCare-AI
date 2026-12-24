"""Offline judge tour. These artificial shapes have no anatomical meaning."""
from babycare.vision.classes import NAMES


def illustrate(event, tick):
    if event["source"]["module"] != "vision" or event["status"] != "ok":
        return
    payload = event["payload"]
    if 0 <= tick < 6:
        # Use a non-reference size so unrelated synthetic pose stays off this grid.
        payload["image_size"] = [1280, 960]
        payload["detections"] = [
            dict(class_id=i, class_name=name, confidence=round(.96 - .04*i, 2),
                 obb=[160 + 320*(i % 4), 262 + 434*(i // 4), 198, 104, (i-3)*.26])
            for i, name in enumerate(NAMES)
        ]
    elif 30 <= tick < 36:
        payload["detections"][0]["confidence"] = .24
