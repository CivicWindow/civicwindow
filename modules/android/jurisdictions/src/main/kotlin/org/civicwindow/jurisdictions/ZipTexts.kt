package org.civicwindow.jurisdictions

/**
 * The three texts of the ZIP lookup file, which a screen shows once, word for word.
 *
 * @property limits the file's sentence on what the match can miss.
 * @property notice the file's notice about its source.
 * @property credits the credit line of each source file.
 */
data class ZipTexts(val limits: String, val notice: String, val credits: List<String>)
