import os

# Must be set before cv2 is imported: makes cv2.imdecode refuse decompression bombs.
MAX_IMAGE_PIXELS = 40_000_000
os.environ.setdefault("OPENCV_IO_MAX_IMAGE_PIXELS", str(MAX_IMAGE_PIXELS))
