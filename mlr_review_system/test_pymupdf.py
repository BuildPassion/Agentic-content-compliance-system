"""Test PyMuPDF rendering."""
import sys, os
sys.path.insert(0, '.')

from tools.extraction import render_page_to_image, image_to_base64

img_path = render_page_to_image(
    './data/assets/sample_asset.pdf', 1
)
print(f"Asset image rendered: {img_path}")
print(f"Image size: {os.path.getsize(img_path)} bytes")
b64 = image_to_base64(img_path)
print(f"Base64 length: {len(b64)} chars")

from tools.reference_reader import read_reference_page_impl
result = read_reference_page_impl(
    'sample_reference.pdf',
    1,
    'weight reduction efficacy'
)
print(f"Ref page image ready: {len(result['image_base64'])} chars")
print("PyMuPDF rendering: PASSED")
