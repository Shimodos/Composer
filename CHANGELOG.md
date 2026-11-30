# Changelog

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
