# Model conversion

**Status:** A conversion script exists, [`convert_models.py`](convert_models.py). It is **not yet run**: nothing here shows that either model converts to either format. Only the lint and format checks apply to the script as a whole; `ml/tests/test_gelu_a1.py` also checks its GELU formula. The first full run (G-4, 7b) failed at the LiteRT conversion of ModernBERT; see the preflight below.

Conversion must preserve model version and declared input/output contract and verify target-device behavior. This script checks desktop outputs only. It does not check behavior on a target device.

## What it does

It converts two candidate models, ModernBERT Base and EmbeddingGemma 2 (used for text only), to ONNX and to LiteRT, and runs five made-up sample sentences through both formats.

- It reads only `ml/checkpoints/L110/source/ModernBERT-base/` and `ml/checkpoints/L110/source/embeddinggemma-2/`. You put the model files there yourself. Git ignores that folder.
- It writes only under `ml/checkpoints/L110/converted/`. That folder must be missing or empty before a run.
- It loads from the local folders only. It never downloads, switches the libraries to offline use, and never allows a model to run its own code. Only safetensors weights are loaded.
- Both models are loaded in float32.
- It prints paths relative to `ml/`. Text that the libraries print by themselves may still hold a full path, so copy no machine path from the output into the repository.
- A failed load, conversion or run ends with a non-zero exit code. Nothing is put in its place.

For each model it prints the source weight file's SHA-256, each converted file's size (1 MB is 1,000,000 bytes) and SHA-256, and the output vector length. For each sample it prints the length and first values from each format, then five labelled readings, each with the cosine similarity and the largest absolute difference after both vectors are scaled to length 1 (the raw difference over the reference's largest value is printed beside it): ONNX(U) and the source torch(U); LiteRT(S) and torch(S) [the conversion]; torch(S) and torch(U) [the GELU swap]; LiteRT(S) and torch(U) [end to end]; ONNX(U) and LiteRT(S) [two independent exact paths]. U is the unchanged model and S is the copy with the swapped GELU (see The vector). For EmbeddingGemma 2 there is no swap, so the letters are dropped and the swap reading is left out; its source model is the script's own text encoder, so its readings check the export, not the load. No threshold is set on these readings in the full conversion; the preflight sets them. After each model and after the whole run it also prints the wall time and the peak memory of the process (the whole process so far, not only that step); these are readings only and change no output file.

### The vector

| Model | Output taken as "the vector", in both formats |
|---|---|
| ModernBERT Base | The last hidden state at the first token. The base checkpoint has no trained topic head. The ONNX file is exported from the unchanged model (U). The LiteRT file is converted from a copy (S) whose 22 GELU activations are written in basic operations (`ExactGeluA1`), with the constants of the module that JAX built for exact GELU, as the G-4 (7b) failure output printed it. It is still exact GELU, not the tanh form. |
| EmbeddingGemma 2 | The mean-pooled (over the attention mask), L2-normalized text embedding. The script hard-codes the pooling and the normalizing to match `1_Pooling/config.json` and `2_Normalize/config.json` of the local download, as read when the script was planned; only the prompts are read from `config_sentence_transformers.json`. It is written to build no image, audio or video processor, and smoke check 3 tests this at run time. Its match with the vector that `sentence-transformers` would return rests on reading those config files only; no run compares the two. The export includes the pooling and the normalizing. This is text-only use of a multimodal model. |

Both formats take a fixed length of 64 tokens, padded on the right, with an attention mask. A longer sentence is an error.

## Commands

The conversion packages install on Linux only, so these two commands are for Linux (for example under WSL). Set `UV_PROJECT_ENVIRONMENT` to a folder outside the repository first, so that Linux does not overwrite a Windows environment. Run them from the `ml` folder.

Install the packages once, online:

```bash
uv sync --locked --extra conversion
```

Run the smoke checks first. They write no file. They import `litert_torch` and `torchao`, make the first conversion call on a tiny module, load EmbeddingGemma 2 for text only, and encode one made-up string. The encoded output must have length 768, only finite values, and a norm within 0.001 of 1. Loading EmbeddingGemma 2 fails on any missing or mismatched weight outside the unused image and audio parts. Before encoding, the checks print the made-up string's token count and its first two and last token ids, as a reading only.

```bash
uv run --locked --offline --extra conversion python conversion/convert_models.py --smoke
```

Then run the preflight before any full conversion:

```bash
uv run --locked --offline --extra conversion python conversion/convert_models.py --preflight
```

The preflight converts small modules, single layers and both whole models to LiteRT in a temporary folder outside the repository, and writes nothing here. Each model is loaded inside the first probe that needs it, so a model that fails to load fails only the probes that use it, and the small-module probes still run. Each probe states its expected outcome, time limit and memory limit before it runs, and prints its wall time and the process's peak memory after it. The limits only inform: a probe over its limit prints `OVER ENVELOPE` and is not counted as a mismatch. Each probe ends as MATCH, CHANGED or MISMATCH. The preflight exits 0 only if no probe is a MISMATCH. Two probes (the stock exact GELU and `erf` alone) are expected to fail before the fix, and a failure with the 1.19.0 legalization error counts as a MATCH; an expected failure that converts is reported as CHANGED and does not stop the exit from being 0. The unit probes accept an error of at most `ATOL + RTOL * |reference|` with both set to 1e-5 (1e-6 for `exp` and the RMS norm); the layer and whole-model probes use cosine and max-abs bounds; the GELU probe (P-4) compares a-1 with torch's own GELU band by band. It needs no network and reads only the local model folders.

Then convert:

```bash
uv run --locked --offline --extra conversion python conversion/convert_models.py
```

`--offline` limits uv, not the program that it starts. Disconnect the outside network before the smoke checks and the conversion. The preflight does not need this.

## Direct packages

All of these are in the optional `conversion` group of [`pyproject.toml`](../pyproject.toml), each with a Linux marker. They are used only by this folder. The exact versions and file hashes are in [`uv.lock`](../uv.lock).

The licenses and official sources were recorded from the publishers' package information and, for `torch`, its license file. They have not been checked against the installed packages. The `sentence-transformers` and `onnxscript` links were supplied by the project's records, not read from a publisher page.

| Package | Version | License, as the publisher gives it | Official source | Index in the lock | Used for |
|---|---|---|---|---|---|
| `torch` | 2.14.1 (`2.14.1+cpu` in the lock) | BSD-3-Clause style | <https://github.com/pytorch/pytorch> | <https://download.pytorch.org/whl/cpu> | loading the models and `torch.onnx` export |
| `transformers` | 5.24.1 | Apache 2.0 | <https://github.com/huggingface/transformers> | <https://pypi.org/simple> | loading ModernBERT and its tokenizer, and EmbeddingGemma 2's text model and tokenizer |
| `sentence-transformers` | 6.3.0 | Apache-2.0 | <https://github.com/huggingface/sentence-transformers/> | <https://pypi.org/simple> | locked and installed with the extra; not used by the script |
| `safetensors` | 0.8.0 | Apache 2.0 | <https://github.com/huggingface/safetensors> | <https://pypi.org/simple> | reading the weight files |
| `tokenizers` | 0.23.3 | Apache 2.0 | <https://github.com/huggingface/tokenizers> | <https://pypi.org/simple> | tokenizing |
| `onnx` | 1.23.2 | Apache-2.0 | <https://github.com/onnx/onnx> | <https://pypi.org/simple> | ONNX export |
| `onnxscript` | 0.7.2 | MIT | <https://github.com/microsoft/onnxscript> | <https://pypi.org/simple> | ONNX export |
| `onnxruntime` | 1.32.0 | MIT | <https://onnxruntime.ai> (releases: <https://github.com/microsoft/onnxruntime/tags>) | <https://pypi.org/simple> | running the ONNX files |
| `litert-torch` | 0.10.0 | Apache 2.0 | <https://github.com/google-ai-edge/litert-torch> | <https://pypi.org/simple> | LiteRT conversion |
| `ai-edge-litert` (with `model-utils`) | 2.3.0 | Apache 2.0 | <https://developers.google.com/edge/litert> (the package index names no repository) | <https://pypi.org/simple> | running the LiteRT files |
