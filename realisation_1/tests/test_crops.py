from __future__ import annotations

import unittest

from PIL import Image

from src.image_ops.crops import (
    crop_image,
    flip_masked_patch_horizontally,
    mirrored_horizontal_box,
    paste_crop_with_mask,
    square_crop_around,
)


class CropTests(unittest.TestCase):
    def test_square_crop_stays_inside_image(self) -> None:
        region = square_crop_around((90, 20, 100, 40), image_size=(100, 80), padding=20)

        self.assertEqual(region.size[0], region.size[1])
        self.assertGreaterEqual(region.box[0], 0)
        self.assertGreaterEqual(region.box[1], 0)
        self.assertLessEqual(region.box[2], 100)
        self.assertLessEqual(region.box[3], 80)

    def test_mirrored_horizontal_box(self) -> None:
        self.assertEqual(mirrored_horizontal_box((70, 10, 90, 30), 100), (10, 10, 30, 30))

    def test_paste_crop_with_mask_changes_only_masked_crop_pixels(self) -> None:
        base = Image.new("RGBA", (10, 10), (0, 0, 0, 255))
        region = square_crop_around((4, 4, 6, 6), image_size=(10, 10), padding=0)
        edited = Image.new("RGBA", region.size, (255, 0, 0, 255))
        mask = Image.new("L", region.size, 0)
        mask.putpixel((0, 0), 255)

        result = paste_crop_with_mask(
            base=base,
            edited_crop=edited,
            crop_region=region,
            crop_mask=mask,
        )

        self.assertEqual(result.getpixel(region.box[:2]), (255, 0, 0, 255))
        self.assertEqual(result.getpixel((0, 0)), (0, 0, 0, 255))
        self.assertEqual(crop_image(result, region).size, region.size)

    def test_flip_masked_patch_horizontally_flips_only_mask_bbox(self) -> None:
        image = Image.new("RGBA", (4, 2), (0, 0, 0, 255))
        image.putpixel((1, 0), (10, 0, 0, 255))
        image.putpixel((2, 0), (20, 0, 0, 255))
        mask = Image.new("L", (4, 2), 0)
        mask.putpixel((1, 0), 255)
        mask.putpixel((2, 0), 255)

        result = flip_masked_patch_horizontally(image, mask)

        self.assertEqual(result.getpixel((1, 0)), (20, 0, 0, 255))
        self.assertEqual(result.getpixel((2, 0)), (10, 0, 0, 255))
        self.assertEqual(result.getpixel((0, 0)), (0, 0, 0, 255))


if __name__ == "__main__":
    unittest.main()
