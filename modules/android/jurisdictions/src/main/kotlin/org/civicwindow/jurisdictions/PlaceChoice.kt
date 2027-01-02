package org.civicwindow.jurisdictions

/**
 * The user's choice among a list of places.
 *
 * @property places the places that can be chosen, in the order to show them.
 * @property chosenKeys the keys of the chosen places, each the key of a place on the list.
 * @throws IllegalArgumentException if [chosenKeys] holds a key that no place has.
 */
data class PlaceChoice(val places: List<Place>, val chosenKeys: Set<String> = emptySet()) {
    init {
        require(chosenKeys.all { key -> places.any { it.key == key } }) {
            "A chosen key is of no place on the list."
        }
    }

    /** The chosen places, in the order of [places]. */
    val chosen: List<Place>
        get() = places.filter { it.key in chosenKeys }

    /** Returns this choice with the place of [key] chosen; a key of no place changes nothing. */
    fun choose(key: String): PlaceChoice =
        if (places.any { it.key == key }) copy(chosenKeys = chosenKeys + key) else this

    /** Returns this choice with [key] taken back; a key that isn't chosen changes nothing. */
    fun takeBack(key: String): PlaceChoice = copy(chosenKeys = chosenKeys - key)

    /** Returns this choice as it is: a denied location permission takes nothing from it. */
    fun afterLocationDenied(): PlaceChoice = this
}
