"""Comparaciones en la intersección de celdas realmente disponibles."""
import numpy as np

from .core import Layer, Status


def differences(predicted: Layer, actual: Layer):
    if predicted.values.shape != actual.values.shape:
        raise ValueError("Las cuadrículas comparadas deben coincidir")
    status = np.where(actual.status == Status.PRESENT, predicted.status, actual.status).astype(np.uint8)
    valid = status == Status.PRESENT
    values = np.zeros(status.shape, dtype=np.int16)
    values[valid] = predicted.values[valid].astype(np.int16) - actual.values[valid].astype(np.int16)
    return Layer(values, status)


def statistics(delta):
    db = delta.values[delta.status == Status.PRESENT]
    if db.size == 0:
        return {"n": 0, "total": delta.values.size}
    absolute = np.abs(db)
    return {"n": int(db.size), "total": delta.values.size, "exact": int((db == 0).sum()),
            "within1": int((absolute <= 1).sum()), "mae": float(absolute.mean()),
            "max": int(absolute.max()), "bias": float(db.mean())}
