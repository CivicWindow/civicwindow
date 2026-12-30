# Civic topic taxonomy

**Status:** Proposed; the current topic set is [civic topic taxonomy v1](civic-topics-v1.md), with thirteen topics. The label check, the row builder and the training scripts use its topic ids. No executable check exists in this folder.

[Examples and source categories for taxonomy v1](civic-topics-v1-examples.md) gives three records for each of the thirteen topics and the source categories that the label rules use.

**A record labelled under v0 is unknown for the four topics that v1 adds, not negative.** The old list has no `government_elections`, `courts_justice`, `health` or `business_work`, so its labels say nothing about them. The training code turns each topic that a row does not name into a 0, so in a run with thirteen topics such a record would count as a no for these four.

[Taxonomy v0](civic-topics-v0.md), with nine topics, stays in this folder because the label rules and the test of the interest topics still name it; they move to v1 in pull requests of their own. `ml/labelling/weak_labels.py` reads v0 by default. The label check and the row builder read v1: `ml/labelling/build_rows.py` accepts only labels made with that exact file, which it checks by sha256. The training scripts are fixed to the thirteen topics of v1: `ml/training/synthetic.py` lists them, and the settings files in `ml/training` say `num_labels = 13`. The v0 file is left unchanged, although parts of it are out of date: its status line says that nothing depends on it, and it says that it holds no examples and no category mapping.

Record versioned categories, definitions, examples, ownership and migration rules before classifiers depend on them.
