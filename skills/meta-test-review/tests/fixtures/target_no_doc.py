from ocr import detect_boxes


def test_boxes():
    assert detect_boxes("page.png")
