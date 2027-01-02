package org.civicwindow.jurisdictions

/** What kind of place a supported place is. */
enum class PlaceKind {
    CITY,
    STATE
}

/**
 * A supported place.
 *
 * @property key the key that the lookup file gives the place.
 * @property name the name to show.
 * @property kind whether it is a city or a state.
 * @property state the two letters of its state.
 */
data class Place(val key: String, val name: String, val kind: PlaceKind, val state: String)
