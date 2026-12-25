"""Training package.

Submodules are imported directly (``from nexus.training.engine import
TrainingEngine``) so that importing the corpus helpers never pulls in NumPy:
the knowledge base must work on a phone where NumPy is broken.
"""
__all__ = ["corpus", "engine", "evaluate"]
