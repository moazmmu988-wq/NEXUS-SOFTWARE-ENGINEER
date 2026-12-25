"""NEXUS SOFTWARE ENGINEER - local self-directed software engineering system.

The package is split into independent modules with explicit interfaces:

    config      central settings
    logging_setup  logging
    db          SQLite storage (knowledge, sources, training, tasks, lab)
    tokenizer   byte-level BPE trained from scratch
    model       from-scratch Transformer (NumPy) + optional PyTorch backend
    training    training engine, evaluation, checkpoint promotion
    teacher     optional local GGUF teacher over llama.cpp on localhost
    research    licensed-source research engine
    learning    self-directed daily learning loop
    agents      software engineering roles (PM, architect, developer, tester,
                debugger, reviewer) and the project pipeline
    lab         proot-distro Debian lab with command allowlist and limits
    api         FastAPI backend and the Arabic dashboard
"""

__version__ = "1.0.0"
__all__ = ["__version__"]
