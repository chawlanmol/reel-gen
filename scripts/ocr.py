"""Read text in a frame with Apple's Vision framework (macOS, on-device, no network).

ocr(rgb) -> [dict(text, conf, box=[x, y, w, h])], box normalised to the frame, origin top-left.
Returns [] where Vision isn't available, so callers degrade to "no text found" instead of failing.
"""
import numpy as np

try:
    import Vision, Quartz
    from Foundation import NSData
    AVAILABLE = True
except Exception:          # not a Mac, or pyobjc-framework-Vision not installed (./setup.sh installs it)
    AVAILABLE = False

def ocr(rgb, min_h=0.0, fast=False):
    if not AVAILABLE: return []
    import cv2
    ok, png = cv2.imencode(".png", cv2.cvtColor(np.ascontiguousarray(rgb), cv2.COLOR_RGB2BGR))
    if not ok: return []
    data = png.tobytes()
    src = Quartz.CGImageSourceCreateWithData(NSData.dataWithBytes_length_(data, len(data)), None)
    cg = Quartz.CGImageSourceCreateImageAtIndex(src, 0, None)
    req = Vision.VNRecognizeTextRequest.alloc().init()
    req.setRecognitionLevel_(1 if fast else 0)
    req.setUsesLanguageCorrection_(False)
    Vision.VNImageRequestHandler.alloc().initWithCGImage_options_(cg, None).performRequests_error_([req], None)
    out = []
    for o in req.results() or []:
        c = o.topCandidates_(1)
        if not c: continue
        b = o.boundingBox()
        box = [float(b.origin.x), float(1 - b.origin.y - b.size.height), float(b.size.width), float(b.size.height)]
        if box[3] < min_h: continue
        out.append(dict(text=str(c[0].string()), conf=round(float(c[0].confidence()), 2), box=[round(v, 4) for v in box]))
    return out

def letters(text):
    """Visible characters (what lights up one by one): no spaces or punctuation."""
    return [ch for ch in text if ch.isalnum()]
