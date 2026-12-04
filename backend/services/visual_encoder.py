"""SigLIP text and image encoders for chat screenshot search (ADR 0005).

The Service only encodes queries, so its model keeps the text half: the vision half is
dropped after loading. The worker and the backfill load the full model to encode frames
and release it afterwards. Both caches hold models only, never request data.
"""
import threading
from typing import List, Sequence

from config import settings

EXPECTED_DIMS = 768
TEXT_MAX_TOKENS = 64
# Fitted on the La Casa de Papel S01E09 score percentiles (compare_visual_models.py, upper tail, r = 0.88).
CLIP_SCALE_OFFSET = 0.212
CLIP_SCALE_SLOPE = 0.54

_lock = threading.Lock()
_text = None
_image = None


def siglip_search_enabled() -> bool:
    """Search uses SigLIP only when VISUAL_SEARCH_MODEL names the embedding model; any other value means CLIP."""
    return settings.VISUAL_SEARCH_MODEL == settings.VISUAL_EMBEDDING_MODEL


def on_clip_scale(siglip_scores):
    """SigLIP similarities mapped onto the CLIP score range the retrieval thresholds are tuned for."""
    return CLIP_SCALE_OFFSET + CLIP_SCALE_SLOPE * siglip_scores


def combined_scores(clip_scores, siglip_scores, siglip_weight: float):
    return (1.0 - siglip_weight) * clip_scores + siglip_weight * on_clip_scale(siglip_scores)


def zscore(scores):
    import numpy as np

    scores = np.asarray(scores, dtype=np.float32)
    std = scores.std(axis=0, keepdims=True)
    return (scores - scores.mean(axis=0, keepdims=True)) / np.where(std == 0, 1.0, std)


def weakest_part(part_scores):
    return part_scores.min(axis=1)


def weakest_part_z(part_scores):
    return zscore(part_scores).min(axis=1)


def whole_and_weakest_part_z(whole_scores, part_scores):
    return 0.5 * zscore(whole_scores) + 0.5 * weakest_part_z(part_scores)


def _siglip_classes():
    from transformers import AutoProcessor, SiglipModel

    return SiglipModel, AutoProcessor


def _unit(matrix):
    import numpy as np

    matrix = np.asarray(matrix, dtype=np.float32)
    if matrix.ndim != 2 or matrix.shape[1] != EXPECTED_DIMS:
        raise ValueError(f"expected {EXPECTED_DIMS}-dimensional vectors, got shape {matrix.shape}")
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    return matrix / np.where(norms == 0, 1.0, norms)


def _text_model():
    global _text
    if _text is None:
        with _lock:
            if _text is None:
                import gc

                import torch

                SiglipModel, AutoProcessor = _siglip_classes()
                model = SiglipModel.from_pretrained(settings.VISUAL_EMBEDDING_MODEL).eval()
                model.vision_model = torch.nn.Identity()
                gc.collect()
                _text = (model, AutoProcessor.from_pretrained(settings.VISUAL_EMBEDDING_MODEL))
    return _text


def encode_texts(texts: Sequence[str]):
    """Unit SigLIP vectors, one row per text."""
    import torch

    model, processor = _text_model()
    # SigLIP was trained on text padded to max_length; longer text is cut to its 64 positions.
    inputs = processor(
        text=list(texts), padding="max_length", truncation=True, max_length=TEXT_MAX_TOKENS, return_tensors="pt"
    )
    with torch.inference_mode():
        features = model.get_text_features(**inputs)
    return _unit(features.float().cpu().numpy())


def _image_model():
    # The global is read once into a local: a release between two reads would return None.
    global _image
    image = _image
    if image is None:
        with _lock:
            if _image is None:
                import torch

                SiglipModel, AutoProcessor = _siglip_classes()
                device = "cuda" if torch.cuda.is_available() else "cpu"
                model = SiglipModel.from_pretrained(settings.VISUAL_EMBEDDING_MODEL).to(device).eval()
                _image = (model, AutoProcessor.from_pretrained(settings.VISUAL_EMBEDDING_MODEL), device)
            image = _image
    return image


def encode_images(paths: List[str], batch_size: int = 16):
    """Unit SigLIP vectors, one row per image file, in the order given."""
    import numpy as np
    import torch
    from PIL import Image

    if not paths:
        return np.zeros((0, EXPECTED_DIMS), dtype=np.float32)
    model, processor, device = _image_model()
    chunks = []
    for start in range(0, len(paths), batch_size):
        images = []
        for path in paths[start:start + batch_size]:
            with Image.open(path) as image:
                images.append(image.convert("RGB"))
        inputs = processor(images=images, return_tensors="pt").to(device)
        with torch.inference_mode():
            chunks.append(model.get_image_features(**inputs).float().cpu().numpy())
    return _unit(np.concatenate(chunks))


def release_image_model() -> None:
    """Free the image model, and its GPU memory on the worker. Call it after encoding finishes:
    an encode still running keeps the model alive, and one started meanwhile loads it again."""
    global _image
    with _lock:
        if _image is None:
            return
        _image = None
    import gc

    import torch

    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
