"""Convert two candidate models to ONNX and LiteRT and check their outputs.

Run with no arguments to convert both models. Run with "--smoke" to run only the
four smoke checks, which write no file. Run with "--preflight" to convert small
test modules, single layers and both models in a temporary folder, with each
probe's expected outcome stated first; "--preflight probes" runs every probe but
the whole EmbeddingGemma 2 conversion, and "--preflight whole" runs that alone.
Add "--log NAME" to any of these to copy the printed output to
checkpoints/L110/run_logs/NAME. README.md in this folder gives the commands.

The full run scores each comparison against the model bounds and the fix's
counts, prints a G-4 result line last, and exits with 1 if any scored row
fails.

The script reads only checkpoints/L110/source/ and writes only
checkpoints/L110/converted/, or checkpoints/L110/NAME with "--out NAME" (the
preflight writes only a temporary folder that it removes), both under ml/, and
with "--log" one new file in
checkpoints/L110/run_logs/. It loads from local folders only and never downloads.
It prints paths relative to ml/.
"""

import argparse
import contextlib
import copy
import functools
import hashlib
import importlib.metadata
import inspect
import json
import math
import os
import platform
import re
import sys
import tempfile
import time
import warnings
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

ML_DIR = Path(__file__).resolve().parent.parent
SOURCE_DIR = ML_DIR / "checkpoints" / "L110" / "source"
CONVERTED_DIR = ML_DIR / "checkpoints" / "L110" / "converted"
RUN_LOG_DIR = ML_DIR / "checkpoints" / "L110" / "run_logs"

# "--log NAME": a plain file name; log lines longer than the limit are wrapped.
LOG_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,79}")
LOG_LINE_LIMIT = 1000

MODERNBERT = "ModernBERT-base"
GEMMA = "embeddinggemma-2"

REQUIRED_FILES = {
    MODERNBERT: (
        "config.json",
        "model.safetensors",
        "special_tokens_map.json",
        "tokenizer.json",
        "tokenizer_config.json",
    ),
    GEMMA: (
        "1_Pooling/config.json",
        "config.json",
        "config_sentence_transformers.json",
        "model.safetensors",
        "modules.json",
        "sentence_bert_config.json",
        "tokenizer.json",
        "tokenizer.model",
        "tokenizer_config.json",
    ),
}

# Both formats take inputs of this one fixed length, padded on the right.
SEQUENCE_LENGTH = 64

# Smoke check on the EmbeddingGemma 2 sentence embedding.
SMOKE_VECTOR_LENGTH = 768
SMOKE_NORM_TOLERANCE = 0.001
SMOKE_TEXT = "A made-up sentence about a sample meeting agenda."

# Written for this check only. They are not real records.
SAMPLE_SENTENCES = (
    "Approval of the minutes from the previous regular meeting.",
    "Public hearing on a proposed change to sample zoning rules for small shops.",
    "Staff report on road repair work planned for next spring.",
    "Vote to accept a grant for new play equipment in an example park.",
    "Discussion of a draft budget for library opening hours.",
)

# The constants of ExactGeluA1. They are the ones in the module that JAX built for
# ModernBERT's exact GELU, as the G-4 (7b) failure output printed it
# (module name jit_lower_wrapper).
GELU_SQRT_HALF = 0.707106769
GELU_CLAMP = 10.5
GELU_SPLIT = 49152.0
GELU_POLY_FIRST = -29.7377338
GELU_POLY_REST = (
    71.7574615,
    -61.3700523,
    17.3069077,
    -0.709048152,
    3.21784306,
    1.94741154,
    1.12936091,
    0.564175904,
)
GELU_EXP_QUADRATIC = 0.166673735
GELU_EXP_LINEAR = 0.50005281

# T-1, EmbeddingGemma 2's tanh GELU from basic operations (T-013c 3.1).
GELU_TANH_C = 0.7978845608028654
GELU_TANH_K = 0.044715

# The preflight: bounds and sizes (T-011 section 5).
PROBE_ATOL = 1e-5
PROBE_RTOL = 1e-5
TIGHT_ATOL = 1e-6
TIGHT_RTOL = 1e-6
LAYER_COSINE = 0.99999
LAYER_MAX_ABS = 1e-4  # times max|reference|
MODEL_COSINE = 0.9999
MODEL_MAX_ABS = 1e-4  # on L2-normalized vectors
VECTOR_LENGTH = 768  # both models' vector length (Gemma: run B; ModernBERT: config)
RELATIVE_FLOOR = 1e-3
GRID_POINTS = 1_000_001
MLP_WIDTH = 1152
# P-4's float64 reference, 0.5 x erfc(-x / sqrt(2)), uses this exact 1 / sqrt(2).
EXACT_SQRT_HALF = math.sqrt(0.5)

# Fix (a), T-1 in every tanh-GELU slot, and fix (b), B-CAT, for EmbeddingGemma 2.
GEMMA_T1_SLOTS = 48  # measured in the step-2 run
CAT_KV_HEADS = 1
WIDE_HEAD_DIM = 512
# One forward of Gemma's text model: repeat_kv calls, total / on one KV head, and
# eager attention calls, total / at head_dim 512 (measured in the step-2 run).
GEMMA_REPEAT_CALLS = (48, 8)
GEMMA_EAGER_CALLS = (24, 4)
NOT_PASSED = "not passed"

# P-T1 (T-013c 3.2): Gemma's range times 1.25, at least [-12.5, 12.5].
T1_GRID_HALF = 12.5
T1_WIDTH = 2048
REL_HIGH = 1e-5
T1_TAIL_RULE = "for x < 0 with |x| >= 2 only E_a <= E_t + u, u at the largest |G64|"
# P-T1R: T-1 against torch's own tanh GELU, both in float64; rounding gives ~1e-15.
T1_REFERENCE_BOUND = 1e-12

# The P-11 table (T-013c:122-133): the outcome each hypothesis allows, per probe.
P11_HYPOTHESES = ("H-11b", "H-11r", "H-11c", "H-11d")
P11_TABLE = {
    "P-11 (2, 256)": ("pass", "pass", "pass", "pass"),
    "P-11 (1, 512)": ("fail", "fail", "fail", "fail"),
    "P-11a": ("fail", "fail", "pass", "pass"),
    "P-11h": ("pass", "fail", "pass", "pass"),
    "P-11b": ("pass", "pass", "fail", "pass"),
    "P-11c": ("pass", "pass", "fail", "pass"),
    "P-11f": ("pass", "pass", "fail", "pass"),
    "P-11d": ("pass", "pass", "fail", "any"),
    "P-11e": ("any", "any", "fail", "any"),
    "P-11g": ("fail", "fail", "fail", "fail"),
}
# The P-11 runs: id, heads, KV heads, head_dim, repeat method, input scale.
P11_RUNS = (
    ("P-11 (2, 256)", 4, 2, 256, "expand", 3.0),
    ("P-11 (1, 512)", 4, 1, 512, "expand", 3.0),
    ("P-11a", 4, 1, 256, "expand", 3.0),
    ("P-11h", 8, 2, 256, "expand", 3.0),
    ("P-11b", 4, 2, 512, "expand", 3.0),
    ("P-11c", 4, 4, 512, "none", 3.0),
    ("P-11d", 4, 1, 512, "cat", 3.0),
    ("P-11e", 4, 1, 512, "repeat_interleave", 3.0),
    ("P-11g", 4, 1, 512, "expand", 1.0),
)
P11_EXPECT = "measured at the layer bounds; judged by P-11V"

# The preflight's parts: "whole" is P-G3 alone, "probes" every other probe.
PREFLIGHT_PARTS = {
    "all": ("probes", "whole"),
    "probes": ("probes",),
    "whole": ("whole",),
}
# Unscored rows whose failure is reported, not held (P-T0: R-2, A-029 C-2).
REPORT_ONLY = frozenset({"P-T0"})
# P-SELF must return exactly this many rows; a dropped row is a failure.
SELF_CHECK_ROWS = 6

REPORTED_PACKAGES = (
    "ai-edge-litert",
    "jax",
    "jaxlib",
    "litert-torch",
    "onnx",
    "onnxruntime",
    "onnxscript",
    "safetensors",
    "sentence-transformers",
    "tokenizers",
    "torch",
    "torchao",
    "transformers",
)


def relative_name(path):
    """Return a path as a name relative to the ml folder."""
    return path.relative_to(ML_DIR).as_posix()


def remove_machine_paths(text):
    """Return text with the ml folder and any other absolute path replaced."""
    for form in (str(ML_DIR), ML_DIR.as_posix()):
        text = text.replace(form, "ml")
    text = re.sub(r"\\\\[^\s'\"]+", "<path>", text)
    text = re.sub(r"\b[A-Za-z]:[\\/][^\s'\"]*", "<path>", text)
    return re.sub(r"(?<![\w.<>/:])/(?:[^/\s'\"]+/)+[^\s'\"]*", "<path>", text)


def show_warning(message, category, *_args, **_kwargs):
    """Print a library warning without its file location or any machine path."""
    text = remove_machine_paths(str(message))
    print(f"warning ({category.__name__}): {text}", file=sys.stderr)


def describe_error(error):
    """Return one line for an error, with no machine path."""
    return f"{type(error).__name__}: {remove_machine_paths(str(error))}"


def set_offline():
    """Switch the libraries to offline use. Call this before importing them.

    Progress bars are switched off too, so that the run log holds whole lines:
    HF_HUB_DISABLE_PROGRESS_BARS for huggingface_hub and TQDM_DISABLE for tqdm.
    """
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
    os.environ["TQDM_DISABLE"] = "1"


def sha256_of(path):
    """Return the SHA-256 of a file as hexadecimal text."""
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def describe_file(path):
    """Return a file's relative name, size and SHA-256 as one line."""
    megabytes = path.stat().st_size / 1_000_000
    return f"{relative_name(path)}: {megabytes:.3f} MB, sha256 {sha256_of(path)}"


def source_folder(model_name):
    """Return a model's source folder after checking that its files exist."""
    folder = SOURCE_DIR / model_name
    for name in REQUIRED_FILES[model_name]:
        path = folder / name
        if not path.is_file():
            raise FileNotFoundError(f"missing source file: {relative_name(path)}")
    return folder


def check_output_folder_is_fresh(out):
    """Stop if the output folder already holds anything."""
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(
            f"{relative_name(out)} is not empty; move its files out first"
        )


def output_folder(name):
    """Return checkpoints/L110/<name> for one plain folder name, or raise.

    The name must match LOG_NAME: no separator, no drive, no leading "." or "-",
    so "..", "../x", "a/b" and absolute paths are refused before any path is made.
    """
    if not LOG_NAME.fullmatch(name):
        raise ValueError(f"--out takes a plain folder name, not {name!r}")
    return CONVERTED_DIR.parent / name


def is_tower_key(name):
    """Return True if a weight name belongs to the unused image or audio parts."""
    return any("vision" in part or "audio" in part for part in str(name).split("."))


def entry_name(entry):
    """Return the weight name from a loading-report entry."""
    if isinstance(entry, (tuple, list)) and entry:
        return str(entry[0])
    return str(entry)


def check_loading_info(info):
    """Print the loading report and raise if a text weight is missing or wrong.

    Missing and mismatched weights count only outside the image and audio parts,
    which this load switches off. Unexpected weights are counted, not failed.
    """
    missing = [str(name) for name in info.get("missing_keys", [])]
    mismatched = [entry_name(entry) for entry in info.get("mismatched_keys", [])]
    unexpected = [str(name) for name in info.get("unexpected_keys", [])]
    messages = [str(text) for text in info.get("error_msgs", [])]

    bad_missing = [name for name in missing if not is_tower_key(name)]
    bad_mismatched = [name for name in mismatched if not is_tower_key(name)]
    unexpected_tower = [name for name in unexpected if is_tower_key(name)]
    unexpected_other = [name for name in unexpected if not is_tower_key(name)]

    print(
        f"loading report, {GEMMA}: missing {len(bad_missing)}, "
        f"mismatched {len(bad_mismatched)}, unexpected {len(unexpected)} "
        f"(tower {len(unexpected_tower)}, other {len(unexpected_other)}), "
        f"error messages {len(messages)}"
    )
    print(
        "  image and audio parts: "
        f"missing {len(missing) - len(bad_missing)}, "
        f"mismatched {len(mismatched) - len(bad_mismatched)}"
    )
    if unexpected_other:
        print(f"  other unexpected weights: {', '.join(unexpected_other)}")
    for text in messages:
        print(f"  error message: {remove_machine_paths(text)}")
    if bad_missing or bad_mismatched:
        raise ValueError(
            f"{GEMMA} did not load fully: missing {', '.join(bad_missing) or 'none'}; "
            f"mismatched {', '.join(bad_mismatched) or 'none'}"
        )


def load_gemma():
    """Load EmbeddingGemma 2's text side from the local folder, in float32.

    The tokenizer and the text model come from transformers. No processor is
    built, so no image, audio or video library is needed.
    """
    import torch
    from transformers import AutoConfig, AutoModel, AutoTokenizer

    folder = source_folder(GEMMA)
    settings = json.loads(
        (folder / "config_sentence_transformers.json").read_text(encoding="utf-8")
    )
    tokenizer = AutoTokenizer.from_pretrained(str(folder), local_files_only=True)
    config = AutoConfig.from_pretrained(
        str(folder),
        local_files_only=True,
        vision_config=None,
        audio_config=None,
    )
    model, info = AutoModel.from_pretrained(
        str(folder),
        config=config,
        local_files_only=True,
        use_safetensors=True,
        dtype=torch.float32,
        output_loading_info=True,
    )
    check_loading_info(info)

    class GemmaTextEncoder(torch.nn.Module):
        """The text encoder: mean pooling over the mask, then L2 normalization."""

        def __init__(self):
            """Keep the tokenizer, the text model and the prompts table."""
            super().__init__()
            self.tokenizer = tokenizer
            self.model = model
            self.prompts = settings.get("prompts", {})
            self.default_prompt_name = settings.get("default_prompt_name")

        def tokenize(self, texts):
            """Return the tokenizer's tensors for a list of texts."""
            encoded = self.tokenizer(list(texts), return_tensors="pt", padding=True)
            return dict(encoded)

        def forward(self, features):
            """Return the normalized, mean-pooled embedding of tokenized text."""
            attention_mask = features["attention_mask"]
            hidden = self.model(
                input_ids=features["input_ids"], attention_mask=attention_mask
            ).last_hidden_state
            weights = attention_mask.unsqueeze(-1).to(hidden.dtype)
            total = (hidden * weights).sum(dim=1)
            count = weights.sum(dim=1).clamp(min=1e-9)
            vector = torch.nn.functional.normalize(total / count, p=2, dim=1)
            return {"sentence_embedding": vector}

        def encode(self, sentence):
            """Return the embedding of one sentence as a flat float32 array."""
            name = self.default_prompt_name
            prompt = self.prompts.get(name, "") if name else ""
            with torch.no_grad():
                features = self.tokenize([prompt + sentence])
                vector = self.forward(features)["sentence_embedding"]
            return vector[0].numpy()

    return GemmaTextEncoder().float().eval()


def load_modernbert():
    """Load ModernBERT Base and its tokenizer from the local folder, in float32."""
    import torch
    from transformers import AutoModel, AutoTokenizer

    folder = source_folder(MODERNBERT)
    tokenizer = AutoTokenizer.from_pretrained(str(folder), local_files_only=True)
    model = AutoModel.from_pretrained(
        str(folder),
        local_files_only=True,
        use_safetensors=True,
        dtype=torch.float32,
        attn_implementation="eager",
    )
    return model.float().eval(), tokenizer


def pad_to_length(tensor, value):
    """Pad a one-row tensor on the right to the fixed sequence length."""
    import torch

    length = tensor.shape[1]
    if length > SEQUENCE_LENGTH:
        raise ValueError(
            f"a sentence has {length} tokens; the limit is {SEQUENCE_LENGTH}"
        )
    return torch.nn.functional.pad(tensor, (0, SEQUENCE_LENGTH - length), value=value)


def pad_features(features, pad_token_id):
    """Split tokenizer output into padded tensors and other values."""
    tensors = {}
    others = {}
    for name, item in features.items():
        if hasattr(item, "shape") and len(item.shape) == 2:
            fill = pad_token_id if name == "input_ids" else 0
            tensors[name] = pad_to_length(item, fill)
        else:
            others[name] = item
    for name in ("input_ids", "attention_mask"):
        if name not in tensors:
            raise ValueError(f"the tokenizer gave no {name}")
    for name, item in tensors.items():
        # Only the two inputs above go into the converted files. Any other
        # tensor is rebuilt inside the model as zeros, so it must be all zeros.
        if name not in ("input_ids", "attention_mask") and bool(item.any()):
            raise ValueError(f"unexpected non-zero tokenizer output: {name}")
    return tensors, others


def gemma_features(model, sentence):
    """Tokenize one sentence as the encoder's encode method does, then pad it."""
    prompt_name = getattr(model, "default_prompt_name", None)
    prompt = model.prompts.get(prompt_name, "") if prompt_name else ""
    tokenize = getattr(model, "preprocess", None) or model.tokenize
    return pad_features(
        dict(tokenize([prompt + sentence])), model.tokenizer.pad_token_id
    )


def modernbert_features(tokenizer, sentence):
    """Tokenize one sentence for ModernBERT, then pad it."""
    encoded = tokenizer(sentence, return_tensors="pt")
    return pad_features(dict(encoded), tokenizer.pad_token_id)


def make_gemma_module(model):
    """Wrap the text encoder, with its pooling and normalizing included."""
    import torch

    tensors, others = gemma_features(model, SAMPLE_SENTENCES[0])
    zero_names = tuple(
        name for name in tensors if name not in ("input_ids", "attention_mask")
    )

    class SentenceVector(torch.nn.Module):
        """Return the text encoder's sentence embedding."""

        def __init__(self):
            """Keep the loaded model."""
            super().__init__()
            self.model = model

        def forward(self, input_ids, attention_mask):
            """Run the encoder and return the sentence embedding."""
            features = dict(others)
            for name in zero_names:
                features[name] = torch.zeros_like(input_ids)
            features["input_ids"] = input_ids
            features["attention_mask"] = attention_mask
            return self.model(features)["sentence_embedding"]

    return SentenceVector().eval()


def make_modernbert_module(model):
    """Wrap ModernBERT so that it returns the first token's last hidden state."""
    import torch

    class FirstTokenVector(torch.nn.Module):
        """Return the last hidden state at the first token."""

        def __init__(self):
            """Keep the loaded model."""
            super().__init__()
            self.model = model

        def forward(self, input_ids, attention_mask):
            """Run the encoder and take the first token's vector."""
            output = self.model(input_ids=input_ids, attention_mask=attention_mask)
            return output.last_hidden_state[:, 0, :]

    return FirstTokenVector().eval()


def exact_gelu_a1(x, exp, clamp_max, where):
    """Return exact GELU, 0.5 * x * erfc(-x / sqrt(2)), from basic operations.

    This is the module that JAX built for exact GELU, step by step, with each
    fma(a, b, c) written as a * b + c. It uses only multiply, add, subtract,
    negate, abs, a clamp, exp, divide and where, so no erf, fma or fused op
    reaches the converter. The same steps run on tensors (torch) and on Python
    floats (the CI test), by passing exp, clamp_max and where.
    """
    z = -x * GELU_SQRT_HALF
    a = clamp_max(abs(z), GELU_CLAMP)
    h = (a + GELU_SPLIT) - GELU_SPLIT
    s = -((a - h) * (a + h))
    e1 = exp(-(h * h))
    c = s * ((GELU_EXP_QUADRATIC * s + GELU_EXP_LINEAR) * s + 1.0)
    t = 1.0 / (a + 2.0)
    p = GELU_POLY_FIRST
    for k in GELU_POLY_REST:
        p = p * t + k
    q = t * p
    e = e1 * (q + q * c)
    erfc = where(z < 0, 2.0 - e, e)
    return (0.5 * x) * erfc


def exact_gelu_a1_float(x):
    """Return exact_gelu_a1 for one Python float, using only the standard library."""

    def pick(test, first, second):
        """Return first if test holds, else second."""
        return first if test else second

    return exact_gelu_a1(x, math.exp, min, pick)


def make_exact_gelu_a1():
    """Return an ExactGeluA1 module (torch is imported here, not at the top)."""
    import torch

    def clamp_max(value, limit):
        """Clamp a tensor from above."""
        return torch.clamp(value, max=limit)

    class ExactGeluA1(torch.nn.Module):
        """Exact GELU in basic operations, with the constants JAX used."""

        def forward(self, x):
            """Return GELU(x) without erf, special functions, F.gelu or fma."""
            return exact_gelu_a1(x, torch.exp, clamp_max, torch.where)

    return ExactGeluA1()


def modernbert_layer_count():
    """Return the layer count in ModernBERT's config.json (22)."""
    text = (SOURCE_DIR / MODERNBERT / "config.json").read_text(encoding="utf-8")
    return int(json.loads(text)["num_hidden_layers"])


def find_exact_gelu(model):
    """Return the modules whose `act` is exact GELU, and every `act` class name.

    The test is behaviour: the `act` module must give exactly torch's exact GELU
    on 1,001 points. An `act` named like GELU that fails the test raises
    ValueError, so a model that is not understood is never changed.
    """
    import torch

    points = torch.linspace(-6.0, 6.0, 1001)
    wanted = torch.nn.functional.gelu(points, approximate="none")
    owners = []
    names = {}
    for owner in model.modules():
        act = getattr(owner, "act", None)
        if not isinstance(act, torch.nn.Module):
            continue
        name = type(act).__name__
        names[name] = names.get(name, 0) + 1
        try:
            with torch.no_grad():
                same = bool(torch.equal(act(points), wanted))
        except Exception:
            continue
        if same:
            owners.append(owner)
        elif "gelu" in name.lower():
            raise ValueError(f"{name} is named like GELU but is not exact GELU")
    return owners, names


def swap_exact_gelu(module, expected):
    """Replace every exact-GELU activation under module with a-1; return the count.

    The count must equal expected, or ValueError names the `act` classes found.
    """
    owners, names = find_exact_gelu(module)
    if len(owners) != expected:
        found = ", ".join(f"{name} x{count}" for name, count in sorted(names.items()))
        raise ValueError(
            f"found {len(owners)} exact-GELU activations, expected {expected}; "
            f"`act` classes: {found or 'none'}"
        )
    for owner in owners:
        owner.act = make_exact_gelu_a1()
    print(f"a-1 swap: {len(owners)} of {expected} MLP activations")
    return len(owners)


def tanh_gelu_t1(x, exp):
    """Return the tanh GELU as x / (1 + exp(-2u)), with u = c (x + k x^3) (T-1).

    It is torch's tanh GELU in exact math, written with no tanh, gelu, erf or fma
    op and with no cancellation for negative x (T-013c 3.1). In float64 it is
    also P-T1's reference. The same steps run on tensors and on Python floats.
    """
    u = GELU_TANH_C * (x + GELU_TANH_K * (x * x * x))
    return x / (1.0 + exp(-2.0 * u))


def make_tanh_gelu_t1():
    """Return a TanhGeluT1 module (torch is imported here, not at the top)."""
    import torch

    class TanhGeluT1(torch.nn.Module):
        """Torch's tanh GELU as x / (1 + exp(-2u)): no tanh, gelu or fma op."""

        def forward(self, x):
            """Return T-1 of x."""
            return tanh_gelu_t1(x, torch.exp)

    return TanhGeluT1()


def tanh_gelu_slots(module):
    """Return (parent path, attribute, child) for each tanh-GELU leaf (T-013c 3.3).

    A child is tested only if it has no children and no parameters of its own. It
    is called on a fixed grid inside try; one that raises is not an activation. It
    is a slot when its output equals torch's tanh GELU exactly, so exact GELU is
    never one.
    """
    import torch

    grid = torch.linspace(-6.0, 6.0, 1001)
    wanted = torch.nn.functional.gelu(grid, approximate="tanh")
    slots = []
    for parent_path, parent in module.named_modules():
        for attribute, child in parent.named_children():
            if list(child.children()):
                continue
            if next(child.parameters(recurse=False), None) is not None:
                continue
            try:
                with torch.no_grad():
                    output = child(grid)
            except Exception:
                continue
            if isinstance(output, torch.Tensor) and torch.equal(output, wanted):
                slots.append((parent_path, attribute, child))
    return slots


def swap_tanh_gelu(module, label):
    """Put T-1 in every tanh-GELU slot under module; print and return the slots.

    It prints "T-1 swap: n slots (label)", then one line per slot (AC-2, P-SW).
    """
    slots = tanh_gelu_slots(module)
    print(f"T-1 swap: {len(slots)} slots ({label})")
    for parent_path, attribute, child in slots:
        setattr(module.get_submodule(parent_path), attribute, make_tanh_gelu_t1())
        print(f"T-1 slot: {parent_path}.{attribute} ({type(child).__name__})")
    return slots


def make_gemma_s(encoder):
    """Return S: a copy of the text encoder with T-1 in each tanh-GELU slot (AC-1).

    The tokenizer is shared, not copied: it holds no weights. The slot count must
    be GEMMA_T1_SLOTS, or ValueError is raised.
    """
    memo = {id(encoder.tokenizer): encoder.tokenizer}
    swapped = copy.deepcopy(encoder, memo)
    slots = swap_tanh_gelu(swapped, "EmbeddingGemma 2, tanh form")
    if len(slots) != GEMMA_T1_SLOTS:
        raise ValueError(
            f"found {len(slots)} tanh-GELU slots, expected {GEMMA_T1_SLOTS}"
        )
    return swapped


def gemma_modeling():
    """Return transformers' EmbeddingGemma 2 modeling module (T-013h F-3)."""
    from transformers.models.embedding_gemma2 import modeling_embedding_gemma2

    return modeling_embedding_gemma2


def attention_configs(model):
    """Return each distinct config of model's modules, parent configs first.

    A config's text_config is collected too; the text configs come after the
    others (T-013i D-1, A-022g N-5).
    """
    found = []
    seen = set()
    text_ids = set()
    for item in model.modules():
        config = getattr(item, "config", None)
        if config is None:
            continue
        text_config = getattr(config, "text_config", None)
        for each in (config, text_config):
            if each is not None and id(each) not in seen:
                seen.add(id(each))
                found.append(each)
        if text_config is not None and text_config is not config:
            text_ids.add(id(text_config))
    parents = [each for each in found if id(each) not in text_ids]
    return parents + [each for each in found if id(each) in text_ids]


def attention_state(model, library=None):
    """Return what gemma_attention_fix changes, for a before-and-after check."""
    library = library or gemma_modeling()
    values = tuple(config._attn_implementation for config in attention_configs(model))
    return library.repeat_kv, library.eager_attention_forward, values


def same_state(before, after):
    """Return True if two attention_state results are the same objects and values."""
    return after[0] is before[0] and after[1] is before[1] and after[2] == before[2]


def new_attention_counts():
    """Return zeroed call counts and an empty softcap record for the fix."""
    return SimpleNamespace(
        repeat_total=0,
        repeat_cat=0,
        eager_total=0,
        eager_wide=0,
        softcaps=[],
    )


def attention_count_line(label, counts):
    """Return one line of the fix's call counts: total / on one KV head or 512."""
    return (
        f"     counts, {label}: repeat_kv {counts.repeat_total} / "
        f"{counts.repeat_cat}, eager_attention_forward {counts.eager_total} / "
        f"{counts.eager_wide}"
    )


def counts_are(counts, factor):
    """Return True if the counts are factor forwards of Gemma's text model."""
    repeat = (counts.repeat_total, counts.repeat_cat)
    eager = (counts.eager_total, counts.eager_wide)
    one_repeat = tuple(factor * number for number in GEMMA_REPEAT_CALLS)
    one_eager = tuple(factor * number for number in GEMMA_EAGER_CALLS)
    return repeat == one_repeat and eager == one_eager


@contextlib.contextmanager
def gemma_attention_fix(model, counts, library=None):
    """Run Gemma's attention on the eager path with B-CAT, then restore it (AC-5).

    Every config of model's modules, and each one's text config, is set to eager,
    parent configs first, and the library's repeat_kv and eager_attention_forward
    are replaced by counting wrappers. repeat_kv repeats a single KV head with
    torch.cat (B-CAT, fix (b)); every other call goes to the library function
    (T-013h 5.2, A-022g N-2). Everything is put back in finally. library is
    transformers' modeling module unless a check passes a stand-in.
    """
    import torch

    library = library or gemma_modeling()
    orig_repeat = library.repeat_kv
    orig_eager = library.eager_attention_forward
    signature = inspect.signature(orig_eager)
    configs = attention_configs(model)
    saved = [(config, config._attn_implementation) for config in configs]

    def repeat_kv(hidden_states, n_rep):
        """Count the call; repeat a single KV head with torch.cat (B-CAT)."""
        counts.repeat_total += 1
        if hidden_states.shape[1] != CAT_KV_HEADS:
            return orig_repeat(hidden_states, n_rep)
        counts.repeat_cat += 1
        return torch.cat([hidden_states] * n_rep, dim=1)

    def eager_attention_forward(*args, **kwargs):
        """Count the call, its head size and its softcap; run the library's."""
        counts.eager_total += 1
        bound = signature.bind(*args, **kwargs)
        counts.softcaps.append(bound.arguments.get("softcap", NOT_PASSED))
        if bound.arguments["query"].shape[-1] == WIDE_HEAD_DIM:
            counts.eager_wide += 1
        return orig_eager(*args, **kwargs)

    try:
        for config, _value in saved:
            config._attn_implementation = "eager"
        library.repeat_kv = repeat_kv
        library.eager_attention_forward = eager_attention_forward
        yield counts
    finally:
        library.repeat_kv = orig_repeat
        library.eager_attention_forward = orig_eager
        for config, value in saved:
            config._attn_implementation = value


def activation_ranges(children, run):
    """Return [min, max] of each child's input over run(); no hook outlives it.

    The hooks are registered inside try and removed in finally (finding 5).
    """
    import torch

    spans = [[math.inf, -math.inf] for _ in children]

    def watch(number):
        """Return a hook that records one child's input range."""

        def hook(_module, args):
            """Record the range of the input."""
            spans[number][0] = min(spans[number][0], float(args[0].min()))
            spans[number][1] = max(spans[number][1], float(args[0].max()))

        return hook

    handles = []
    try:
        for number, child in enumerate(children):
            handles.append(child.register_forward_pre_hook(watch(number)))
        with torch.no_grad():
            run()
    finally:
        for handle in handles:
            handle.remove()
    return spans


def example_inputs(tensors):
    """Return the two model inputs in their fixed order."""
    return (tensors["input_ids"], tensors["attention_mask"])


def export_onnx(module, inputs, folder):
    """Export a module to ONNX with torch.onnx and return the model file."""
    import torch

    folder.mkdir(parents=True)
    path = folder / "model.onnx"
    with torch.no_grad():
        torch.onnx.export(
            module,
            inputs,
            str(path),
            input_names=["input_ids", "attention_mask"],
            output_names=["vector"],
            dynamo=True,
        )
    return path


def export_litert(module, inputs, folder):
    """Convert a module to LiteRT with litert-torch and return the model file."""
    import litert_torch
    import torch

    folder.mkdir(parents=True)
    path = folder / "model.tflite"
    with torch.no_grad():
        converted = litert_torch.convert(module, inputs)
    converted.export(str(path))
    return path


def open_onnx(path):
    """Return a function that runs an ONNX file on a pair of input tensors."""
    import onnxruntime

    session = onnxruntime.InferenceSession(
        str(path), providers=["CPUExecutionProvider"]
    )

    def run(inputs):
        """Run the session and return the output as a flat array."""
        arrays = {
            "input_ids": inputs[0].numpy(),
            "attention_mask": inputs[1].numpy(),
        }
        feed = {item.name: arrays[item.name] for item in session.get_inputs()}
        return session.run(["vector"], feed)[0].reshape(-1)

    return run


def open_litert_named(path, names, show=False):
    """Return a function that runs a LiteRT file on tensors given in `names` order.

    The file's inputs are matched by name, never by position in a sorted list: a
    swap of two inputs would not raise. In the second form, args_0, args_1 and so
    on are taken to follow the order of the exported module's arguments.
    """
    from ai_edge_litert.interpreter import Interpreter

    runner = Interpreter(model_path=str(path)).get_signature_runner()
    details = runner.get_input_details()
    positional = tuple(f"args_{number}" for number in range(len(names)))
    for accepted in (tuple(names), positional):
        if set(details) == set(accepted):
            mapping = dict(zip(accepted, names))
            break
    else:
        found = ", ".join(sorted(details)) or "none"
        raise ValueError(f"unexpected LiteRT input names: {found}")
    if show:
        pairs = ", ".join(f"{name} <- {source}" for name, source in mapping.items())
        print(f"LiteRT input mapping, {relative_name(path)}: {pairs}")
    place = {name: number for number, name in enumerate(names)}

    def run(*arrays):
        """Run the signature on tensors in `names` order; return the one output."""
        feed = {
            name: arrays[place[source]].numpy().astype(details[name]["dtype"])
            for name, source in mapping.items()
        }
        outputs = runner(**feed)
        if len(outputs) != 1:
            raise ValueError(f"the LiteRT file has {len(outputs)} outputs, not 1")
        return next(iter(outputs.values()))

    return run


def open_litert(path):
    """Return a function that runs a LiteRT file on a pair of input tensors."""
    run_named = open_litert_named(path, ("input_ids", "attention_mask"), show=True)

    def run(inputs):
        """Run the signature and return the output as a flat array."""
        return run_named(*inputs).reshape(-1)

    return run


def cosine(first, second):
    """Return the cosine similarity of two vectors."""
    import numpy

    scale = float(numpy.linalg.norm(first) * numpy.linalg.norm(second))
    if scale == 0.0:
        raise ValueError("cannot compare a zero vector")
    return float(numpy.dot(first, second)) / scale


def first_values(vector):
    """Return the first five values of a vector as text."""
    return ", ".join(f"{float(item):.6f}" for item in vector[:5])


def check_vector(vector, label):
    """Stop if an output is empty or holds a value that is not finite."""
    import numpy

    if vector.size == 0 or not numpy.isfinite(vector).all():
        raise ValueError(f"{label} gave an empty or non-finite output")


def compare_line(label, measured, reference):
    """Print the cosine and the max-abs of two vectors; no threshold is applied.

    The max-abs is taken after scaling both vectors to length 1. The raw max-abs
    over the reference's largest value is printed beside it.
    """
    import numpy

    unit_measured = measured / numpy.linalg.norm(measured)
    unit_reference = reference / numpy.linalg.norm(reference)
    worst = float(numpy.abs(unit_measured - unit_reference).max())
    raw = float(numpy.abs(measured - reference).max() / numpy.abs(reference).max())
    print(
        f"  cosine, {label}: {cosine(measured, reference):.6f}, max-abs {worst:.2e} "
        f"(raw max-abs over max|reference| {raw:.2e})"
    )
    return cosine(measured, reference), worst


def scored_line(results, label, measured, reference):
    """Print a comparison, score it against the model bounds, and record it.

    A row passes when the cosine is at least MODEL_COSINE and the max-abs, taken
    on vectors scaled to length 1, is at most MODEL_MAX_ABS (G-4, A-029b N-1).
    """
    cos, worst = compare_line(label, measured, reference)
    ok = cos >= MODEL_COSINE and worst <= MODEL_MAX_ABS
    results.append((label, ok))
    if not ok:
        print(
            f"  BOUNDS FAILED, {label}: needs cosine >= {MODEL_COSINE} "
            f"and max-abs <= {MODEL_MAX_ABS:.0e}"
        )
    return ok


def gemma_counts_ok(counts, samples):
    """Return (ok, forwards): the fix ran for the export and for every sample.

    The counts must be a whole number of Gemma forwards, at least one for the
    export and one for each sample's conversion reference.
    """
    forwards = counts.eager_total // GEMMA_EAGER_CALLS[0]
    ok = forwards >= samples + 1 and counts_are(counts, forwards)
    return ok, forwards


def g4_result(results):
    """Return (exit code, lines) for G-4's scored rows; the result line is last."""
    failed = [label for label, ok in results if not ok]
    passed = len(results) - len(failed)
    lines = []
    if failed:
        lines.append("FAILED: " + "; ".join(failed))
    lines.append(
        f"G-4 result: {passed} PASS, {len(failed)} FAIL (of {len(results)} scored)"
    )
    code = 1 if failed or not results else 0
    return code, lines


def convert_one(
    model_name,
    onnx_module,
    litert_module,
    features_for,
    reference_for,
    conversion_reference_for,
    swap_label="a-1",
    litert_context=contextlib.nullcontext,
    *,
    results,
    out,
):
    """Convert one model to both formats, run the samples and print the results.

    The ONNX file and the source reference come from the unchanged module (U).
    The LiteRT file and the conversion reference come from litert_module (S).
    litert_context() is entered around the LiteRT export only. The files go to
    out/<model_name>/, and each scored comparison is appended to results as
    (label, ok).
    """
    import torch

    swapped = litert_module is not onnx_module
    unit_u = "(U)" if swapped else ""
    unit_s = "(S)" if swapped else ""
    weights = SOURCE_DIR / model_name / "model.safetensors"
    print(f"\n== {model_name} ==")
    print(f"source weights: {describe_file(weights)}")

    sample = example_inputs(features_for(SAMPLE_SENTENCES[0]))
    base = out / model_name
    onnx_path = export_onnx(onnx_module, sample, base / "onnx")
    with litert_context():
        litert_path = export_litert(litert_module, sample, base / "litert")
    for path in sorted(base.rglob("*")):
        if path.is_file():
            print(f"converted file: {describe_file(path)}")

    run_onnx = open_onnx(onnx_path)
    run_litert = open_litert(litert_path)
    lengths = set()
    for number, sentence in enumerate(SAMPLE_SENTENCES, start=1):
        inputs = example_inputs(features_for(sentence))
        with torch.no_grad():
            source = reference_for(sentence, inputs)
            conversion = conversion_reference_for(sentence, inputs)
        from_onnx = run_onnx(inputs)
        from_litert = run_litert(inputs)
        print(f"made-up sample {number}: {sentence}")
        for label, vector in (("ONNX", from_onnx), ("LiteRT", from_litert)):
            check_vector(vector, label)
            lengths.add(vector.size)
            print(f"  {label}: length {vector.size}, first: {first_values(vector)}")
        tag = f"{model_name} sample {number}"
        scored_line(
            results,
            f"{tag}, ONNX{unit_u} and source torch{unit_u}",
            from_onnx,
            source,
        )
        scored_line(
            results,
            f"{tag}, LiteRT{unit_s} and torch{unit_s} [conversion]",
            from_litert,
            conversion,
        )
        if swapped:
            scored_line(
                results,
                f"{tag}, torch(S) and torch(U) [{swap_label} swap]",
                conversion,
                source,
            )
        scored_line(
            results,
            f"{tag}, LiteRT{unit_s} and source torch{unit_u} [end to end]",
            from_litert,
            source,
        )
        compare_line(
            f"ONNX{unit_u} and LiteRT{unit_s} [independent exact paths]",
            from_onnx,
            from_litert,
        )
        lengths.add(source.size)
    if len(lengths) != 1:
        raise ValueError(f"output lengths differ: {sorted(lengths)}")
    length = lengths.pop()
    print(f"output vector length: {length}")
    label = f"{model_name} vector length {length}, expected {VECTOR_LENGTH}"
    results.append((label, length == VECTOR_LENGTH))


def convert_modernbert(results, out):
    """Convert ModernBERT Base. Its vector is the first token's hidden state."""
    model, tokenizer = load_modernbert()
    source = make_modernbert_module(model)
    expected = modernbert_layer_count()
    swapped = copy.deepcopy(source)
    swap_exact_gelu(swapped, expected)
    untouched, _names = find_exact_gelu(source)
    if len(untouched) != expected:
        raise ValueError("the unchanged module lost an exact-GELU activation")
    print(f"unchanged module U: still {len(untouched)} exact-GELU activations")

    def features_for(sentence):
        """Return the padded tensors for one sentence."""
        return modernbert_features(tokenizer, sentence)[0]

    def reference_for(_sentence, inputs):
        """Return the unchanged module's vector for the same inputs."""
        return source(*inputs).numpy().reshape(-1)

    def conversion_reference_for(_sentence, inputs):
        """Return the swapped module's vector for the same inputs."""
        return swapped(*inputs).numpy().reshape(-1)

    print(
        "\nModernBERT Base vector: the last hidden state at the first token. "
        "The base checkpoint has no trained topic head. The ONNX file is exported "
        "from the unchanged model (U). The LiteRT file is converted from a copy (S) "
        "whose GELU activations are written in basic operations with the constants "
        "of the module that JAX built for exact GELU (ExactGeluA1)."
    )
    convert_one(
        MODERNBERT,
        source,
        swapped,
        features_for,
        reference_for,
        conversion_reference_for,
        results=results,
        out=out,
    )


def convert_gemma(results, out):
    """Convert EmbeddingGemma 2. Its vector is the encoder's sentence embedding.

    The ONNX file and the source reference come from the unchanged encoder (U).
    The LiteRT file comes from a copy (S) with T-1 in its tanh-GELU slots; S is
    exported, and its conversion reference is run, with the attention fix on.
    """
    model = load_gemma()
    module = make_gemma_module(model)
    swapped_model = make_gemma_s(model)
    swapped = make_gemma_module(swapped_model)
    counts = new_attention_counts()
    before = attention_state(swapped_model.model)

    def fixed():
        """Return the attention fix on S, counting into this run's counts."""
        return gemma_attention_fix(swapped_model.model, counts)

    def features_for(sentence):
        """Return the padded tensors for one sentence."""
        return gemma_features(model, sentence)[0]

    def reference_for(sentence, _inputs):
        """Return the text encoder's vector for one sentence."""
        return model.encode(sentence).reshape(-1)

    def conversion_reference_for(_sentence, inputs):
        """Return S's vector for the same inputs, with the attention fix on."""
        with fixed():
            return swapped(*inputs).numpy().reshape(-1)

    print(
        "\nEmbeddingGemma 2 vector: the mean-pooled (over the attention mask), "
        "L2-normalized text embedding. The pooling and normalizing are written "
        "in this script to match 1_Pooling/config.json and 2_Normalize/config.json "
        "as read when the script was planned; the prompts table is read from "
        "config_sentence_transformers.json. No image, audio or video processor is "
        "built by design, and smoke check 3 tests this at run time. Its match with "
        "the sentence-transformers vector rests on reading those config files, and "
        "the ONNX and source cosine checks the export, not the load. "
        "Text-only use of a multimodal model."
    )
    print(
        "The ONNX file is exported from the unchanged model (U). The LiteRT file "
        "is converted from a copy (S) whose tanh-GELU activations are T-1, "
        "x / (1 + exp(-2u)), with S's attention on the eager path and a single KV "
        "head repeated by cat (B-CAT), only while S is exported and run."
    )
    convert_one(
        GEMMA,
        module,
        swapped,
        features_for,
        reference_for,
        conversion_reference_for,
        "T-1 and B-CAT",
        fixed,
        results=results,
        out=out,
    )
    print(attention_count_line("S, export and samples", counts))
    samples = len(SAMPLE_SENTENCES)
    counts_ok, forwards = gemma_counts_ok(counts, samples)
    print(
        f"     counts as expected: {counts_ok} "
        f"({forwards} forwards, at least {samples + 1})"
    )
    caps = sorted({str(value) for value in counts.softcaps})
    caps_ok = bool(caps) and set(caps) <= {NOT_PASSED, "None"}
    restored = same_state(before, attention_state(swapped_model.model))
    print(f"     softcap values seen: {caps}; fix restored: {restored} (AC-5)")
    results.append(("EmbeddingGemma 2 fix counts", counts_ok))
    results.append(("EmbeddingGemma 2 no softcap passed (R-1)", caps_ok))
    results.append(("EmbeddingGemma 2 fix restored (AC-5)", restored))


def print_run_facts():
    """Print the date, the system and the package versions of this run."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"run date (UTC): {now}")
    print(f"system: {platform.system()} {platform.release()} {platform.machine()}")
    print(f"Python: {platform.python_version()}")
    for name in REPORTED_PACKAGES:
        try:
            version = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            version = "not installed"
        print(f"{name}: {version}")


def print_cost(label, started):
    """Print a step's wall time and the process's peak memory so far (print only)."""
    seconds = time.perf_counter() - started
    megabytes = process_peak_kb() / 1000
    print(
        f"cost, {label}: wall time {seconds:.1f} s, process peak memory "
        f"{megabytes:.0f} MB (the whole process so far, not only this step)"
    )


def convert_all(out):
    """Convert both models into out and score G-4; return the exit code."""
    check_output_folder_is_fresh(out)
    for model_name in (MODERNBERT, GEMMA):
        source_folder(model_name)
    print("Both models are loaded in float32. 1 MB is 1,000,000 bytes.")
    print(f"Both formats take {SEQUENCE_LENGTH} tokens, padded on the right.")
    results = []
    steps = ((MODERNBERT, convert_modernbert), (GEMMA, convert_gemma))
    run_started = time.perf_counter()
    for model_name, convert in steps:
        started = time.perf_counter()
        convert(results, out)
        print_cost(model_name, started)
    print("\nconversion finished")
    print_cost("whole run", run_started)
    code, lines = g4_result(results)
    for line in lines:
        print(line)
    return code


def smoke_imports():
    """Import the conversion library and torchao."""
    import litert_torch  # noqa: F401
    import torchao  # noqa: F401


def smoke_first_call():
    """Make the conversion path's first call on a tiny module, kept in memory."""
    import litert_torch
    import torch

    litert_torch.convert(torch.nn.Linear(4, 2).eval(), (torch.zeros(1, 4),))


def smoke_encode(model):
    """Encode one made-up string and check the output's length, values and norm."""
    import numpy

    ids = model.tokenize([SMOKE_TEXT])["input_ids"][0].tolist()
    first = ", ".join(str(item) for item in ids[:2])
    print(f"  tokens {len(ids)}, first ids {first}, last id {ids[-1]}")
    vector = numpy.asarray(model.encode(SMOKE_TEXT)).reshape(-1)
    if vector.size != SMOKE_VECTOR_LENGTH:
        raise ValueError(f"length {vector.size}, expected {SMOKE_VECTOR_LENGTH}")
    if not numpy.isfinite(vector).all():
        raise ValueError("a value is not finite")
    norm = float(numpy.linalg.norm(vector))
    if abs(norm - 1.0) > SMOKE_NORM_TOLERANCE:
        raise ValueError(
            f"norm {norm:.6f} is more than {SMOKE_NORM_TOLERANCE} away from 1"
        )
    print(f"  length {vector.size}, all values finite, norm {norm:.6f}")


def run_check(label, check):
    """Run one smoke check, print passed or failed, and return its result."""
    try:
        result = check()
    except Exception as error:
        print(f"{label}: failed ({describe_error(error)})")
        return False, None
    print(f"{label}: passed")
    return True, result


def smoke():
    """Run the four smoke checks and return 0 only if all of them pass."""
    results = [
        run_check("1. import litert_torch and torchao", smoke_imports)[0],
        run_check("2. first conversion call", smoke_first_call)[0],
    ]
    loaded, model = run_check("3. load EmbeddingGemma 2 for text only", load_gemma)
    results.append(loaded)
    if loaded:
        results.append(
            run_check("4. encode one made-up string", lambda: smoke_encode(model))[0]
        )
    else:
        print("4. encode one made-up string: failed (the model did not load)")
        results.append(False)
    return 0 if all(results) else 1


# --- The preflight (T-011). One conversion test per op class, the expected outcome
# --- of each stated before it runs, with time and memory. It writes nothing in
# --- the repository: converted files go to a temporary folder that is removed.


@dataclass(frozen=True)
class Outcome:
    """What one probe found, before it is compared with its expectation."""

    converted: bool
    ok: bool
    detail: str
    legal: bool = False
    lines: tuple = ()


@dataclass(frozen=True)
class ProbeRecord:
    """One probe's row: its id, verdict, text, time and memory."""

    probe_id: str
    verdict: str
    detail: str
    seconds: float
    peak_kb: int
    delta_kb: int


def say(text):
    """Print one line at once."""
    print(text, flush=True)


def process_peak_kb():
    """Return this process's peak resident memory so far, in KB (Linux units)."""
    import resource

    return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


def failure_outcome(error):
    """Return the Outcome of a probe that raised: a failed conversion."""
    text = describe_error(error)
    if "legalize" in text or "plugin version" in text:
        found = re.search(r"vhlo\.\w+", text)
        op = found.group(0) if found else "unknown"
        return Outcome(False, False, f"failed: illegal op {op}", legal=True)
    flat = " ".join(text.split())
    if len(flat) > 120:
        flat = flat[:117] + "..."
    return Outcome(False, False, f"failed: {flat}")


def verdict_for(expected, outcome):
    """Return MATCH, CHANGED or MISMATCH for one scored probe.

    An expectation that starts with "converts" means that the probe converts and
    meets its check, whatever words follow.
    """
    if expected.startswith("converts"):
        return "MATCH" if outcome.converted and outcome.ok else "MISMATCH"
    if outcome.converted:
        return "CHANGED"
    return "MATCH" if outcome.legal else "MISMATCH"


def run_probe(probe_id, expected, limits, function, scored=True):
    """Print the expectation, run one probe, print its row and return its record."""
    seconds_limit, megabytes_limit = limits
    say(
        f"{probe_id:<6} expect: {expected}; envelope <= {seconds_limit} s, "
        f"<= {megabytes_limit} MB (informational)"
    )
    before = process_peak_kb()
    started = time.perf_counter()
    try:
        outcome = function()
    except Exception as error:
        outcome = failure_outcome(error)
    seconds = time.perf_counter() - started
    after = process_peak_kb()
    delta = after - before
    if scored:
        verdict = verdict_for(expected, outcome)
    else:
        verdict = "MEASURED" if outcome.converted else "FAILED (not scored)"
    over = []
    if seconds > seconds_limit:
        over.append("time")
    if delta / 1000 > megabytes_limit:
        over.append("memory")
    note = f"  OVER ENVELOPE ({'|'.join(over)})" if over else ""
    say(
        f"{probe_id:<6} -> {outcome.detail}  {verdict}  | {seconds:.1f} s, "
        f"peak {after / 1000:.0f} MB (+{delta / 1000:.0f}){note}"
    )
    for line in outcome.lines:
        say(line)
    return ProbeRecord(probe_id, verdict, outcome.detail, seconds, after, delta)


def tolerance_check(atol, rtol):
    """Return a check: every |out - ref| must be at most atol + rtol * |ref|."""

    def check(output, reference):
        """Compare an output with its reference; return (ok, text)."""
        import numpy

        out = numpy.asarray(output, dtype=numpy.float64).reshape(-1)
        ref = numpy.asarray(reference, dtype=numpy.float64).reshape(-1)
        error = numpy.abs(out - ref)
        ratio = float((error / (atol + rtol * numpy.abs(ref))).max())
        ok = bool(ratio <= 1.0 and numpy.isfinite(out).all())
        text = (
            f"max err/bound {ratio:.3f}, max abs err {float(error.max()):.2e}, "
            f"ATOL {atol:g}, RTOL {rtol:g}"
        )
        return ok, text

    return check


UNIT_CHECK = tolerance_check(PROBE_ATOL, PROBE_RTOL)
TIGHT_CHECK = tolerance_check(TIGHT_ATOL, TIGHT_RTOL)


def exact_check(output, reference):
    """Return (ok, text) for exact equality, as a gather or a mask must give."""
    import numpy

    out = numpy.asarray(output).reshape(-1)
    ref = numpy.asarray(reference).reshape(-1)
    same = out.shape == ref.shape and bool(numpy.array_equal(out, ref))
    return same, "equal" if same else "NOT equal"


def layer_check(output, reference):
    """Return (ok, text): per-row cosine and max-abs against the reference."""
    import numpy

    ref = numpy.asarray(reference, dtype=numpy.float64)
    out = numpy.asarray(output, dtype=numpy.float64).reshape(ref.shape)
    width = ref.shape[-1]
    rows = zip(out.reshape(-1, width), ref.reshape(-1, width))
    lowest = min(cosine(first, second) for first, second in rows)
    worst = float(numpy.abs(out - ref).max())
    scale = float(numpy.abs(ref).max())
    ok = bool(lowest >= LAYER_COSINE and worst <= LAYER_MAX_ABS * scale)
    text = f"cos {lowest:.7f}, max-abs {worst:.2e} ({worst / scale:.2e} of max|ref|)"
    return ok, text


def normalized(vector):
    """Return a flat float64 copy of a vector scaled to length 1."""
    import numpy

    flat = numpy.asarray(vector, dtype=numpy.float64).reshape(-1)
    return flat / numpy.linalg.norm(flat)


def seeded(*shape):
    """Return a seeded normal tensor of this shape, times 3."""
    import torch

    return torch.randn(*shape) * 3.0


def make_probe_modules():
    """Define the small torch modules that the unit probes convert."""
    import torch

    class Apply(torch.nn.Module):
        """Apply one function to one tensor."""

        def __init__(self, function):
            """Keep the function."""
            super().__init__()
            self.function = function

        def forward(self, x):
            """Return the function of x."""
            return self.function(x)

    class RmsNorm(torch.nn.Module):
        """Scale x by rsqrt(mean(x squared) + eps) and a weight, on the last axis."""

        def __init__(self, width, eps):
            """Make a seeded weight."""
            super().__init__()
            self.weight = torch.nn.Parameter(1.0 + 0.1 * torch.randn(width))
            self.eps = eps

        def forward(self, x):
            """Normalize the last dimension."""
            mean_square = x.pow(2).mean(dim=-1, keepdim=True)
            return x * torch.rsqrt(mean_square + self.eps) * self.weight

    class Rotary(torch.nn.Module):
        """Cos and sin of position times inverse frequency, then rotate-half."""

        def __init__(self, theta, dim):
            """Keep the inverse frequencies."""
            super().__init__()
            steps = torch.arange(0, dim, 2).float() / dim
            self.register_buffer("inv_freq", 1.0 / (theta**steps))

        def forward(self, q, pos):
            """Rotate q by the angles of the positions."""
            freqs = pos[:, None] * self.inv_freq[None, :]
            emb = torch.cat((freqs, freqs), dim=-1)
            half = q.shape[-1] // 2
            rotated = torch.cat((-q[..., half:], q[..., :half]), dim=-1)
            return q * emb.cos() + rotated * emb.sin()

    class Masks(torch.nn.Module):
        """An additive mask from a 1x64 attention mask and a band of width 64."""

        def forward(self, mask):
            """Return 0 where attention is allowed and the float32 minimum elsewhere."""
            idx = torch.arange(SEQUENCE_LENGTH)
            band = (idx[:, None] - idx[None, :]).abs() <= SEQUENCE_LENGTH // 2
            allowed = (mask[:, None, None, :] > 0.5) & band[None, None, :, :]
            filler = torch.finfo(torch.float32).min
            blank = torch.zeros(1, 1, SEQUENCE_LENGTH, SEQUENCE_LENGTH)
            return blank.masked_fill(~allowed, filler)

    class Attention(torch.nn.Module):
        """Grouped key-value heads: repeat, matmul, softmax, matmul."""

        def __init__(self, heads, kv_heads, head_dim, method="expand"):
            """Keep the head counts and the repeat method."""
            super().__init__()
            self.heads = heads
            self.repeat = heads // kv_heads
            self.head_dim = head_dim
            self.method = method

        def spread(self, tensor):
            """Return tensor with each key-value head repeated to the query heads."""
            if self.method == "cat":
                return torch.cat([tensor] * self.repeat, dim=1)
            if self.method == "repeat_interleave":
                return tensor.repeat_interleave(self.repeat, dim=1)
            if self.method == "none":
                return tensor
            shape = (1, self.heads, SEQUENCE_LENGTH, self.head_dim)
            spread = tensor[:, :, None].expand(-1, -1, self.repeat, -1, -1)
            return spread.reshape(shape)

        def forward(self, q, k, v):
            """Return the attention output."""
            k = self.spread(k)
            v = self.spread(v)
            scores = torch.matmul(q, k.transpose(-1, -2)) * self.head_dim**-0.5
            return torch.matmul(torch.softmax(scores, dim=-1), v)

    class MatmulPair(torch.nn.Module):
        """One bare matmul of P-11f: q times k transposed, or p times v."""

        def __init__(self, transpose, scale):
            """Keep whether the second input is transposed, and the scale."""
            super().__init__()
            self.transpose = transpose
            self.scale = scale

        def forward(self, first, second):
            """Return first times second (transposed if asked), scaled."""
            if self.transpose:
                second = second.transpose(-1, -2)
            return torch.matmul(first, second) * self.scale

    class PoolNormalize(torch.nn.Module):
        """Mean over the attention mask with a clamped count, then L2 normalize."""

        def forward(self, hidden, mask):
            """Return the normalized, mean-pooled vector."""
            weights = mask.unsqueeze(-1)
            total = (hidden * weights).sum(dim=1)
            count = weights.sum(dim=1).clamp(min=1e-9)
            return torch.nn.functional.normalize(total / count, p=2, dim=1)

    class LayerCall(torch.nn.Module):
        """Call one layer with the inputs the real path gave it, new hidden state."""

        def __init__(self, layer, args, kwargs, key):
            """Keep the layer and its captured inputs."""
            super().__init__()
            self.layer = layer
            self.args = args
            self.kwargs = kwargs
            self.key = key

        def forward(self, hidden):
            """Run the layer on a new hidden state and return its main output."""
            if self.key is None:
                out = self.layer(hidden, *self.args[1:], **self.kwargs)
            else:
                out = self.layer(*self.args, **{**self.kwargs, self.key: hidden})
            return out[0] if isinstance(out, (tuple, list)) else out

    return SimpleNamespace(
        Apply=Apply,
        RmsNorm=RmsNorm,
        Rotary=Rotary,
        Masks=Masks,
        Attention=Attention,
        MatmulPair=MatmulPair,
        PoolNormalize=PoolNormalize,
        LayerCall=LayerCall,
    )


def convert_and_compare(module, inputs, check):
    """Convert one module to LiteRT in a temporary folder, run it, compare it."""
    import torch

    with torch.no_grad():
        reference = module(*inputs)
    names = list(inspect.signature(module.forward).parameters)
    with tempfile.TemporaryDirectory(prefix="preflight_") as folder:
        path = export_litert(module.eval(), tuple(inputs), Path(folder) / "litert")
        output = open_litert_named(path, names)(*inputs)
    return check(output, reference)


def run_cases(cases):
    """Run several (label, module, inputs, check) cases; all must convert."""
    texts = []
    failures = []
    all_ok = True
    legal = False
    for label, module, inputs, check in cases:
        try:
            ok, text = convert_and_compare(module, inputs, check)
        except Exception as error:
            failed = failure_outcome(error)
            failures.append(f"{label} {failed.detail}".strip())
            legal = legal or failed.legal
            continue
        all_ok = all_ok and ok
        texts.append(f"{label} {text}".strip())
    if failures:
        return Outcome(False, False, "; ".join(failures), legal=legal)
    return Outcome(True, all_ok, "converted, " + "; ".join(texts))


def one_case(module, inputs, check):
    """Run a single case as a probe."""
    return run_cases([("", module, inputs, check)])


def probe_linear():
    """P-0, the control: Linear at the three shapes of ModernBERT's MLP."""
    import torch

    torch.manual_seed(0)
    cases = []
    for width_in, width_out in ((1152, 1152), (768, 2304), (1152, 768)):
        module = torch.nn.Linear(width_in, width_out).eval()
        inputs = (seeded(1, SEQUENCE_LENGTH, width_in),)
        cases.append((f"{width_in}->{width_out}", module, inputs, UNIT_CHECK))
    return run_cases(cases)


def probe_stock_gelu():
    """P-1, the reproduction: exact GELU as torch writes it. Expected to fail."""
    import torch

    torch.manual_seed(0)
    module = torch.nn.GELU(approximate="none").eval()
    inputs = (seeded(1, SEQUENCE_LENGTH, MLP_WIDTH),)
    return one_case(module, inputs, UNIT_CHECK)


def probe_erf(mods):
    """P-2, a diagnostic: erf alone. Expected to fail like P-1."""
    import torch

    torch.manual_seed(0)
    module = mods.Apply(torch.erf).eval()
    inputs = (seeded(1, SEQUENCE_LENGTH, MLP_WIDTH),)
    return one_case(module, inputs, UNIT_CHECK)


def probe_gelu_tanh():
    """P-3: tanh GELU at EmbeddingGemma 2's width."""
    import torch

    torch.manual_seed(0)
    module = torch.nn.GELU(approximate="tanh").eval()
    return one_case(module, (seeded(1, SEQUENCE_LENGTH, 2048),), UNIT_CHECK)


def probe_bare_tanh(mods):
    """P-T0, report only: bare tanh at EmbeddingGemma 2's width (R-2)."""
    import torch

    torch.manual_seed(0)
    module = mods.Apply(torch.tanh).eval()
    return one_case(module, (seeded(1, SEQUENCE_LENGTH, 2048),), UNIT_CHECK)


def probe_exp(mods):
    """P-5: exp alone, on [-20, 0] (the a-1 formula uses it)."""
    import torch

    torch.manual_seed(0)
    module = mods.Apply(torch.exp).eval()
    inputs = (-20.0 * torch.rand(1, SEQUENCE_LENGTH, MLP_WIDTH),)
    return one_case(module, inputs, TIGHT_CHECK)


def probe_softmax(mods):
    """P-6: softmax over the last dimension, with 12 and 4 heads."""
    import torch

    torch.manual_seed(0)
    module = mods.Apply(lambda x: torch.softmax(x, dim=-1)).eval()
    cases = []
    for heads in (12, 4):
        inputs = (seeded(1, heads, SEQUENCE_LENGTH, SEQUENCE_LENGTH),)
        cases.append((f"{heads} heads", module, inputs, UNIT_CHECK))
    return run_cases(cases)


def probe_layer_norm():
    """P-7: LayerNorm without bias, 768 wide."""
    import torch

    torch.manual_seed(0)
    module = torch.nn.LayerNorm(768, eps=1e-5, bias=False).eval()
    with torch.no_grad():
        module.weight.copy_(1.0 + 0.1 * torch.randn(768))
    return one_case(module, (seeded(1, SEQUENCE_LENGTH, 768),), UNIT_CHECK)


def probe_rms_norm(mods):
    """P-8: RMSNorm at the hidden size and at the two head sizes."""
    import torch

    torch.manual_seed(0)
    cases = []
    for shape in ((1, SEQUENCE_LENGTH, 512), (1, 4, SEQUENCE_LENGTH, 256)):
        module = mods.RmsNorm(shape[-1], 1e-6).eval()
        cases.append((f"{shape[-1]} wide", module, (seeded(*shape),), TIGHT_CHECK))
    module = mods.RmsNorm(512, 1e-6).eval()
    inputs = (seeded(1, 4, SEQUENCE_LENGTH, 512),)
    cases.append(("head 512 wide", module, inputs, TIGHT_CHECK))
    return run_cases(cases)


def probe_rotary(mods):
    """P-9: rotary at theta 10,000, 160,000 and 1,000,000, on 1x4x64x256."""
    import torch

    torch.manual_seed(0)
    pos = torch.arange(SEQUENCE_LENGTH).float()
    cases = []
    for theta in (10_000.0, 160_000.0, 1_000_000.0):
        module = mods.Rotary(theta, 256).eval()
        inputs = (seeded(1, 4, SEQUENCE_LENGTH, 256), pos)
        cases.append((f"theta {theta:g}", module, inputs, UNIT_CHECK))
    return run_cases(cases)


def probe_masks(mods):
    """P-10: where with the float32 minimum, plus a band mask; exact equality."""
    import torch

    mask = torch.ones(1, SEQUENCE_LENGTH)
    mask[:, SEQUENCE_LENGTH - 10 :] = 0.0
    return one_case(mods.Masks().eval(), (mask,), exact_check)


def mask_input(channels=1):
    """Return a seeded float mask of 0 and 1 with eight empty rows."""
    import torch

    torch.manual_seed(0)
    size = SEQUENCE_LENGTH
    mask = (torch.rand(1, channels, size, size) > 0.5).float()
    mask[:, :, :8, :] = 0.0
    return mask


def probe_any(mods):
    """P-U1: torch.any on a bool mask, over the last axis and over all of it."""
    import torch

    def any_last(mask):
        """Return any over the last axis, as float."""
        return torch.any(mask > 0.5, dim=-1).float()

    def any_all(mask):
        """Return any over the whole mask, as one float value."""
        return torch.any(mask > 0.5).reshape(1).float()

    cases = []
    for label, function in (("dim -1", any_last), ("all", any_all)):
        module = mods.Apply(function).eval()
        cases.append((label, module, (mask_input(),), exact_check))
    return run_cases(cases)


def probe_or(mods):
    """P-U2: the OR of two bool masks."""

    def either(mask):
        """Return the OR of the mask's two channels, as float."""
        return ((mask[:, :1] > 0.5) | (mask[:, 1:] > 0.5)).float()

    module = mods.Apply(either).eval()
    return one_case(module, (mask_input(2),), exact_check)


def probe_full_like(mods):
    """P-U3: torch.full_like with -inf, the float32 minimum and 0."""
    import torch

    def filled(value):
        """Return a function that keeps the mask's ones and fills the rest."""

        def fill(mask):
            """Return the mask where it is 1, and value elsewhere."""
            return torch.where(mask > 0.5, mask, torch.full_like(mask, value))

        return fill

    values = (
        ("-inf", -math.inf),
        ("float32 min", torch.finfo(torch.float32).min),
        ("0", 0.0),
    )
    cases = []
    for label, value in values:
        module = mods.Apply(filled(value)).eval()
        cases.append((label, module, (mask_input(),), exact_check))
    return run_cases(cases)


def p11_inputs(heads, kv_heads, head_dim, scale):
    """Return q, k and v drawn from seed 0 at this shape, times scale."""
    import torch

    torch.manual_seed(0)
    size = SEQUENCE_LENGTH
    return (
        torch.randn(1, heads, size, head_dim) * scale,
        torch.randn(1, kv_heads, size, head_dim) * scale,
        torch.randn(1, kv_heads, size, head_dim) * scale,
    )


def probe_p11(mods, heads, kv_heads, head_dim, method, scale):
    """One P-11 attention, converted and compared at the layer bounds."""
    module = mods.Attention(heads, kv_heads, head_dim, method).eval()
    inputs = p11_inputs(heads, kv_heads, head_dim, scale)
    return one_case(module, inputs, layer_check)


def probe_p11f(mods, transpose):
    """One bare matmul of P-11f at head_dim 512: q k (scaled) or p v."""
    import torch

    q, k, v = p11_inputs(4, 4, 512, 3.0)
    if transpose:
        module = mods.MatmulPair(True, 512**-0.5).eval()
        return one_case(module, (q, k), layer_check)
    size = SEQUENCE_LENGTH
    weights = torch.softmax(torch.randn(1, 4, size, size) * 3.0, dim=-1)
    module = mods.MatmulPair(False, 1.0).eval()
    return one_case(module, (weights, v), layer_check)


def p11_verdict(results):
    """P-11V: the columns of T-013c:122-133 that the P-11 outcomes fit.

    Each row is judged at the layer bounds (layer_check), not at the unit
    tolerance; that choice was made after the step-2 run (RPT-PLN-054 R-3). Only
    H-11b is expected. A row that did not convert fails the verdict.
    """

    def passed(probe_id):
        """Return True if the probe converted and met the layer bounds."""
        outcome = results.get(probe_id)
        return outcome is not None and outcome.converted and outcome.ok

    ids = [run[0] for run in P11_RUNS] + ["P-11f qk", "P-11f pv"]
    converted = all(pid in results and results[pid].converted for pid in ids)
    outcomes = {probe_id: passed(probe_id) for probe_id in P11_TABLE}
    outcomes["P-11f"] = passed("P-11f qk") and passed("P-11f pv")
    fits = []
    for column, name in enumerate(P11_HYPOTHESES):
        allowed = (
            P11_TABLE[probe_id][column] in ("any", "pass" if ok else "fail")
            for probe_id, ok in outcomes.items()
        )
        if all(allowed):
            fits.append(name)
    lines = []
    for probe_id, ok in outcomes.items():
        cells = zip(P11_HYPOTHESES, P11_TABLE[probe_id])
        allows = ", ".join(f"{name} {cell}" for name, cell in cells)
        lines.append(f"     {probe_id:<14} {'pass' if ok else 'fail'}  ({allows})")
    names = ", ".join(fits) or "no column"
    ok = converted and fits == ["H-11b"]
    detail = f"converted; fits {names}; expected H-11b only"
    if not converted:
        detail = f"failed: a P-11 row did not convert; fits {names}"
    return Outcome(converted, ok, detail, lines=tuple(lines))


def probe_embedding():
    """P-12: embedding lookups at both vocabulary sizes; exact equality.

    The table values are random: a gather does not depend on them.
    """
    import torch

    torch.manual_seed(0)
    cases = []
    for rows, width in ((50368, 768), (262144, 512)):
        module = torch.nn.Embedding(rows, width).eval()
        ids = torch.randint(0, rows, (1, SEQUENCE_LENGTH))
        cases.append((f"{rows} x {width}", module, (ids,), exact_check))
    return run_cases(cases)


def probe_pool(mods):
    """P-13: mean pooling with a clamped count, then L2 normalize."""
    import torch

    torch.manual_seed(0)
    mask = torch.ones(1, SEQUENCE_LENGTH)
    mask[:, SEQUENCE_LENGTH - 10 :] = 0.0
    inputs = (seeded(1, SEQUENCE_LENGTH, 768), mask)
    return one_case(mods.PoolNormalize().eval(), inputs, UNIT_CHECK)


def doubling_edges(absx):
    """Return band edges 0, 1, 2, 4, ... until every |x| is below the last one."""
    edges = [0.0, 1.0]
    while edges[-1] <= float(absx.max()):
        edges.append(2.0 * edges[-1])
    return edges


def rule_band_lines(points, g64, g32, lite):
    """Return the rows by band and sign, and whether every row meets the rule.

    The bands double until every grid point is in one (T-013c D-1). The rule is
    A-014 R-2's (D-2): E_a <= E_t + u and E_a <= 4u, with u the float32 spacing at
    the band's lower edge, at least spacing(1). For x < 0 with |x| >= 2, u is the
    spacing at the band's largest |G64| and only E_a <= E_t + u applies. P-4 and
    P-T1 both use it (AC-9).
    """
    import numpy

    absx = numpy.abs(points.astype(numpy.float64))
    edges = doubling_edges(absx)
    lines = ["     band          sign  E_t/u      E_a/u      rel(|G|>1e-3)  rule"]
    all_ok = True
    for low, high in zip(edges, edges[1:]):
        for negative, mark in ((False, "+"), (True, "-")):
            side = points < 0 if negative else points >= 0
            chosen = (absx >= low) & (absx < high) & side
            if not chosen.any():
                continue
            tail = negative and low >= 2.0
            edge = float(numpy.abs(g64[chosen]).max()) if tail else max(low, 1.0)
            unit = float(numpy.spacing(numpy.float32(edge)))
            e_t = float(numpy.abs(g32[chosen] - g64[chosen]).max())
            e_a = float(numpy.abs(lite[chosen] - g64[chosen]).max())
            holds = e_a <= e_t + unit and (tail or e_a <= 4 * unit)
            all_ok = all_ok and holds
            big = chosen & (numpy.abs(g64) > RELATIVE_FLOOR)
            rel, flag = "n/a", ""
            if big.any():
                error = numpy.abs(lite[big] - g64[big]) / numpy.abs(g64[big])
                worst = float(error.max())
                rel = f"{worst:.2e}"
                flag = "  REL-HIGH" if worst > REL_HIGH else ""
            rule = "ok" if holds else "FAIL"
            band = f"[{low:g},{high:g})"
            ratio_t = e_t / unit
            ratio_a = e_a / unit
            lines.append(
                f"     {band:<13} {mark}  {ratio_t:9.2e}  {ratio_a:9.2e}  "
                f"{rel:>13}  {rule}{flag}"
            )
    return lines, all_ok


def probe_a1_grid(state):
    """P-4: ExactGeluA1 converts, and its error by band meets the band rule (AC-9).

    The bands double until every grid point is in one, with A-014 R-2's tail rule.
    The reference G64 is 0.5 x erfc(-x / sqrt(2)) in float64: torch's float64
    GELU, 0.5 x (1 + erf(x / sqrt(2))), rounds to 0 in the negative tail, as the
    tanh form does for P-T1 (RPT-PLN-054 R-1).
    """
    import numpy
    import torch

    torch.manual_seed(0)
    low, high = state["low"], state["high"]
    width = SEQUENCE_LENGTH * MLP_WIDTH
    chunks = math.ceil(GRID_POINTS / width)
    grid = numpy.linspace(low, high, GRID_POINTS).astype(numpy.float32)
    padded = numpy.zeros(chunks * width, dtype=numpy.float32)
    padded[:GRID_POINTS] = grid
    module = make_exact_gelu_a1().eval()
    pieces = []
    with tempfile.TemporaryDirectory(prefix="preflight_") as folder:
        example = (seeded(1, SEQUENCE_LENGTH, MLP_WIDTH),)
        path = export_litert(module, example, Path(folder) / "litert")
        run = open_litert_named(path, ["x"])
        for number in range(chunks):
            piece = padded[number * width : (number + 1) * width]
            shaped = torch.from_numpy(piece).reshape(1, SEQUENCE_LENGTH, MLP_WIDTH)
            pieces.append(run(shaped).reshape(-1))
    lite = numpy.concatenate(pieces)[:GRID_POINTS].astype(numpy.float64)
    x32 = torch.from_numpy(grid)
    x64 = x32.double()
    gelu = torch.nn.functional.gelu
    g32 = gelu(x32).numpy().astype(numpy.float64)
    g64 = (0.5 * x64 * torch.erfc(-x64 * EXACT_SQRT_HALF)).numpy()
    torch64 = gelu(x64).numpy()
    near = grid >= -2.0
    agree = float(numpy.abs(torch64[near] - g64[near]).max())
    eager = module(x32).numpy().astype(numpy.float64)
    rows, ok = rule_band_lines(grid, g64, g32, lite)
    notes = [
        f"     grid [{low:g}, {high:g}], {GRID_POINTS} points, {chunks} chunks of "
        f"{width}, the last padded with {chunks * width - GRID_POINTS} dropped values",
        "     reference G64: 0.5 x erfc(-x / sqrt(2)) in float64; against torch's "
        f"float64 GELU for x >= -2, max-abs {agree:.1e}",
        "     a-1 in eager torch float32: max |error vs G64| "
        f"{float(numpy.abs(eager - g64).max()):.2e}",
        f"     rule (T-013c 3.2): E_a <= E_t + u and E_a <= 4u; {T1_TAIL_RULE}",
        "     REL-HIGH: relative error over 1e-5 where |G64| > 1e-3 (not scored)",
    ]
    detail = "converted; band rule per row below"
    return Outcome(True, ok, detail, lines=tuple(notes + rows))


def probe_t1_grid(state):
    """P-T1: T-1 converts, and its error by band meets T-013c's rule (AC-9).

    The reference G64 is T-1's formula in float64, x / (1 + exp(-2u)). Torch's
    tanh GELU in float64 rounds 1 + tanh(u) to 0 below x of about -7.2, so it can't
    score the negative tail (RPT-PLN-054 R-1); this replaces T-013c:70's G64.
    P-T1R checks this reference against torch's own tanh GELU.
    """
    import numpy
    import torch

    low, high = state["t1_low"], state["t1_high"]
    shape = (1, SEQUENCE_LENGTH, T1_WIDTH)
    width = SEQUENCE_LENGTH * T1_WIDTH
    chunks = math.ceil(GRID_POINTS / width)
    points = numpy.linspace(low, high, GRID_POINTS).astype(numpy.float32)
    padded = numpy.zeros(chunks * width, dtype=numpy.float32)
    padded[:GRID_POINTS] = points
    module = make_tanh_gelu_t1().eval()
    pieces = []
    with tempfile.TemporaryDirectory(prefix="preflight_") as folder:
        path = export_litert(module, (seeded(*shape),), Path(folder) / "litert")
        run = open_litert_named(path, ["x"])
        for number in range(chunks):
            piece = padded[number * width : (number + 1) * width]
            pieces.append(run(torch.from_numpy(piece).reshape(shape)).reshape(-1))
    lite = numpy.concatenate(pieces)[:GRID_POINTS].astype(numpy.float64)
    x32 = torch.from_numpy(points)
    gelu = torch.nn.functional.gelu
    g32 = gelu(x32, approximate="tanh").numpy().astype(numpy.float64)
    g64 = tanh_gelu_t1(x32.double(), torch.exp).numpy()
    with torch.no_grad():
        eager = module(x32).numpy().astype(numpy.float64)
    rows, ok = rule_band_lines(points, g64, g32, lite)
    notes = [
        f"     grid [{low:g}, {high:g}], {GRID_POINTS} points, "
        f"{chunks} chunks of {width}",
        "     reference G64: x / (1 + exp(-2u)) in float64 (checked by P-T1R)",
        "     T-1 in eager torch float32: max |error vs G64| "
        f"{float(numpy.abs(eager - g64).max()):.2e}",
        f"     rule (T-013c 3.2): E_a <= E_t + u and E_a <= 4u; {T1_TAIL_RULE}",
        "     REL-HIGH: relative error over 1e-5 where |G64| > 1e-3 (not scored)",
    ]
    detail = "converted; band rule per row below"
    return Outcome(True, ok, detail, lines=tuple(notes + rows))


def probe_t1_reference(state):
    """P-T1R: T-1's formula against torch's own tanh GELU, in float64, by band.

    On P-T1's grid, each band's max |T-1 - F.gelu(x, approximate="tanh")|, both in
    float64, must be at most T1_REFERENCE_BOUND. Rounding alone gives about 1e-15
    here; a wrong constant in T-1 gives far more. It converts nothing.
    """
    import numpy
    import torch

    points = numpy.linspace(state["t1_low"], state["t1_high"], GRID_POINTS)
    points = points.astype(numpy.float32)
    x64 = torch.from_numpy(points).double()
    ours = tanh_gelu_t1(x64, torch.exp).numpy()
    theirs = torch.nn.functional.gelu(x64, approximate="tanh").numpy()
    error = numpy.abs(ours - theirs)
    absx = numpy.abs(points.astype(numpy.float64))
    edges = doubling_edges(absx)
    lines = ["     band          sign  max |T-1 - torch tanh GELU|, float64  rule"]
    ok = True
    for low, high in zip(edges, edges[1:]):
        for negative, mark in ((False, "+"), (True, "-")):
            side = points < 0 if negative else points >= 0
            chosen = (absx >= low) & (absx < high) & side
            if not chosen.any():
                continue
            worst = float(error[chosen].max())
            holds = worst <= T1_REFERENCE_BOUND
            ok = ok and holds
            band = f"[{low:g},{high:g})"
            rule = "ok" if holds else "FAIL"
            lines.append(f"     {band:<13} {mark}  {worst:38.2e}  {rule}")
    detail = f"compared, no conversion; bound {T1_REFERENCE_BOUND:g} in every band"
    return Outcome(True, ok, detail, lines=tuple(lines))


def find_layers(model, count):
    """Return the decoder layers: a ModuleList named *layers with `count` items."""
    import torch

    for name, module in model.named_modules():
        if name.endswith("layers") and isinstance(module, torch.nn.ModuleList):
            if len(module) == count:
                return module
    raise ValueError(f"no list of {count} layers found")


def capture_layer_inputs(model, layer, feed):
    """Run the model once and return the layer's positional and keyword inputs."""
    import torch

    store = {}

    def hook(_module, args, kwargs):
        """Keep the layer's inputs."""
        store["args"] = args
        store["kwargs"] = kwargs

    handle = layer.register_forward_pre_hook(hook, with_kwargs=True)
    try:
        with torch.no_grad():
            model(**feed)
    finally:
        handle.remove()
    if "args" not in store:
        raise ValueError("the layer was not called")
    return store["args"], store["kwargs"]


def layer_probe(
    mods,
    source_model,
    converted_model,
    count,
    index,
    feed,
    context=contextlib.nullcontext,
    required=None,
):
    """Convert one layer of converted_model; compare it with torch (and with U).

    The capture, the torch runs and the export happen inside context(). With
    required, that argument of the layer must be a tensor (SC-10).
    """
    import torch

    source_layer = find_layers(source_model, count)[index]
    converted_layer = find_layers(converted_model, count)[index]
    with context():
        args, kwargs = capture_layer_inputs(source_model, source_layer, feed)
        if required is not None:
            forward = type(converted_layer).forward
            bound = inspect.signature(forward).bind(converted_layer, *args, **kwargs)
            if not isinstance(bound.arguments.get(required), torch.Tensor):
                detail = f"SC-10: no tensor {required} in layer {index}'s inputs"
                return Outcome(True, False, detail)
        key = None if args else "hidden_states"
        hidden = args[0] if args else kwargs["hidden_states"]
        source_call = mods.LayerCall(source_layer, args, kwargs, key).eval()
        converted_call = mods.LayerCall(converted_layer, args, kwargs, key).eval()
        with torch.no_grad():
            ref_source = source_call(hidden)
            ref_converted = converted_call(hidden)
        with tempfile.TemporaryDirectory(prefix="preflight_") as folder:
            path = export_litert(converted_call, (hidden,), Path(folder) / "litert")
            output = open_litert_named(path, ["hidden"])(hidden)
    ok, text = layer_check(output, ref_converted)
    swapped = converted_model is not source_model
    name = "torch(S)" if swapped else "torch"
    lines = ()
    if swapped:
        _same, text_u = layer_check(output, ref_source)
        lines = (f"     LiteRT(S) vs torch(U): {text_u}",)
    return Outcome(True, ok, f"converted, vs {name} {text}", lines=lines)


def probe_whole_modernbert(unswapped, swapped, tokenizer, expected):
    """P-M2: whole ModernBERT, converted from S, against torch(U)."""
    import torch

    inputs = example_inputs(modernbert_features(tokenizer, SAMPLE_SENTENCES[0])[0])
    with torch.no_grad():
        raw_u = unswapped(*inputs).numpy().reshape(-1)
        ref_s = normalized(swapped(*inputs).numpy())
    with tempfile.TemporaryDirectory(prefix="preflight_") as folder:
        path = export_litert(swapped, inputs, Path(folder) / "litert")
        run = open_litert_named(path, ["input_ids", "attention_mask"])
        raw_lite = run(*inputs).reshape(-1)
    ref_u = normalized(raw_u)
    lite = normalized(raw_lite)
    end_cos = cosine(lite, ref_u)
    end_max = float(abs(lite - ref_u).max())
    ok = bool(end_cos >= MODEL_COSINE and end_max <= MODEL_MAX_ABS)
    raw_max = float(abs(raw_lite - raw_u).max() / abs(raw_u).max())
    lines = (
        f"     a-1 swap: {expected} of {expected} MLP activations",
        f"     torch(S) vs torch(U) [a-1 swap]: cos {cosine(ref_s, ref_u):.9f}, "
        f"max-abs {float(abs(ref_s - ref_u).max()):.2e}",
        f"     LiteRT(S) vs torch(S) [conversion]: cos {cosine(lite, ref_s):.9f}, "
        f"max-abs {float(abs(lite - ref_s).max()):.2e}",
        f"     LiteRT(S) vs torch(U) [end to end]: cos {end_cos:.9f}, "
        f"max-abs {end_max:.2e}; raw max-abs over max|U| {raw_max:.2e}",
    )
    detail = (
        f"converted, LiteRT(S) vs torch(U): cos {end_cos:.7f}, max-abs {end_max:.2e}"
    )
    return Outcome(True, ok, detail, lines=lines)


def probe_whole_gemma(encoder, swapped):
    """P-G3: whole EmbeddingGemma 2 from S, with the fix, against U's encode call.

    S has T-1 in its tanh-GELU slots and is exported with gemma_attention_fix on.
    It passes only if: LiteRT(S) is within the model bounds of encode(U); torch(S)
    with the fix is within them of torch(U) (SC-6); U's attention modules read
    sdpa (SC-7); the fix's counts are one forward for S's torch run and a whole
    number of forwards for the export; no softcap is passed (R-1); and every
    changed value is back afterwards (AC-5).
    """
    import torch

    module_u = make_gemma_module(encoder)
    module_s = make_gemma_module(swapped)
    sentence = SAMPLE_SENTENCES[0]
    inputs = example_inputs(gemma_features(encoder, sentence)[0])
    layers = find_layers(encoder.model, gemma_layer_count())
    reads = sorted({str(each.self_attn.config._attn_implementation) for each in layers})
    before = attention_state(swapped.model)
    forward = new_attention_counts()
    export = new_attention_counts()
    with torch.no_grad():
        ref_u = normalized(module_u(*inputs).numpy())
        with gemma_attention_fix(swapped.model, forward):
            ref_s = normalized(module_s(*inputs).numpy())
    ref_encode = normalized(encoder.encode(sentence))
    with tempfile.TemporaryDirectory(prefix="preflight_") as folder:
        with gemma_attention_fix(swapped.model, export):
            path = export_litert(module_s, inputs, Path(folder) / "litert")
        run = open_litert_named(path, ["input_ids", "attention_mask"])
        lite = normalized(run(*inputs))
    restored = same_state(before, attention_state(swapped.model))
    cos = cosine(lite, ref_encode)
    worst = float(abs(lite - ref_encode).max())
    ends_ok = cos >= MODEL_COSINE and worst <= MODEL_MAX_ABS
    eq_cos = cosine(ref_s, ref_u)
    eq_max = float(abs(ref_s - ref_u).max())
    eq_ok = eq_cos >= MODEL_COSINE and eq_max <= MODEL_MAX_ABS
    sdpa_ok = reads == ["sdpa"]
    factor = export.eager_total // GEMMA_EAGER_CALLS[0]
    counts_ok = counts_are(forward, 1) and factor >= 1 and counts_are(export, factor)
    caps = sorted({str(value) for value in forward.softcaps + export.softcaps})
    caps_ok = bool(caps) and set(caps) <= {NOT_PASSED, "None"}
    checks = (ends_ok, eq_ok, sdpa_ok, counts_ok, caps_ok, restored)
    ok = all(checks)
    caps_note = "none passed; R-1 cleared" if caps_ok else "R-1 NOT cleared"
    one = f"one forward: {GEMMA_REPEAT_CALLS}, {GEMMA_EAGER_CALLS}"
    lines = (
        f"     torch(S, T-1 and B-CAT, eager) vs torch(U): cos {eq_cos:.9f}, "
        f"max-abs {eq_max:.2e}; SC-6 model bounds {'ok' if eq_ok else 'FAIL'}",
        f"     LiteRT(S) vs torch(S) [conversion]: cos {cosine(lite, ref_s):.9f}, "
        f"max-abs {float(abs(lite - ref_s).max()):.2e}",
        f"     LiteRT(S) vs torch(U) module: cos {cosine(lite, ref_u):.9f}, "
        f"max-abs {float(abs(lite - ref_u).max()):.2e}",
        attention_count_line("S forward", forward) + f" ({one})",
        attention_count_line("S export", export) + f" ({factor} forwards)",
        f"     counts as expected: {counts_ok}",
        f"     softcap values seen: {caps} ({caps_note})",
        f"     U attention modules read: {reads}; SC-7 sdpa {sdpa_ok}",
        f"     fix restored: {restored} (AC-5)",
        f"     vector length {lite.size}",
    )
    detail = f"converted, LiteRT(S) vs encode(U): cos {cos:.7f}, max-abs {worst:.2e}"
    return Outcome(True, ok, detail, lines=lines)


def probe_gelu_range(model, tokenizer, expected, state):
    """P-R: measure the input range of every exact-GELU activation of ModernBERT."""
    import torch

    owners, _names = find_exact_gelu(model)
    spans = [[math.inf, -math.inf] for _ in owners]

    def watch(number):
        """Return a hook that records one activation's input range."""

        def hook(_module, args):
            """Record the range of the input."""
            spans[number][0] = min(spans[number][0], float(args[0].min()))
            spans[number][1] = max(spans[number][1], float(args[0].max()))

        return hook

    handles = [
        owner.act.register_forward_pre_hook(watch(number))
        for number, owner in enumerate(owners)
    ]
    try:
        with torch.no_grad():
            for sentence in SAMPLE_SENTENCES:
                tensors = modernbert_features(tokenizer, sentence)[0]
                model(
                    input_ids=tensors["input_ids"],
                    attention_mask=tensors["attention_mask"],
                )
    finally:
        for handle in handles:
            handle.remove()
    if not spans:
        return Outcome(False, False, "failed: found 0 exact-GELU activations")
    lowest = min(span[0] for span in spans)
    highest = max(span[1] for span in spans)
    state["low"] = min(-10.0, 1.25 * lowest)
    state["high"] = max(10.0, 1.25 * highest)
    chunks = math.ceil(GRID_POINTS / (SEQUENCE_LENGTH * MLP_WIDTH))
    detail = (
        f"{len(owners)} ranges, min {lowest:.3f}, max {highest:.3f}; grid "
        f"[{state['low']:g}, {state['high']:g}], {GRID_POINTS} points, {chunks} chunks"
    )
    lines = tuple(
        f"     layer {number}: min {span[0]:.3f}, max {span[1]:.3f}"
        for number, span in enumerate(spans)
    )
    return Outcome(len(owners) == expected, True, detail, lines=lines)


def probe_tanh_ranges(encoder, state):
    """P-RG: the input range of each tanh-GELU leaf of U, and P-T1's grid from it.

    The grid is the range times 1.25, at least [-12.5, 12.5] (T-013c 3.2).
    """
    slots = tanh_gelu_slots(encoder.model)
    if not slots:
        return Outcome(False, False, "failed: found 0 tanh-GELU leaves")
    module = make_gemma_module(encoder)

    def run():
        """Run U on the five made-up samples."""
        for sentence in SAMPLE_SENTENCES:
            module(*example_inputs(gemma_features(encoder, sentence)[0]))

    spans = activation_ranges([child for _path, _name, child in slots], run)
    lowest = min(span[0] for span in spans)
    highest = max(span[1] for span in spans)
    state["t1_low"] = min(-T1_GRID_HALF, 1.25 * lowest)
    state["t1_high"] = max(T1_GRID_HALF, 1.25 * highest)
    detail = (
        f"{len(slots)} leaves ({GEMMA_T1_SLOTS} expected), min {lowest:.3f}, "
        f"max {highest:.3f}; grid [{state['t1_low']:g}, {state['t1_high']:g}]"
    )
    lines = tuple(
        f"     {path}.{name}: min {span[0]:.3f}, max {span[1]:.3f}"
        for (path, name, _child), span in zip(slots, spans)
    )
    return Outcome(len(slots) == GEMMA_T1_SLOTS, True, detail, lines=lines)


# Ops that a probe class covers (aten base names). The names are this script's best
# list, not read from the library: an op in neither table prints as UNCOVERED.
COVERED_OPS = {
    "gelu": "P-1, P-3, P-4",
    "erf": "P-2",
    "tanh": "P-3, P-T0",
    "exp": "P-4, P-5, P-T1",
    "_softmax": "P-6",
    "softmax": "P-6",
    "native_layer_norm": "P-7",
    "rsqrt": "P-8",
    "pow": "P-8",
    "mean": "P-8, P-13",
    "sin": "P-9",
    "cos": "P-9",
    "cat": "P-9",
    "neg": "P-4, P-9",
    "where": "P-4, P-10, P-U3",
    "masked_fill": "P-10",
    "expand": "P-11",
    "embedding": "P-12",
    "sum": "P-13",
    "clamp": "P-4, P-13",
    "clamp_min": "P-13",
    "linalg_vector_norm": "P-13",
    "div": "P-4, P-13",
    "mm": "P-0",
    "addmm": "P-0",
    "bmm": "P-11",
    "linear": "P-0",
    "any": "P-U1",
    "bitwise_or": "P-U2",
}
STRUCTURAL_OPS = {
    "view",
    "reshape",
    "_unsafe_view",
    "transpose",
    "permute",
    "unsqueeze",
    "squeeze",
    "slice",
    "select",
    "clone",
    "contiguous",
    "t",
    "to",
    "_to_copy",
    "detach",
    "alias",
    "arange",
    "full",
    "zeros",
    "ones",
    "add",
    "mul",
    "sub",
    "abs",
    "reciprocal",
    "lt",
    "le",
    "gt",
    "ge",
    "eq",
    "ne",
    "bitwise_and",
    "logical_and",
    "logical_not",
    "bitwise_not",
    "split",
    "split_with_sizes",
    "chunk",
    "unbind",
    "getitem",
}


def op_name(target):
    """Return the aten base name of a graph node's target, or its text."""
    text = str(target)
    if text.startswith("aten."):
        return text.split(".")[1]
    return "getitem" if "getitem" in text else text


def probe_op_inventory(graphs, state):
    """P-I: list the distinct ops of each exported graph, before any lowering.

    A graph's make() may return a context manager third, which is entered around
    the export. The op counts of the S graphs are kept for P-I0.
    """
    import torch

    lines = []
    summary = []
    uncovered = set(state["uncovered"])
    for label, make in graphs:
        try:
            made = make()
            module, inputs = made[0], made[1]
            context = made[2] if len(made) > 2 else contextlib.nullcontext()
            with context:
                export = torch.export.export
                program = export(module.eval(), tuple(inputs), strict=False)
            program = program.run_decompositions()
        except Exception as error:
            lines.append(f"     {label}: {failure_outcome(error).detail}")
            summary.append(f"{label} failed")
            continue
        counts = {}
        for node in program.graph_module.graph.nodes:
            if node.op == "call_function":
                name = op_name(node.target)
                counts[name] = counts.get(name, 0) + 1
        if label in ("S", "Gemma S"):
            state["s_ops"][label] = counts
        lines.append(f"     {label}: {len(counts)} distinct ops")
        for name in sorted(counts):
            if name in COVERED_OPS:
                kind = COVERED_OPS[name]
            elif name in STRUCTURAL_OPS:
                kind = "structural"
            else:
                kind = "UNCOVERED"
                uncovered.add(name)
            lines.append(f"       {name:<28} {counts[name]:>5}  {kind}")
        summary.append(f"{label} {sum(counts.values())} ops")
    state["uncovered"] = uncovered
    detail = "; ".join(summary) + f"; UNCOVERED {len(uncovered)}"
    listed = not any(text.endswith(" failed") for text in summary)
    if not listed:
        detail = "failed: a graph did not export; " + detail
    return Outcome(listed, listed, detail, lines=tuple(lines))


def probe_s_graph(state, label, banned):
    """P-I0 and P-I0G: the S graph named label holds none of the banned ops (AC-4)."""
    found = state["s_ops"].get(label)
    if found is None:
        return Outcome(False, False, f"failed: P-I did not list {label}")
    counts = {name: found.get(name, 0) for name in banned}
    ok = not any(counts.values())
    text = ", ".join(f"{name} {count}" for name, count in counts.items())
    detail = f"converted; {label}: {text} ops" + ("" if ok else " (SC-3)")
    return Outcome(True, ok, detail)


def attention_fix_check():
    """Return the AC-5 row: gemma_attention_fix on stand-ins, then everything back."""
    import torch

    def repeat_kv(hidden_states, n_rep):
        """Repeat key-value heads by expand and reshape, as the library does."""
        batch, heads, length, width = hidden_states.shape
        spread = hidden_states[:, :, None].expand(batch, heads, n_rep, length, width)
        return spread.reshape(batch, heads * n_rep, length, width)

    def eager_attention_forward(_module, query, key, _value, _mask):
        """Stand in for the library's attention: return the repeated key."""
        return library.repeat_kv(key, query.shape[1] // key.shape[1])

    library = SimpleNamespace(
        repeat_kv=repeat_kv, eager_attention_forward=eager_attention_forward
    )
    holder = torch.nn.Module()
    holder.config = SimpleNamespace(_attn_implementation="sdpa")
    before = attention_state(holder, library)
    counts = new_attention_counts()
    torch.manual_seed(0)
    query = torch.randn(1, 4, 6, 8)
    key = torch.randn(1, 1, 6, 8)
    seen = None
    fixed = None
    raised = False
    try:
        with gemma_attention_fix(holder, counts, library):
            seen = holder.config._attn_implementation
            fixed = library.eager_attention_forward(None, query, key, key, None)
            raise RuntimeError("planned failure")
    except RuntimeError:
        raised = True
    restored = same_state(before, attention_state(holder, library))
    exact = fixed is not None and bool(torch.equal(fixed, repeat_kv(key, 4)))
    tallies = (counts.repeat_total, counts.repeat_cat, counts.eager_total)
    ok = (
        seen == "eager"
        and exact
        and tallies == (1, 1, 1)
        and raised
        and restored
        and holder.config._attn_implementation == "sdpa"
    )
    text = (
        f"inside: {seen}, cat equals expand {exact}, counts {tallies}; "
        f"after a failure: restored {restored}"
    )
    return "attention fix: eager, B-CAT and restore (AC-5)", ok, text


def self_checks():
    """Return (name, ok, text) for each T-1 and attention-fix check (AC-5, AC-6).

    tests/test_gelu_t1.py runs them under pytest where torch is installed, and
    the preflight runs them as P-SELF.
    """
    import numpy
    import torch

    rows = []
    t1 = make_tanh_gelu_t1().eval()
    gelu = torch.nn.functional.gelu

    points = numpy.linspace(-T1_GRID_HALF, T1_GRID_HALF, 100_001)
    points = points.astype(numpy.float32)
    x32 = torch.from_numpy(points)
    with torch.no_grad():
        eager = t1(x32).numpy().astype(numpy.float64)
    g32 = gelu(x32, approximate="tanh").numpy().astype(numpy.float64)
    g64 = tanh_gelu_t1(x32.double(), torch.exp).numpy()
    _rows, ok = rule_band_lines(points, g64, g32, eager)
    rows.append(("T-1 in eager float32, by band", ok, "the band rule of T-013c 3.2"))

    limits = torch.tensor([10.06, -10.06, 1e3, -1e3])
    with torch.no_grad():
        values = [float(value) for value in t1(limits)]
    ok = (
        all(math.isfinite(value) for value in values)
        and values[0] > 0.0
        and values[1] <= 0.0
        and values[2] == 1e3
        and values[3] == 0.0
        and math.copysign(1.0, values[3]) < 0.0
    )
    rows.append(("T-1 at +-10.06 and +-1e3", ok, f"values {values}"))

    calls = []

    class Recorder(torch.nn.Module):
        """A leaf with a parameter: never called by the slot search."""

        def __init__(self):
            """Make one parameter."""
            super().__init__()
            self.weight = torch.nn.Parameter(torch.zeros(1))

        def forward(self, x):
            """Record the call and return the tanh GELU."""
            calls.append("leaf")
            return gelu(x, approximate="tanh")

    class Holder(torch.nn.Module):
        """A module with a child: never called by the slot search."""

        def __init__(self):
            """Keep one tanh-GELU child."""
            super().__init__()
            self.inner = torch.nn.GELU(approximate="tanh")

        def forward(self, x):
            """Record the call and run the child."""
            calls.append("holder")
            return self.inner(x)

    nested = torch.nn.Sequential(torch.nn.GELU(approximate="tanh"))
    tree = torch.nn.Sequential(
        torch.nn.GELU(approximate="none"),
        Recorder(),
        Holder(),
        torch.nn.Sequential(nested),
    )
    found = sorted(f"{path}.{name}" for path, name, _child in tanh_gelu_slots(tree))
    ok = found == ["2.inner", "3.0.0"] and not calls
    text = f"slots {found}; calls of excluded modules {len(calls)}"
    rows.append(("slot rules: exact GELU, parameters, children, nesting", ok, text))

    leaf = torch.nn.GELU(approximate="tanh")

    def broken():
        """Run the leaf once, then fail."""
        leaf(torch.zeros(2))
        raise RuntimeError("planned failure")

    try:
        activation_ranges([leaf], broken)
        raised = False
    except RuntimeError:
        raised = True
    left = len(leaf._forward_pre_hooks)
    ok = raised and left == 0
    rows.append(("hooks after a failure", ok, f"raised {raised}, hooks left {left}"))

    torch.manual_seed(0)
    layers = (torch.nn.Linear(8, 8), torch.nn.GELU(approximate="tanh"))
    small = torch.nn.Sequential(*layers).eval()
    swap_tanh_gelu(small, "self-check")
    example = (torch.randn(2, 8),)
    program = torch.export.export(small, example, strict=False).run_decompositions()
    called = [node for node in program.graph.nodes if node.op == "call_function"]
    names = {op_name(node.target) for node in called}
    banned = sorted(names & {"gelu", "tanh", "erf", "sigmoid"})
    text = f"gelu, tanh, erf or sigmoid ops: {banned or 'none'}"
    rows.append(("export after the swap", not banned, text))

    rows.append(attention_fix_check())
    return rows


def probe_self_checks():
    """P-SELF: run self_checks(); every row must pass."""
    rows = self_checks()
    lines = tuple(
        f"     {'ok' if ok else 'FAIL'}  {name}: {text}" for name, ok, text in rows
    )
    failed = sum(1 for _name, ok, _text in rows if not ok)
    detail = (
        f"converted; {len(rows) - failed} of {len(rows)} self-checks pass "
        f"({SELF_CHECK_ROWS} expected)"
    )
    ok = failed == 0 and len(rows) == SELF_CHECK_ROWS
    return Outcome(True, ok, detail, lines=lines)


def gemma_layer_count():
    """Return the text layer count in EmbeddingGemma 2's config.json (24)."""
    text = (SOURCE_DIR / GEMMA / "config.json").read_text(encoding="utf-8")
    return int(json.loads(text)["text_config"]["num_hidden_layers"])


def feed_of(tensors):
    """Return the two model inputs of a tokenized sample, by name."""
    return {
        "input_ids": tensors["input_ids"],
        "attention_mask": tensors["attention_mask"],
    }


def preflight(part="all"):
    """Run the probes of one part and print the table; return 0 or 1.

    Part "whole" is P-G3 alone; part "probes" is every other probe; "all" runs
    both. It returns 0 only with no MISMATCH and no unscored row that failed,
    apart from the report-only rows (A-028 C-1). The last line is the result.
    """
    for model_name in (MODERNBERT, GEMMA):
        source_folder(model_name)
    say(
        f"preflight, part {part}: no network needed; offline settings in force; "
        "peak memory is the process peak, so a probe that peaks below an earlier "
        "one shows +0"
    )
    expected = modernbert_layer_count()
    gemma_layers = gemma_layer_count()
    mods = make_probe_modules()
    state = {
        "low": -10.0,
        "high": 10.0,
        "t1_low": -T1_GRID_HALF,
        "t1_high": T1_GRID_HALF,
        "uncovered": set(),
        "s_ops": {},
    }
    builds = {}

    def lazy(key, build):
        """Build once, on first use, and keep the result or the failure.

        A model that cannot be built raises the same error in every probe that
        needs it, so those probes fail and the others still run.
        """
        if key not in builds:
            try:
                builds[key] = (build(), None)
            except Exception as error:
                builds[key] = (None, error)
        value, error = builds[key]
        if error is not None:
            raise error
        return value

    def build_source():
        """Load ModernBERT and make the unchanged module U."""
        model, tokenizer = load_modernbert()
        tensors = modernbert_features(tokenizer, SAMPLE_SENTENCES[0])[0]
        unswapped = make_modernbert_module(model)
        return SimpleNamespace(
            model=model, tokenizer=tokenizer, tensors=tensors, unswapped=unswapped
        )

    def build_swapped():
        """Copy U and swap its GELU activations: S. The count must be the layers."""
        bert = lazy("source", build_source)
        swapped = copy.deepcopy(bert.unswapped)
        swap_exact_gelu(swapped, expected)
        return swapped

    def build_gemma():
        """Load EmbeddingGemma 2, wrap its encoder (U) and make S (T-1 swapped)."""
        encoder = load_gemma()
        tensors = gemma_features(encoder, SAMPLE_SENTENCES[0])[0]
        module = make_gemma_module(encoder)
        swapped = make_gemma_s(encoder)
        return SimpleNamespace(
            encoder=encoder, tensors=tensors, module=module, swapped=swapped
        )

    def graph_u():
        """Return the unchanged ModernBERT module and its example inputs."""
        bert = lazy("source", build_source)
        return bert.unswapped, example_inputs(bert.tensors)

    def graph_s():
        """Return the swapped ModernBERT module and its example inputs."""
        bert = lazy("source", build_source)
        return lazy("swapped", build_swapped), example_inputs(bert.tensors)

    def graph_gemma():
        """Return the EmbeddingGemma 2 module and its example inputs."""
        gemma = lazy("gemma", build_gemma)
        return gemma.module, example_inputs(gemma.tensors)

    def graph_gemma_s():
        """Return S's EmbeddingGemma 2 module, its inputs and the attention fix."""
        gemma = lazy("gemma", build_gemma)
        fix = gemma_attention_fix(gemma.swapped.model, new_attention_counts())
        return make_gemma_module(gemma.swapped), example_inputs(gemma.tensors), fix

    def bert_range():
        """Run P-R on the unchanged ModernBERT."""
        bert = lazy("source", build_source)
        return probe_gelu_range(bert.model, bert.tokenizer, expected, state)

    def gemma_range():
        """Run P-RG on the unchanged EmbeddingGemma 2."""
        return probe_tanh_ranges(lazy("gemma", build_gemma).encoder, state)

    def bert_layer(index):
        """Return a probe of one ModernBERT layer, converted from S."""

        def probe():
            """Convert the layer."""
            bert = lazy("source", build_source)
            swapped = lazy("swapped", build_swapped)
            feed = feed_of(bert.tensors)
            return layer_probe(mods, bert.model, swapped.model, expected, index, feed)

        return probe

    def gemma_layer(index):
        """Return a probe of one EmbeddingGemma 2 layer of S, with the fix on."""

        def probe():
            """Convert the layer."""
            gemma = lazy("gemma", build_gemma)
            model = gemma.swapped.model
            feed = feed_of(gemma.tensors)

            def fixed():
                """Return the attention fix on S, with counts that are not read."""
                return gemma_attention_fix(model, new_attention_counts())

            return layer_probe(
                mods, model, model, gemma_layers, index, feed, fixed, "per_layer_input"
            )

        return probe

    def bert_ops():
        """Run P-I on ModernBERT's U and S."""
        return probe_op_inventory([("U", graph_u), ("S", graph_s)], state)

    def gemma_ops():
        """Run P-IG on EmbeddingGemma 2's U and S."""
        graphs = [("Gemma", graph_gemma), ("Gemma S", graph_gemma_s)]
        return probe_op_inventory(graphs, state)

    def whole_bert():
        """Run P-M2."""
        bert = lazy("source", build_source)
        swapped = lazy("swapped", build_swapped)
        return probe_whole_modernbert(bert.unswapped, swapped, bert.tokenizer, expected)

    def whole_gemma():
        """Run P-G3."""
        gemma = lazy("gemma", build_gemma)
        return probe_whole_gemma(gemma.encoder, gemma.swapped)

    p11_results = {}

    def kept(probe_id, function):
        """Return a probe that keeps its outcome for the P-11 verdict."""

        def probe():
            """Run the probe and keep its outcome."""
            p11_results[probe_id] = function()
            return p11_results[probe_id]

        return probe

    small = (20, 500)
    layer = (60, 2000)
    p11 = (90, 1000)
    plan = []

    def add(group, probe_id, wanted, limits, scored, function):
        """Add one probe of one part to the plan."""
        plan.append((group, probe_id, wanted, limits, scored, function))

    p = "probes"
    w = "whole"
    s_bert = functools.partial(probe_s_graph, state, "S", ("gelu",))
    s_gemma = functools.partial(probe_s_graph, state, "Gemma S", ("gelu", "tanh"))
    t0 = functools.partial(probe_bare_tanh, mods)
    t0_expect = "measured; report only (R-2)"
    exact = "converts, exactly equal"
    add(p, "P-R", f"{expected} ranges", (120, 3000), False, bert_range)
    add(p, "P-I", "op lists", (120, 3000), False, bert_ops)
    add(p, "P-I0", "converts; no gelu in S (AC-4)", small, True, s_bert)
    add(p, "P-0", "converts", small, True, probe_linear)
    add(p, "P-1", "fails", small, True, probe_stock_gelu)
    add(p, "P-2", "converts", small, True, lambda: probe_erf(mods))
    add(p, "P-3", "fails", small, True, probe_gelu_tanh)
    add(p, "P-T0", t0_expect, small, False, t0)
    add(p, "P-4", "converts", (120, 1000), True, lambda: probe_a1_grid(state))
    add(p, "P-5", "converts", small, True, lambda: probe_exp(mods))
    add(p, "P-6", "converts", (90, 1000), True, lambda: probe_softmax(mods))
    add(p, "P-7", "converts", small, True, probe_layer_norm)
    add(p, "P-8", "converts", (90, 1000), True, lambda: probe_rms_norm(mods))
    add(p, "P-9", "converts", (120, 1000), True, lambda: probe_rotary(mods))
    add(p, "P-10", "converts", small, True, lambda: probe_masks(mods))
    add(p, "P-U1", exact, small, True, lambda: probe_any(mods))
    add(p, "P-U2", exact, small, True, lambda: probe_or(mods))
    add(p, "P-U3", exact, small, True, lambda: probe_full_like(mods))
    for probe_id, *shape in P11_RUNS:
        probe = kept(probe_id, functools.partial(probe_p11, mods, *shape))
        add(p, probe_id, P11_EXPECT, p11, False, probe)
    qk = kept("P-11f qk", functools.partial(probe_p11f, mods, True))
    pv = kept("P-11f pv", functools.partial(probe_p11f, mods, False))
    add(p, "P-11f qk", P11_EXPECT, p11, False, qk)
    add(p, "P-11f pv", P11_EXPECT, p11, False, pv)
    verdict = functools.partial(p11_verdict, p11_results)
    add(p, "P-11V", "converts; fits H-11b only", small, True, verdict)
    add(p, "P-12", "converts", (180, 3000), True, probe_embedding)
    add(p, "P-13", "converts", small, True, lambda: probe_pool(mods))
    self_expect = f"converts; {SELF_CHECK_ROWS} of {SELF_CHECK_ROWS} self-checks pass"
    add(p, "P-SELF", self_expect, (60, 1000), True, probe_self_checks)
    add(p, "P-M1a", "converts", layer, True, bert_layer(0))
    add(p, "P-M1b", "converts", layer, True, bert_layer(2))
    add(p, "P-M2", "converts", (300, 6000), True, whole_bert)
    t1_grid = functools.partial(probe_t1_grid, state)
    t1_reference = functools.partial(probe_t1_reference, state)
    add(p, "P-RG", f"{GEMMA_T1_SLOTS} ranges", (300, 6000), False, gemma_range)
    add(p, "P-IG", "op lists", (180, 6000), False, gemma_ops)
    add(p, "P-I0G", "converts; no gelu or tanh in Gemma S", small, True, s_gemma)
    add(p, "P-T1", "converts; every band ok", (120, 2000), True, t1_grid)
    add(p, "P-T1R", "converts; every band within bound", small, True, t1_reference)
    add(p, "P-G1", "converts", layer, True, gemma_layer(0))
    add(p, "P-G2", "converts", layer, True, gemma_layer(5))
    add(w, "P-G3", "converts", (600, 10000), True, whole_gemma)
    groups = PREFLIGHT_PARTS[part]
    records = []
    unscored_failed = []
    for group, probe_id, wanted, limits, scored, function in plan:
        if group not in groups:
            continue
        record = run_probe(probe_id, wanted, limits, function, scored)
        if scored:
            records.append(record)
        elif record.verdict != "MEASURED" and probe_id not in REPORT_ONLY:
            unscored_failed.append(probe_id)
    counts = {"MATCH": 0, "CHANGED": 0, "MISMATCH": 0}
    for record in records:
        counts[record.verdict] += 1
    failed_names = ", ".join(unscored_failed) or "none"
    say(f"UNCOVERED ops: {len(state['uncovered'])} (see P-I and P-IG)")
    say(
        f"preflight result, part {part}: {counts['MATCH']} MATCH, "
        f"{counts['CHANGED']} CHANGED, {counts['MISMATCH']} MISMATCH "
        f"(of {len(records)} scored); unscored FAILED: {failed_names}"
    )
    return 0 if counts["MISMATCH"] == 0 and not unscored_failed else 1


class LogTee:
    """A text stream that writes to a console stream and, by whole lines, to a log.

    In the log a carriage return ends a line, tabs become spaces, other control
    characters and trailing spaces are dropped, and a line over LOG_LINE_LIMIT
    characters is wrapped, so the file reads back as the plain text it holds.
    """

    def __init__(self, stream, log):
        """Keep the console stream and the log file."""
        self.stream = stream
        self.log = log
        self.pending = ""

    def write(self, text):
        """Write text to the console, and its finished lines to the log."""
        self.stream.write(text)
        joined = self.pending + text
        held = "\r" if joined.endswith("\r") else ""
        joined = joined[: len(joined) - len(held)]
        lines = joined.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        self.pending = lines.pop() + held
        for line in lines:
            self.log_line(line)
        return len(text)

    def writelines(self, lines):
        """Write each item of lines, as write does."""
        for line in lines:
            self.write(line)

    def log_line(self, line):
        """Write one cleaned line to the log, wrapped at LOG_LINE_LIMIT."""
        clean = "".join(c for c in line.expandtabs(8) if c.isprintable()).rstrip()
        size = LOG_LINE_LIMIT
        pieces = [clean[i : i + size].rstrip() for i in range(0, len(clean), size)]
        for piece in pieces or [""]:
            self.log.write(piece + "\n")
        self.log.flush()

    def finish(self):
        """Write any unfinished line to the log."""
        if self.pending.rstrip("\r"):
            self.log_line(self.pending.rstrip("\r"))
        self.pending = ""

    def flush(self):
        """Flush the console stream and the log."""
        self.stream.flush()
        self.log.flush()

    def __getattr__(self, name):
        """Pass any other attribute to the console stream."""
        return getattr(self.stream, name)


@contextlib.contextmanager
def run_log(name):
    """Copy what this run prints to checkpoints/L110/run_logs/<name>, if named.

    The name is a plain file name, and an existing file is never overwritten.
    Output that native code writes straight to the file descriptors is not copied.
    """
    if name is None:
        yield None
        return
    if not LOG_NAME.fullmatch(name):
        raise ValueError(f"--log takes a plain file name, not {name!r}")
    RUN_LOG_DIR.mkdir(parents=True, exist_ok=True)
    path = RUN_LOG_DIR / name
    with path.open("x", encoding="utf-8", newline="\n") as log:
        out, err = sys.stdout, sys.stderr
        tees = (LogTee(out, log), LogTee(err, log))
        sys.stdout, sys.stderr = tees
        try:
            print(f"run log: {relative_name(path)}")
            yield path
        finally:
            for tee in tees:
                tee.stream.flush()
                tee.finish()
            sys.stdout, sys.stderr = out, err


def run_mode(options):
    """Run the mode the options name and return the exit code."""
    try:
        print_run_facts()
        if options.smoke:
            return smoke()
        if options.preflight:
            return preflight(options.preflight)
        return convert_all(output_folder(options.out))
    except Exception as error:
        print(f"failed: {describe_error(error)}", file=sys.stderr)
        return 1


def main(arguments=None):
    """Run the conversion, the smoke checks or the preflight; return the exit code."""
    parser = argparse.ArgumentParser(
        prog="convert_models.py",
        description="Convert the two candidate models to ONNX and LiteRT.",
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--smoke", action="store_true", help="run only the smoke checks")
    modes.add_argument(
        "--preflight",
        nargs="?",
        const="all",
        choices=sorted(PREFLIGHT_PARTS),
        help="run the preflight in a temporary folder: all, probes or whole",
    )
    parser.add_argument(
        "--log",
        metavar="NAME",
        help="also write the printed output to checkpoints/L110/run_logs/NAME",
    )
    parser.add_argument(
        "--out",
        metavar="NAME",
        default=CONVERTED_DIR.name,
        help="write the converted files to checkpoints/L110/NAME (a plain name)",
    )
    options = parser.parse_args(arguments)
    set_offline()
    warnings.showwarning = show_warning
    try:
        with run_log(options.log):
            return run_mode(options)
    except Exception as error:
        print(f"failed: {describe_error(error)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
