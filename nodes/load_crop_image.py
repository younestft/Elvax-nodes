import nodes
import torch
from comfy.utils import lanczos
from comfy_extras.nodes_post_processing import ImageScaleToTotalPixels


class LoadCropImage(nodes.LoadImage):
    @classmethod
    def INPUT_TYPES(cls):
        inputs = super().INPUT_TYPES()
        inputs["required"].update({
            "crop_x": ("INT", {"default": 0, "min": -nodes.MAX_RESOLUTION}),
            "crop_y": ("INT", {"default": 0, "min": -nodes.MAX_RESOLUTION}),
            "crop_width": ("INT", {"default": 0, "min": 0}),
            "crop_height": ("INT", {"default": 0, "min": 0}),
        })
        inputs.setdefault("optional", {}).update({
            "rotation": ("INT", {"default": 0, "min": 0, "max": 270, "step": 90}),
            "scale_image": ("BOOLEAN", {"default": False, "socketless": True}),
            "megapixels": ("FLOAT", {"default": 1.0, "min": 0.01, "max": 16.0, "step": 0.01, "socketless": True}),
            "outpaint": ("BOOLEAN", {"default": False, "socketless": True,
                                     "tooltip": "Allow the crop to extend outside the image. Added areas are white and marked in the mask."}),
        })
        return inputs

    RETURN_TYPES = ("IMAGE", "MASK")
    FUNCTION = "load_crop_image"
    CATEGORY = "Elvax/image"
    DESCRIPTION = ("Load, crop, and rotate an image quickly in one node. Optionally scale the "
                   "result to a target megapixel count using Lanczos, with its matching mask.")
    SEARCH_ALIASES = ["elvax", "load crop image", "crop image loader", "upload and crop image"]

    def load_crop_image(self, image, crop_x=0, crop_y=0, crop_width=0, crop_height=0, rotation=0, scale_image=False, megapixels=1.0, outpaint=False):
        images, mask = super().load_image(image)
        height, width = images.shape[1:3]
        mask_matches_image = mask.shape[-2:] == (height, width)
        turns = (int(rotation) // 90) % 4
        if turns:
            images = torch.rot90(images, -turns, dims=(1, 2)).contiguous()
            if mask_matches_image:
                mask = torch.rot90(mask, -turns, dims=(-2, -1)).contiguous()
            height, width = images.shape[1:3]
        if crop_width > 0 and crop_height > 0:
            if outpaint:
                left, top = int(crop_x), int(crop_y)
                right, bottom = left + int(crop_width), top + int(crop_height)
                output = images.new_ones((images.shape[0], int(crop_height), int(crop_width), images.shape[-1]))
                output_mask = mask.new_ones((images.shape[0], int(crop_height), int(crop_width)))
                x1, y1, x2, y2 = max(0, left), max(0, top), min(width, right), min(height, bottom)
                if x2 > x1 and y2 > y1:
                    output[:, y1-top:y2-top, x1-left:x2-left] = images[:, y1:y2, x1:x2]
                    output_mask[:, y1-top:y2-top, x1-left:x2-left] = mask[..., y1:y2, x1:x2] if mask_matches_image else 0
                images, mask = output, output_mask
                mask_matches_image = True
                crop_x = crop_y = 0
                height, width = images.shape[1:3]
            left = max(0, min(int(crop_x), width - 1))
            top = max(0, min(int(crop_y), height - 1))
            right = min(width, left + max(1, int(crop_width)))
            bottom = min(height, top + max(1, int(crop_height)))
            images = images[:, top:bottom, left:right, :].clone(memory_format=torch.contiguous_format)
            if mask_matches_image:
                mask = mask[..., top:bottom, left:right].clone(memory_format=torch.contiguous_format)
            height, width = images.shape[1:3]
        if not mask_matches_image:
            mask = mask.new_zeros((images.shape[0], height, width))

        if scale_image:
            images = ImageScaleToTotalPixels.execute(images, "lanczos", megapixels, 1).result[0]
            mask = lanczos(mask, images.shape[2], images.shape[1])

        return images, mask

    @classmethod
    def IS_CHANGED(cls, image, crop_x=0, crop_y=0, crop_width=0, crop_height=0, rotation=0, scale_image=False, megapixels=1.0, outpaint=False):
        return (
            super().IS_CHANGED(image),
            int(crop_x),
            int(crop_y),
            int(crop_width),
            int(crop_height),
            int(rotation),
            bool(scale_image),
            bool(outpaint),
            float(megapixels) if scale_image else None,
        )
