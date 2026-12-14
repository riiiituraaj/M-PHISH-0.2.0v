"""Per-process model execution. Experimental scores are diagnostic only."""

import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import BoundedSemaphore
from typing import Literal

import numpy as np
from pydantic import Field

from ...contracts import StrictModel
from .model import Prediction, get_threat_model
from .page_features import trusted_counts
from .url_cnn import get_url_cnn


class Run(StrictModel):
    schema_version: Literal["analyzer-1"] = "analyzer-1"
    analyzer: str
    version: str
    scope: str
    status: Literal["available", "partial", "unavailable", "disabled", "research", "failed"]
    duration_ms: float = Field(ge=0, allow_inf_nan=False)
    evidence_ids: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    calibration: str | None = None
    error_category: str | None = None
    artifact_sha256: str | None = None
    threshold_distance: float | None = None


def select_warning_model(linear: Prediction, cnn: Prediction) -> Prediction:
    """One shared warning floor. Prefer the richer observation model for ties."""
    for pred in (linear, cnn):
        if (
            pred.threshold is not None
            and pred.calibrated_probability is not None
            and pred.calibrated_probability >= pred.threshold
        ):
            return pred
    return linear if linear.calibrated_probability is not None else cnn


# Nonblocking admission bounds work even if a native numerical operation outlives
# the caller's deadline. RQ has a separate process-level job timeout.
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hostname")
_slot = BoundedSemaphore(1)


def _predict(host, counts=None):
    model = get_url_cnn()
    if model.artifact is None:
        return Prediction(reason="Hostname model unavailable."), "unavailable", "artifact", None
    if len(host) > model.artifact["max_length"] or host.replace(".", "").isdigit():
        return (
            Prediction(reason="Outside supported model input range."),
            "unavailable",
            "out_of_distribution",
            model.sha256,
        )
    with np.errstate(all="raise", under="ignore"):
        prediction = model.predict_hostname(host, page_counts=counts)
    if prediction.availability != "available":
        return prediction, "unavailable", "input", model.sha256
    return prediction, "research" if model.ungated else "available", None, model.sha256


def bounded_prediction(host, timeout=2.0, *, counts=None):
    if not os.getenv("ML_CNN_ARTIFACT_PATH"):
        return Prediction(reason="Hostname model disabled."), "disabled", None, None
    error = "capacity"
    if _slot.acquire(blocking=False):
        try:
            future = (
                _pool.submit(_predict, host, counts)
                if counts is not None
                else _pool.submit(_predict, host)
            )
        except RuntimeError:
            _slot.release()
            error = "shutdown"
        else:
            future.add_done_callback(lambda _: _slot.release())
            try:
                return future.result(timeout=timeout)
            except TimeoutError:
                error = "timeout"
            except (ArithmeticError, TypeError, ValueError, KeyError, IndexError, RuntimeError):
                error = "inference"
    return Prediction(reason="Hostname prediction unavailable."), "failed", error, None


def elapsed(start):
    return round((time.perf_counter() - start) * 1000, 3)


def infer(host, features, domain, page, context):
    start = time.perf_counter()
    error = None
    try:
        model = get_threat_model()
        with np.errstate(all="raise", under="ignore"):
            linear = model.predict_multimodal(
                features, domain_analysis=domain, page_analysis=page, context=context
            )
        if model.artifact is None and os.getenv("ML_ARTIFACT_PATH"):
            linear = replace(linear, reason="Observation model unavailable.")
            error = "artifact"
    except (ArithmeticError, TypeError, ValueError, KeyError, IndexError):
        linear = Prediction(reason="Observation prediction unavailable.")
        error = "inference"
    runs = [
        Run(
            analyzer="multimodal",
            version=linear.model_version,
            scope="observations",
            status=linear.availability if os.getenv("ML_ARTIFACT_PATH") else "disabled",
            duration_ms=elapsed(start),
            error_category=error,
            calibration=linear.calibration_method,
            limitations=[linear.reason]
            if linear.reason
            else ["Validated observation patterns only."],
        )
    ]
    start = time.perf_counter()
    cnn, state, error, sha = bounded_prediction(host, counts=trusted_counts(page, host))
    runs.append(
        Run(
            analyzer="url_cnn",
            version=cnn.model_version,
            scope="hostname and passive page structure"
            if cnn.model_name == "dual-page-cnn"
            else "hostname",
            status=state,
            duration_ms=elapsed(start),
            calibration=cnn.calibration_method,
            limitations=[cnn.reason]
            if cnn.reason
            else ["Hostname patterns cannot verify ownership."],
            error_category=error,
            artifact_sha256=sha,
        )
    )
    for run, pred in zip(runs, (linear, cnn), strict=True):
        if pred.threshold is not None and pred.calibrated_probability is not None:
            run.threshold_distance = round(abs(pred.calibrated_probability - pred.threshold), 6)
    selected = select_warning_model(linear, cnn if state == "available" else Prediction())
    return linear, cnn, selected, runs
