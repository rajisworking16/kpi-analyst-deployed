"""Metric catalogue: validated definitions loaded from catalogue/metrics.yaml."""

from app.catalogue.loader import load_catalogue
from app.catalogue.models import Catalogue, Dimension, Metric

__all__ = ["Catalogue", "Dimension", "Metric", "load_catalogue"]
