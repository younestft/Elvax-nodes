import math

import torch

import comfy.latent_formats
import comfy.model_management
import nodes
from comfy_api.latest import io
from comfy_extras.nodes_minimax_h3 import MiniMaxH3ReferenceToVideo
from comfy_extras.nodes_resolution import ASPECT_RATIOS, AspectRatio, ResolutionSelector


def image_edit_size(aspect_ratio, megapixels, width, height):
    if aspect_ratio == "Custom":
        return max(32, round(width / 32) * 32), max(32, round(height / 32) * 32)
    if aspect_ratio == "Locked Ratio":
        scale = math.sqrt(megapixels * 1048576 / (width * height))
        return max(32, round(width * scale / 32) * 32), max(32, round(height * scale / 32) * 32)
    width, height = ResolutionSelector.execute(aspect_ratio, megapixels, 32).result
    return max(32, width), max(32, height)


class MiniMaxH3ImageEdit(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return io.Schema(
            node_id="ElvaxMiniMaxH3ImageEdit",
            display_name="MiniMax H3 Image Edit",
            category="conditioning/minimax",
            search_aliases=["elvax", "minimax image edit", "h3 image"],
            description="Edit an image with MiniMax H3 using a prompt and image references. Refer to images as <Picture 1>, <Picture 2>, etc. Produces conditioning and a single-frame latent for sampling and VAE decoding.",
            inputs=[
                io.Clip.Input("clip"),
                io.Vae.Input("vae", optional=True,
                             tooltip="H3 VAE for reference images. Without it, references only condition the text encoder."),
                io.Autogrow.Input("ref_images", display_name="reference images", optional=True,
                    template=io.Autogrow.TemplatePrefix(
                        input=io.Image.Input("ref_image", tooltip="Reference image. Use <Picture 1>, <Picture 2>, etc. in the prompt."),
                        prefix="ref_image_", min=0, max=9)),
                io.String.Input("prompt", multiline=True, dynamic_prompts=True),
                io.Combo.Input("aspect_ratio", options=["Custom", "Locked Ratio", *ASPECT_RATIOS], default=AspectRatio.SQUARE,
                               extra_dict={"elvax_aspect_ratios": dict(ASPECT_RATIOS)},
                               tooltip="Custom uses width and height directly. Locked Ratio uses their ratio with the selected megapixels."),
                io.Float.Input("megapixels", default=1.0, min=0.1, max=99.9, step=0.1, lazy=True,
                               tooltip="Target image size for aspect ratio presets. Ignored in Custom mode."),
                io.Int.Input("width", default=1024, min=32, max=nodes.MAX_RESOLUTION, step=32, lazy=True,
                             tooltip="Image width in Custom mode, or ratio width in Locked Ratio mode."),
                io.Int.Input("height", default=1024, min=32, max=nodes.MAX_RESOLUTION, step=32, lazy=True,
                             tooltip="Image height in Custom mode, or ratio height in Locked Ratio mode."),
            ],
            outputs=[io.Conditioning.Output("positive"), io.Latent.Output("latent"),
                     io.Int.Output("width"), io.Int.Output("height"), io.Float.Output("megapixels")],
        )

    @classmethod
    def check_lazy_status(cls, aspect_ratio, megapixels=None, width=None, height=None, **kwargs):
        sizes = {"width": width, "height": height} if aspect_ratio == "Custom" else {"megapixels": megapixels}
        if aspect_ratio == "Locked Ratio":
            sizes.update(width=width, height=height)
        return [name for name, value in sizes.items() if value is None]

    @classmethod
    def execute(cls, clip, prompt, aspect_ratio, megapixels, width, height, vae=None, ref_images=None):
        width, height = image_edit_size(aspect_ratio, megapixels, width, height)
        positive, _ = MiniMaxH3ReferenceToVideo.execute(
            clip=clip, vae=vae, prompt=prompt, width=width, height=height,
            length=1, ref_image_size="max", ref_images=ref_images,
        ).result
        # The video helper rounds length=1 to five frames; use the model's single-frame latent format instead.
        video = torch.zeros((1, 24, 1, height // 16, width // 16),
                            device=comfy.model_management.intermediate_device(),
                            dtype=comfy.model_management.intermediate_dtype())
        latent = {"samples": comfy.latent_formats.MiniMaxH3AV().fix_empty_latent(video)}
        return io.NodeOutput(positive, latent, width, height, width * height / 1048576,
                             ui={"resolution": [width, height]})
