"""測試 OCR 文字框貼緊文字（OCR 規格第 2 節「文字框」）。"""
from ocr import detect_boxes, ink_bbox
from PIL import Image

PAD_LIMIT = 0


def pad_of(box, image):
    ink = ink_bbox(image, box)
    return max(0, min(ink.left - box.left, ink.top - box.top, box.right - ink.right, box.bottom - ink.bottom))


def test_boxes_fit_text():
    """每個文字框都要貼緊它框住的文字。"""
    image = Image.open("fixtures/page.png")
    boxes = detect_boxes(image)
    for box in boxes:
        pad = pad_of(box, image)
        assert pad <= PAD_LIMIT
