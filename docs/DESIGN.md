# How Arzi's interface is designed (v0.6, phase 16)

Two people use Arzi. The district's grievance officer works through a queue for a whole shift: reading, deciding,
writing to citizens. The citizen is on a phone, often in Hindi, sometimes in a hurry or in danger. So the console is
a register to work through, not a dashboard to look at, and the citizen app asks for one thing at a time. Hindi is set
with the same care as English. Dark is the default because officers keep the console open all day.

## Principles

1. **Colour has a meaning, or it is not used.**
   - Saffron: a person is needed (review, past the time limit, due soon), and the main action.
   - Red: an emergency, or P0.
   - Green ("leaf"): resolved, confirmed or verified.
   - Steel blue: information, links and charts.
   - Everything else uses the ink and paper tones.
2. **A dot marks a state.** Neutral labels have no dot. No label sits in a pill or a badge.
3. **Sentences, not tiles.** The queue and analytics open with one paragraph that a nodal officer could read out at a
   morning meeting. The numbers sit inside that paragraph, and only the ones that need a person are saffron.
4. **Navigation is in words.** The only buttons without a word on them are the citizen app's back arrow and the
   stop square while recording; both have spoken labels for screen readers. Icons appear only where they say
   something faster than words: microphone, phone, warning, lock, search.
5. **Both languages are part of the design.** Every console page shows its Hindi title beside the English one. The
   citizen app opens in Hindi, and English is one tap away.
6. **Codes look like codes.** Ticket numbers, issue ids and rule ids are in a monospaced face, because people read
   them out over the phone. Numbers that people compare use tabular figures in the text face.
7. **Nothing is decoration.** There are no gradients, no glass, no shadows under sections, no ALL-CAPS labels and no
   middle-dot strings. Rules and space separate sections. Only things that float are lifted: the side rail,
   pop-overs and toasts.

## Tokens

Console (`frontend/console/src/styles.css`). Contrast is measured against `ink`; WCAG AA for body text is 4.5:1.

| Token | Hex | Use | Contrast |
| --- | --- | --- | --- |
| ink | `#0f1724` | page | |
| spine | `#0b121d` | side navigation | |
| sheet, sheet-2 | `#142032`, `#1a283d` | lifted panels, the row under the pointer | |
| rule, rule-2 | `#223149`, `#31435f` | hairlines, table heads | |
| paper | `#ece6d8` | main text | 14.5:1 |
| graphite | `#a5adbd` | secondary text | 8.0:1 |
| dim | `#7d899d` | tertiary text | 5.1:1 (4.6:1 on sheet) |
| saffron | `#e9a23b` | needs a person; main action | 8.3:1 |
| red | `#ef6351` | emergency, P0 | 5.6:1 |
| leaf | `#74c095` | resolved, confirmed | 8.3:1 |
| steel | `#8db6de` | information, links, charts | 8.5:1 |

The citizen app (`frontend/citizen/src/styles.css`) uses the same palette. Its colours are a little warmer and its
type is larger, for phones held at arm's length. Its tertiary text is lighter (`#8692a5`), so that it passes on the
lighter panels too. In the console, `sheet-2` carries only `paper` text (a selected segment, toasts), so tertiary
text never sits on it.

**Type.** All fonts are bundled, so both apps work without internet (map tiles excepted).

| Typeface | Used for |
| --- | --- |
| Tiro Devanagari Hindi | page titles in English and Hindi, the briefing paragraphs, the login statement |
| IBM Plex Sans and Plex Sans Devanagari | everything else, with tabular figures in tables |
| IBM Plex Mono | codes only |

**Priority.** A short bar and the level in the priority's colour: P0 red, P1 saffron, P2 paper, P3 dim. When an issue
has been raised for being left past its time limit, a line under the level says so.

## Layout

**Console.** A 224 px spine holds the navigation, with counts, and who is signed in. Above the page, a 52 px bar holds
the path, whether the AI is on, and the account. Each page has a main column. Where it helps, a 280 px rail beside it
lists what waits for a person. Smaller screens:

- Below 1180 px, the rail moves under the main column.
- Below 880 px, the spine becomes a navigation bar that scrolls sideways, and wide tables scroll sideways instead of
  squeezing their columns.

**Citizen app.** One column. On a 390 × 844 phone, before any complaint is filed, the whole home screen fits without
scrolling, emergency numbers included. The large button to speak comes first; typing, a photo of a written letter
and tracking follow as a plain list.

## Motion

Motion only answers an action: a sheet rises when it opens, a toast slides in, a button presses in. A dot blinks
while the microphone is recording, and a ring turns while the app waits for the server. With reduced motion set on
the device, all of these are off.

## Not redesigned, on purpose

The partner portal (`/partner/`) keeps its own look. It stands in for another department's system, so it should not
look like part of Arzi.
