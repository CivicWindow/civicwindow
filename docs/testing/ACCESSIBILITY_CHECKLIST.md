# Android Accessibility & TalkBack Checklist

Every screen ticket (starting with L227–L231 and audited in L233) must pass this checklist before merging into `role/android`.

## 1. Labels & Content Descriptions
- [ ] Every meaningful icon, image, and icon-only button has a clear, concise `contentDescription`.
- [ ] Purely decorative graphics use `contentDescription = null`.
- [ ] Form fields and controls have descriptive labels (not just hint/placeholder text).

## 2. Touch Target Size
- [ ] Every interactive element (buttons, chips, list rows, icon buttons) meets the minimum **48dp × 48dp** touch target size.
- [ ] Adjacent touch targets have enough spacing to avoid accidental taps.

## 3. Color Contrast
- [ ] Normal body text has at least a **4.5:1** contrast ratio against its background.
- [ ] Large text (18sp+ or 14sp+ bold) and essential UI components/icons have at least a **3:1** contrast ratio.
- [ ] Information is not conveyed by color alone (paired with text, icons, or shape).

## 4. Focus Order & Navigation
- [ ] Swiping right with TalkBack moves focus in a logical reading order (top-to-bottom, start-to-end).
- [ ] No keyboard/TalkBack focus traps exist; modal dialogs and sheets trap focus until dismissed and return focus to the trigger.
- [ ] Related elements (e.g., card title + subtitle + status) are grouped cleanly where appropriate (`Modifier.semantics(mergeDescendants = true)`).

## 5. TalkBack Announcements & Roles
- [ ] Controls announce their role (button, checkbox, tab, heading) and state (selected, checked, disabled, expanded).
- [ ] Headings are marked with `Modifier.semantics { heading() }` for quick TalkBack navigation.
- [ ] State changes (errors, loading completion, confirmations) are announced via `liveRegion` or clear focus movement.

## 6. Text Scaling (Dynamic Type)
- [ ] UI remains readable and usable at **130%** and **200%** system font sizes.
- [ ] Text does not clip, overlap, or get cut off behind fixed-height containers or buttons.
- [ ] Primary actions remain reachable via scrolling when text is enlarged.

## 7. Orientation & Display Scaling
- [ ] Layout remains functional at larger system display sizes without horizontal clipping.
- [ ] Interactive flows work cleanly across standard phone screen sizes.

## 8. Error Handling & Recovery
- [ ] Validation errors explain what went wrong and how to fix it in plain text.
- [ ] Error states are programmatically associated with the relevant input field or announced to TalkBack.

## 9. Automated Verification
- [ ] `./gradlew :app:lintDebug --no-configuration-cache` reports zero accessibility errors on the screen.
- [ ] Compose UI tests assert key semantics (`onNodeWithContentDescription`, `assertIsEnabled`, state assertions) where applicable.

## Verification Notes (Per Ticket)
- **Tested on:** *(Emulator/Device API level)*
- **TalkBack enabled:** Yes / No
- **Font scale tested:** 100% / 130% / 200%
- **Exceptions / follow-ups:** *(Link issue if any)*