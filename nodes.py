"""Node implementations for ComfyUI-BenchCard.

Keep pure logic in plain functions so tests/ can cover it without a GPU or a running ComfyUI.
"""


def make_text(text: str) -> str:
    return text.strip()


class ProArtExampleText:
    """Placeholder node created by the ProArt Tool Lab template. Replace with the real nodes."""

    CATEGORY = "ProArt AI Lab"
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("text",)
    FUNCTION = "run"
    OUTPUT_NODE = True

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"text": ("STRING", {"default": "hello", "multiline": False})}}

    def run(self, text):
        out = make_text(text)
        return {"ui": {"text": [out]}, "result": (out,)}


NODE_CLASS_MAPPINGS = {"ProArtExampleText": ProArtExampleText}
NODE_DISPLAY_NAME_MAPPINGS = {"ProArtExampleText": "Example Text (ComfyUI-BenchCard)"}
