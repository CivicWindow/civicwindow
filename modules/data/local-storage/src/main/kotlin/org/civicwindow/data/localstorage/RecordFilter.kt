package org.civicwindow.data.localstorage

// DRAFT (L340 Phase A, part J only). Written, never compiled.
//
// The filter type for the local queries. Only the jurisdiction filter exists. The entity filter (E)
// waits for AI/ML's entity contract and the radius filter (R) stays open (UAI-007); no field for
// either is added here (ruling [PM], T-009r1).
//
// Rules (T-009r1, accepted by the conductor as the team's call; the consumers L246 and L342 can
// still review them):
//   1. A record must match every filter that is set (AND). A filter that is not set does not
//      constrain, so no filter set returns every stored record.
//   2. Jurisdiction match: exact equality of `jurisdictionName` with the stored jurisdiction name.
//      Case-sensitive, no trimming, no partial match.
//   3. The result is in storage order (artifact row id, then item row id).
//   4. No match is an empty list, not an error.
//   5. No network: the filter reads the local database only.

data class RecordFilter(
    /** Null means "not set": the filter does not narrow by jurisdiction. */
    val jurisdictionName: String? = null,
)
