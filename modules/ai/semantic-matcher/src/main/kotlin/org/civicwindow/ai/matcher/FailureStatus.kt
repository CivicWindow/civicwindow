package org.civicwindow.ai.matcher

import org.civicwindow.ai.runtime.ModelRuntimeException
import org.civicwindow.contracts.ml.ResultStatus

/**
 * The result status for a failure to load (the ML result contract). Only the type of a
 * failure is used; no message is logged or copied, so no interest text can leak through one.
 */
internal fun statusOf(error: ModelRuntimeException): ResultStatus =
    when (error) {
        is ModelRuntimeException.InvalidModelId,
        is ModelRuntimeException.NoManifestEntry,
        is ModelRuntimeException.ModelFileMissing,
        is ModelRuntimeException.InvalidModelPath,
        -> ResultStatus.MODEL_MISSING
        is ModelRuntimeException.IncompatibleModel -> ResultStatus.MODEL_INCOMPATIBLE
        is ModelRuntimeException.SizeMismatch,
        is ModelRuntimeException.HashMismatch,
        -> ResultStatus.MODEL_HASH_MISMATCH
        is ModelRuntimeException.ManifestUnavailable,
        is ModelRuntimeException.LoadFailed,
        is ModelRuntimeException.UnloadFailed,
        -> ResultStatus.MODEL_LOAD_FAILED
        is ModelRuntimeException.BadInput -> ResultStatus.INPUT_INVALID
        is ModelRuntimeException.ModelNotLoaded,
        is ModelRuntimeException.RunFailed,
        -> ResultStatus.INFERENCE_FAILED
    }

/**
 * The result status for a failure of a run. The model is loaded then, so only a run status is
 * possible, whatever the engine threw.
 */
internal fun runStatusOf(error: ModelRuntimeException): ResultStatus =
    if (error is ModelRuntimeException.BadInput) {
        ResultStatus.INPUT_INVALID
    } else {
        ResultStatus.INFERENCE_FAILED
    }
