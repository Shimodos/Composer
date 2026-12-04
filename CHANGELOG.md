# Changelog

## a0.011

### Camera
- **Flip the camera** across X or Y, or half way round Z: it moves to the other side and
  looks at the same point at the same angle, a view from there rather than a mirrored
  picture. The axis goes through the camera's pivot (the point it looks at: its target,
  or the point at its target distance) or through the pivot of the selected object. A
  camera with a target takes it along; across X or Y the roll and the sideways shift and
  tilt of the lens turn the other way. One undo step.

### Panel
- Buttons take a click anywhere on them: in 3ds Max 2021 - 2024 (Qt 5.15) a click near the
  edge of a styled button was lost.

## a0.010

### Panel
- **Whole frame** and **Render review** fold away: a click on the heading shows or hides
  the block. Both start folded, so the panel is short until they are needed; what was left
  open is open next time.

## a0.009

### Mirror
- **Mirror the viewport**: the shot flipped left to right over the viewport, with the
  grids, the crop and the pins of a review flipped with it. A picture for looking at the
  composition afresh: the mouse still works in the real view.
- **Mirror the render**: a window with the rendered picture flipped, read from the frame
  buffer of Corona (or of V-Ray; else the last render of 3ds Max) and refreshed while it is
  open. The V-Ray path follows its documentation and has not been tried.
- **Gamma** for both, 2.2 by default: 3ds Max hands these pictures out without the display
  gamma.

### Panel
- Number fields have the panel's own minus and plus buttons in place of Qt's arrows.
- The panel is at least 310 pixels wide.

## a0.008

### Render review
- **What a review is about.** By default it is the picture as a whole; presets narrow it to
  the composition, the decor, the lighting, the materials and colour, or the realism.
- **Your own wishes.** A text field for what to look at and what to leave alone; it is sent
  with the picture.
- **A part of the picture.** *Picture…* opens the render; drag a frame on it and the review
  is about that part only. The window stays open next to the panel and scales with its size.
- **Issues and pins are linked**: a click on an issue picks its pin on the viewport, a click
  on a pin picks the issue in the panel.
- **Save…** writes a review as a text file, with the picture and its pins next to it. The
  folder chosen away from the renders is remembered.
- The language of a review follows the language of the panel.
- The first review against a live service was made (Claude); the other services are still
  only checked against stand-ins.

### Grids
- **The crop can be moved**: drag its outline on the viewport; *Centre* puts it back.

### Panel
- Text size, apart for the panel and for the text of a review (*Aa* in the title bar).
- Languages are shown as codes (EN, UK, RU…).
- The lists no longer change under the mouse wheel while the panel is scrolled.
- Tidier layout: the dots of the hints sit on the first line of their text at any size,
  even paddings in the cards, buttons as tall as the lists next to them.

## a0.007

The first public version.

### Grids
- Nine composition grids drawn over the viewport inside the render frame: rule of thirds,
  golden ratio, diagonals, golden triangle, golden spiral, dynamic symmetry, centre cross,
  custom divisions and a crop to another format.
- Each grid has its own colour; the triangle and the spiral can be flipped; the spiral keeps
  its proportion in landscape and portrait frames.
- The crop has a size slider: shrink it to see how the shot could be cropped in. What it
  cuts off is shaded.
- Opacity and line width for all grids. Everything is remembered between sessions.

### Hints from the scene
- **Camera**: tilted horizon, converging verticals, lens, height, with buttons that level
  the camera or switch on the automatic vertical tilt of Corona Camera and Physical Camera.
- **Selected objects**: how far each is from the nearest line and power point of the grids
  on show, in scene units, with buttons that move it there along the floor and marks on the
  viewport. Positions come from the viewport's own projection, so they hold with tilt and
  shift on the camera.
- **Whole frame**, on a button: objects the edges of the frame cut, barely show or touch,
  and how the objects weigh left against right.
- Every change to the scene is one undo step.

### Render review
- Optional: with your own API key a finished render gets a review of its composition — a
  score, what works, what to change and where — with numbered pins over the viewport.
- Works with Anthropic Claude, OpenAI ChatGPT, Google Gemini, xAI Grok and OpenRouter. The
  service is recognised by the key; the model can be changed.
- A review already made is kept on the computer and shown again without a new request.

### Panel
- Interface in English, Ukrainian and Russian.
- Dark and light palettes, picked from the 3ds Max colour scheme or with the button in the
  title bar.
- Installer (`.mzp`) with a toolbar button in the *AD Tools* category.
