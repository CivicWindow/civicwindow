# Civic topic taxonomy

**Status:** Proposed; the current topic set is [civic topic taxonomy v1](civic-topics-v1.md), with thirteen topics. No classifier depends on it yet, and no executable check exists here.

[Examples and source categories for taxonomy v1](civic-topics-v1-examples.md) gives three records for each of the thirteen topics and the source categories that the label rules use.

[Taxonomy v0](civic-topics-v0.md), with nine topics, stays in this folder because the label rules, the label check, the row builder and the test of the interest topics still name it; they move to v1 in pull requests of their own. `ml/labelling/weak_labels.py` reads v0 by default, and `ml/labelling/build_rows.py` accepts only labels made with that exact file, which it checks by sha256. The v0 file is therefore left unchanged, although parts of it are out of date: its status line says that nothing depends on it, and it says that it holds no examples and no category mapping.

Record versioned categories, definitions, examples, ownership and migration rules before classifiers depend on them.
