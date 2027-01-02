# Screen accessibility checklist

**Purpose:** the checks that every ticket with a screen runs on that screen.
**Status:** Proposed. No screen has been checked with this list yet.
**Owner:** Android/Product lead. **Baseline:** `dev` `8d73ca55`. **Ticket:** issue 61. **Related:** [test strategy](TEST_STRATEGY.md), [Software Design Document](../design/SOFTWARE_DESIGN_DOCUMENT.md) section 4.3.

## How to run it

- Run every check on each screen that the ticket changes, in each state the screen has.
- Run it on a physical Android device, not an emulator. The screen reader is TalkBack.
- Record the exact source, the device's model and Android version, and the result of each check. A check that was not run stays visible as not run ([test strategy](TEST_STRATEGY.md)).

## The checks

"Test" means a Compose UI test.

| # | Check | How | It passes when | Source |
|---|---|---|---|---|
| 1 | Labels | TalkBack: swipe through the screen. Test: `assertContentDescriptionEquals`, `assertTextContains` | every control is spoken with what it does; an image that tells something is described; a decorative one is skipped | [Android](https://developer.android.com/guide/topics/ui/accessibility/apps#describe-ui-element); WCAG [1.1.1](https://www.w3.org/TR/WCAG22/#non-text-content) |
| 2 | Role and state | TalkBack: focus each control. Test: `isHeading()` for headings | TalkBack says what kind of control it is and its state, such as on or off; a heading is announced as one | WCAG [4.1.2](https://www.w3.org/TR/WCAG22/#name-role-value), [1.3.1](https://www.w3.org/TR/WCAG22/#info-and-relationships) |
| 3 | Focus order | TalkBack: swipe forward to the end and back | the order keeps the meaning of the screen, every control is reached, and nothing traps the focus | WCAG [2.4.3](https://www.w3.org/TR/WCAG22/#focus-order) |
| 4 | Touch target size | Test: `assertWidthIsAtLeast(48.dp)`, `assertHeightIsAtLeast(48.dp)`; for a control drawn smaller whose touch area Compose widens to 48 dp, `assertTouchWidthIsEqualTo(48.dp)`, `assertTouchHeightIsEqualTo(48.dp)` | every control can be touched in at least 48 by 48 dp | [Android](https://developer.android.com/guide/topics/ui/accessibility/apps#large-controls) |
| 5 | Text contrast | compute from the two colors in the code (below) | at least 4.5:1; at least 3:1 for text of 18 sp or more, or bold text of 14 sp or more | [Android](https://developer.android.com/guide/topics/ui/accessibility/apps#text-visibility); WCAG [1.4.3](https://www.w3.org/TR/WCAG22/#contrast-minimum) |
| 6 | Contrast of controls and icons | the same computation, against what is next to it, for each state | at least 3:1; an inactive control is excepted | WCAG [1.4.11](https://www.w3.org/TR/WCAG22/#non-text-contrast) |
| 7 | Not by color alone | by eye: for everything a color marks, name the other sign (words, icon or shape) | source text and model inference, uncertainty, the five refresh states, errors and selection are each told apart without color | WCAG [1.4.1](https://www.w3.org/TR/WCAG22/#use-of-color); design section 4.3 |
| 8 | Large text | set the phone's largest font size (200% from Android 14). Test: `DeviceConfigurationOverride.FontScale(2f)` | no text is cut off or overlaps, and every control can still be reached, by scrolling if needed | [Android 14](https://developer.android.com/about/versions/14/features#non-linear-font-scaling); WCAG [1.4.4](https://www.w3.org/TR/WCAG22/#resize-text) |
| 9 | Changes are spoken | TalkBack: refresh, save or delete, and cause a failure or an empty result | TalkBack says the result without the focus being moved to it | WCAG [4.1.3](https://www.w3.org/TR/WCAG22/#status-messages) |
| 10 | Errors in words | enter something that the screen rejects | the screen names the field and says in text why, and TalkBack reads it | WCAG [3.3.1](https://www.w3.org/TR/WCAG22/#error-identification) |

WCAG 2.2 is written for web pages; this list borrows its criteria. The large-text sizes of check 5 are Android's, in sp; WCAG 1.4.3 counts in points. The sources were read on 2027-01-02.

## How contrast is computed

The ratio is (L1 + 0.05) / (L2 + 0.05), where L1 is the [relative luminance](https://www.w3.org/TR/WCAG22/#dfn-relative-luminance) of the lighter color and L2 that of the darker one. Judging by eye is not a measurement.

Open, because the repository names no tool for either:

- measuring contrast from what the phone shows, for example with the Accessibility Scanner app;
- Compose's automated checks in a UI test (`enableAccessibilityChecks()`, from Compose 1.8.0), which look at contrast, touch target size and traversal order. They need the `ui-test-junit4-accessibility` library, which the version catalog does not hold ([Compose accessibility testing](https://developer.android.com/develop/ui/compose/accessibility/testing#checks)).

## Lint

Run `./gradlew lintDebug` from the repository root: each Android project runs its own lint. It must pass, but **a pass does not show that a screen is accessible**:

- the built-in accessibility checks that read resource files (`ContentDescription`, `LabelFor`, `KeyboardInaccessibleWidget`) find no layout here, because the screens are written in Compose;
- those that read Kotlin (`AccessibilityFocus`, `AccessibilityScrollActions`, `AccessibilityWindowStateChangedEvent`, `ClickableViewAccessibility`, `GetContentDescriptionOverride`) are about Android `View` classes, not composables ([lint check list](https://googlesamples.github.io/android-custom-lint-rules/checks/categories.md.html));
- none of the checks that the libraries add, Compose's included, concerns accessibility (read in the report that a local `lintDebug` wrote for `app` on 2027-01-02).

## Not decided here

The design leaves the accessibility states, screen sizes and orientations open. This list does not decide them.
