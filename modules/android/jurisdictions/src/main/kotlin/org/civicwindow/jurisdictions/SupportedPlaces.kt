package org.civicwindow.jurisdictions

/**
 * A fixture list of the supported places: the eleven jurisdictions of
 * `connectors/registry/zip_lookup.json`, in the file's order. Screen 2 is to show it until the app
 * reads the file.
 */
val SUPPORTED_PLACES: List<Place> = listOf(
    Place("austin-tx", "Austin", PlaceKind.CITY, "TX"),
    Place("charlotte-nc", "Charlotte", PlaceKind.CITY, "NC"),
    Place("florida", "Florida", PlaceKind.STATE, "FL"),
    Place("georgia", "Georgia", PlaceKind.STATE, "GA"),
    Place("houston-tx", "Houston", PlaceKind.CITY, "TX"),
    Place("madison-wi", "Madison", PlaceKind.CITY, "WI"),
    Place("north-carolina", "North Carolina", PlaceKind.STATE, "NC"),
    Place("seattle-wa", "Seattle", PlaceKind.CITY, "WA"),
    Place("texas", "Texas", PlaceKind.STATE, "TX"),
    Place("washington", "Washington", PlaceKind.STATE, "WA"),
    Place("wisconsin", "Wisconsin", PlaceKind.STATE, "WI")
)
