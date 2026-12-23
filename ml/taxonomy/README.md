# Civic topic taxonomy

**Status:** Proposed; the draft topic set is [civic topic taxonomy v0](civic-topics-v0.md). No classifier depends on it yet, and no executable check exists here.

The status line in that file says that nothing depends on it yet, which is out of date: `ml/labelling/weak_labels.py` reads it by default, and `ml/labelling/build_rows.py` accepts only labels made with this exact version, which it checks by sha256.

[Examples and source categories for taxonomy v0](civic-topics-v0-examples.md) gives three records for each of the nine topics and the source categories that the label rules use. Where the v0 file says that it holds no examples, uses no records and has no category mapping, that is out of date too. The v0 file is left unchanged, because its sha256 is checked.

Record versioned categories, definitions, examples, ownership and migration rules before classifiers depend on them.
