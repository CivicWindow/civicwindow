"""The classifier: loads a local checkpoint and gives each topic's probability.

Offline only: the checkpoint loads with ``local_files_only=True`` and
``trust_remote_code=False``. The tokenizer call and the sigmoid are those of
``ml/training/train.py`` at f2d6d259, so the validation and the held-out probabilities
are made one way. torch and transformers are imported inside the function only.
"""

import contextlib
import os


def _autocast(torch, fp16: bool):
    if fp16:
        return torch.autocast(device_type="cuda", dtype=torch.float16)
    return contextlib.nullcontext()


def predict(folder: str, texts: list[str], settings: dict) -> list[list[float]]:
    """Return one probability per topic for each text, in the checkpoint's order.

    ``settings`` holds ``precision``, ``max_length``, ``batch_size`` and ``device``.
    """
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    device = torch.device(settings["device"])
    tokenizer = AutoTokenizer.from_pretrained(
        folder, local_files_only=True, trust_remote_code=False
    )
    model = AutoModelForSequenceClassification.from_pretrained(
        folder, local_files_only=True, trust_remote_code=False
    )
    model.to(device)
    model.eval()
    fp16 = settings["precision"] == "fp16" and device.type == "cuda"
    size = settings["batch_size"]
    probs: list[list[float]] = []
    with torch.no_grad():
        for start in range(0, len(texts), size):
            inputs = tokenizer(
                texts[start : start + size],
                padding="max_length",
                truncation=True,
                max_length=settings["max_length"],
                return_tensors="pt",
            )
            inputs = {key: value.to(device) for key, value in inputs.items()}
            with _autocast(torch, fp16):
                logits = model(**inputs).logits
            probs.extend(torch.sigmoid(logits.float()).cpu().tolist())
    return probs
