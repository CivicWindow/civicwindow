# Civic topic taxonomy

**Status:** Proposed; the draft topic set is [civic topic taxonomy v0](civic-topics-v0.md). No classifier depends on it yet, and no executable check exists here.

The status line in that file says that nothing depends on it yet, which is out of date: `ml/labelling/weak_labels.py` reads it by default, and `ml/labelling/build_rows.py` accepts only labels made with this exact version, which it checks by sha256.

Record versioned categories, definitions, examples, ownership and migration rules before classifiers depend on them.
