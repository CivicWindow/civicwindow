# Model conversion record, version 0

**State:** One full conversion run on a desktop computer. No converted file has been run on a phone yet. No model is chosen for the app by this record.

Two candidate models were converted to ONNX and to LiteRT with [`ml/conversion/convert_models.py`](../../ml/conversion/convert_models.py). [Its README](../../ml/conversion/README.md) explains the two formats, the compared outputs and the commands.

## Source models

| | ModernBERT Base | EmbeddingGemma 2, text only |
|---|---|---|
| Meant for | classification | semantic matching |
| Repository | `answerdotai/ModernBERT-base` | `google/embeddinggemma-2` |
| Revision | `8949b909ec900327062f0ebf497f51aef5e6f0c8` | `f9972ac22e696a105c482202646979e33e4b5a1e` |
| Licence, as the publisher gives it | Apache 2.0 | Apache 2.0 on the model card. The card also links to the Gemma 4 licence page and the Gemma Prohibited Use Policy |
| Licence pages read by, and when | an AI model, on 2026-12-18 | an AI model, on 2026-12-18 |
| Result of that reading | The card gives Apache 2.0 for the architectures, the weights and the code. No term conflicts with this project's use | The card gives Apache 2.0. Its licence link leads to a page with the standard Apache 2.0 text, and the reader found no added term. That was a reading, not a comparison by machine. No term conflicts with this project's use |
| Licence accepted by, and when | the project's AI/ML lead, on 2026-12-18 | the project's AI/ML lead, on 2026-12-18 |

**The Gemma Prohibited Use Policy.** The model card of EmbeddingGemma 2 says: "Deployments must adhere to the Gemma Prohibited Use Policy." The policy, last modified on 2024-02-21, doesn't say whether it covers this model, so this project treats it as if it does. Nothing in it conflicts with sorting and matching titles of public records. Among other things, it forbids tracking people without their consent, inferring sensitive or private information about them without the consents the law requires, automated decisions that affect their rights or well-being, and misleading claims about what the model can do.

**If the app ships a converted or fine-tuned model,** it needs the licence text, a notice that the files were changed, and the original notices. Converting and testing asks nothing more. The top-level file lists of both models show no LICENSE or NOTICE file.

### Source files

| Model | File | SHA-256 | Where the hash comes from |
|---|---|---|---|
| ModernBERT Base | `config.json` | `1609d59e627c33eaed524b4f01e546d42e84190a079a5a5ded84b212c41c324f` | computed on the downloaded copy, 2026-12-01 |
| ModernBERT Base | `tokenizer.json` | `9fd55248d51d33976b324fc11592e28071da7d41e0e9401dfb7082e30574b7b1` | computed on the downloaded copy, 2026-12-01 |
| ModernBERT Base | `tokenizer_config.json` | `3cd2017ff46d0a527e5d39cae39272eccfa1f19bb9f89b05d166aab2e38354e2` | computed on the downloaded copy, 2026-12-01 |
| ModernBERT Base | `special_tokens_map.json` | `ea97ecdbcc73713039d8d64dbb05e3689495c96657fbd9a18f5bed381be81049` | computed on the downloaded copy, 2026-12-01 |
| ModernBERT Base | `model.safetensors` | `340ac08b74eef0d7bdec2d7981a6a3d4249bf0e6aab60634b72ad02c2b8023a9` | publisher's value |
| EmbeddingGemma 2 | `.gitattributes` | `bcdccfaa66bc1240c7192dbd374cfb39b695bb1d8ff6b7ce0113aa5e9ac21a44` | computed on the downloaded copy, 2026-12-01 |
| EmbeddingGemma 2 | `1_Pooling/config.json` | `8759bdf7c77efc7df7723f64856a593c8943b71ee38baf2a88771fbaf78438f9` | computed on the downloaded copy, 2026-12-01 |
| EmbeddingGemma 2 | `2_Normalize/config.json` | `cdb09dfca347a56aa2d691744e38d5ad3c7cbc2834e7181272b9a15328b82524` | computed on the downloaded copy, 2026-12-01 |
| EmbeddingGemma 2 | `README.md` | `2c058c304c68221f1de80979594036eff3972b2bce686bb7b0f43621a6b0b011` | computed on the downloaded copy, 2026-12-01 |
| EmbeddingGemma 2 | `chat_template.jinja` | `4b852efc0b9960283e735363331e6f325b33bc74bdbaa076f595bc4e9b94d85e` | computed on the downloaded copy, 2026-12-01 |
| EmbeddingGemma 2 | `config.json` | `b8f1e9931b57fbc054acdb445c41765d55b0074c58d145fa82839941ad1b5bb3` | computed on the downloaded copy, 2026-12-01 |
| EmbeddingGemma 2 | `config_sentence_transformers.json` | `031e56a498d33c349ab489a21885bcfe25b4fcba841149dc99e1e90d4a7c28f5` | computed on the downloaded copy, 2026-12-01 |
| EmbeddingGemma 2 | `model.safetensors` | `197a32965d4b1105faf060417baa899e193fb73cd401f42ec9295234d5553d79` | publisher's value |
| EmbeddingGemma 2 | `modules.json` | `3d02572a0455b832de67fb8e63a54981bc7e8b46e337c95e917bd8122a533bfd` | computed on the downloaded copy, 2026-12-01 |
| EmbeddingGemma 2 | `preprocessor_config.json` | `ea2ae257e901064abdd98dceb19f2b0da06af600bed15e0f99f5c85c37ee9d78` | computed on the downloaded copy, 2026-12-01 |
| EmbeddingGemma 2 | `processor_config.json` | `168f6a08522f3ce5dea596d94d003af2fd691742d4f41fe1f9d8cce76bfbf69c` | computed on the downloaded copy, 2026-12-01 |
| EmbeddingGemma 2 | `sentence_bert_config.json` | `b1bcd9f2dce3ae863b359e87d0710b5dbc3314a59ecb4e2f97c7778fc8e4b228` | computed on the downloaded copy, 2026-12-01 |
| EmbeddingGemma 2 | `tokenizer.json` | `4d777ef5bdc1aa36227abdfb77c3e49e7b9c892d16e1b6bda41c393504828be4` | publisher's value |
| EmbeddingGemma 2 | `tokenizer.model` | `e594c8a90eb08d8bda498ff4747977dc827ae0c3c56b5c0d41a605a22d02ef03` | publisher's value |
| EmbeddingGemma 2 | `tokenizer_config.json` | `17bd5d6e9364ca49a534e1502076593317c298d4a663623091ed45388f004874` | computed on the downloaded copy, 2026-12-01 |

## Converted files

| Model | Format | File | Size in bytes | SHA-256 |
|---|---|---|---|---|
| ModernBERT Base | LiteRT | `ModernBERT-base/litert/model.tflite` | 597,366,852 | `7a4d3d9d34e2ed242a5c62a6f2c718fb6ac2607d496ffef3da27116060e9c236` |
| ModernBERT Base | ONNX | `ModernBERT-base/onnx/model.onnx` | 1,881,700 | `e6bf223cdb9ee1440666ea4f48bffcf130b668f54bc96056211daf53efa37a08` |
| ModernBERT Base | ONNX | `ModernBERT-base/onnx/model.onnx.data` | 596,783,104 | `c81b208e58c86ecc160336ae75b7d835131fa41e5edbe861b0bb5daf5e6a4721` |
| EmbeddingGemma 2 | LiteRT | `embeddinggemma-2/litert/model.tflite` | 1,087,822,240 | `8b8aa38eebb9ccfe5705db49002ef3c2a142d57708f05905ab5ffb370219bf95` |
| EmbeddingGemma 2 | ONNX | `embeddinggemma-2/onnx/model.onnx` | 7,690,443 | `5f27e399ac8886e03670bf6e7aee1d7c971be8ec6e7834c711e747b351a90002` |
| EmbeddingGemma 2 | ONNX | `embeddinggemma-2/onnx/model.onnx.data` | 1,084,128,256 | `a4d781c56400141b7a8433f07fc2d749c02f0a40fa58e6bd999bf3fbd15f9d47` |

File names are relative to the output folder of the run. The SHA-256 values are the ones printed in the run's log; the files were not hashed again. The sizes were read from the files after the run.

The output vector has 768 values for both models and in both formats.

In the run recorded below, loading ModernBERT Base printed a report of weights in the file that the loaded model didn't use: `head.dense.weight`, `decoder.bias` and `head.norm.weight`. They belong to the head that predicts masked words. The converted model is the encoder without that head, so this is expected. The report showed no weight as missing.

## The run

| | |
|---|---|
| Date (UTC) | 2026-12-16T23:46:32Z |
| Result | 45 of 45 scored checks passed. The person who ran it reported exit code 0 and that the computer was offline. The log shows neither |
| Wall time and peak memory, whole run | 657.1 s, 6634 MB |
| System | Linux 6.18.58.1-microsoft-standard-WSL2 x86_64 |
| Python, uv and package versions | Python 3.12.16. uv: not recorded. Packages: ai-edge-litert 2.3.0, jax 0.12.1, jaxlib 0.12.1, litert-torch 0.10.0, onnx 1.23.2, onnxruntime 1.32.0, onnxscript 0.7.2, safetensors 0.8.0, sentence-transformers 6.3.0, tokenizers 0.23.3, torch 2.14.1+cpu, torchao 0.18.0, transformers 5.24.1 |
| Commit | not recorded in the run's log. The run is taken to have used the script with the Git blob id `8e6f3c6e080907e16d0f0aa507bc988d0ccc8296`. This is inferred, not recorded. The script has changed since that run: comments, printed texts, the load calls and one small torch call before the first large one |

## How a second run is compared

A second run of the script is compared with this record.

| What | Compared with | Must be |
|---|---|---|
| Model revisions | "Source models" | the same |
| SHA-256 of each source file | "Source files" | the same |
| Length of the output vector | 768, both models, both formats | the same |
| Scored checks | 45 | 45 of 45 passed |
| Size and SHA-256 of each converted file | "Converted files" | the same, or written down and explained |

A converted file with another size or SHA-256 is written down and explained. It isn't a failure by itself.

## A test result and its cause

The test of the replacement GELU formula, ml/tests/test_gelu_a1.py, failed once, on 2026-12-15. Between 1 and 2 the error was 1.60e-05, where about 3.2e-07 was allowed. The cause was found on 2026-12-23: a process's first call into torch's math library (Intel MKL), made by many threads at once, can compute the share of one or two threads in low accuracy. The test's calculation, run in new processes, failed in 7 of 60, and in 2 of 60 in a second run. With one call on a single element before it, it failed in none of 60. This was measured on one computer, and what happens inside the library was not seen. The converted files do not run torch. The test and the conversion script now make that one-element call first; no limit of the test was changed.

## Conversion packages

These are the direct packages of the optional `conversion` extra in `ml/pyproject.toml`. They are used only in `ml/`. The README of the conversion folder gives each one's licence and official source.

| Package | Version |
|---|---|
| `torch` | 2.14.1 (`2.14.1+cpu` in the lock) |
| `transformers` | 5.24.1 |
| `sentence-transformers` | 6.3.0 |
| `safetensors` | 0.8.0 |
| `tokenizers` | 0.23.3 |
| `onnx` | 1.23.2 |
| `onnxscript` | 0.7.2 |
| `onnxruntime` | 1.32.0 |
| `litert-torch` | 0.10.0 |
| `ai-edge-litert` (with `model-utils`) | 2.3.0 |

## Open points

- The converted files haven't been run on a phone, so size, speed and memory there are not known.
- The reading of the licence pages was not legal advice. The Gemma Terms of Use and the page "Intended use statement" were not read.
- The version of uv that ran the conversion is not recorded in the run's log.
- The commit that the run used is not recorded in the run's log. The row "Commit" in the table "The run" says which script it is taken to be.
- The fault in torch's math library is still there. The test and the script make one small call first so as not to meet it; the script has been run with that call ([cross-test](../testing/CROSS_TEST_MONTH_1.md), section 2). Whether an exporter computed a constant in a faulty first call and wrote it into a converted file was not looked at.
