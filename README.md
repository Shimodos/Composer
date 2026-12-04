# Composer for 3ds Max

<img src="docs/icon-256.png" width="96" align="right" alt="">

A floating panel for Autodesk 3ds Max that helps to compose a shot: composition grids over
the viewport, hints from the camera and the objects of the scene, and, if you want it, a
review of the finished render by an AI.

<p>
  <img src="docs/shots/panel-dark.png" width="300" alt="Composer, dark theme">
  <img src="docs/shots/panel-light.png" width="300" alt="Composer, light theme">
</p>

**[Website](https://shimodos.github.io/composer-site/)**

The screenshots are painted by the panel itself inside 3ds Max (`tools/make_shots.ps1`)
on a stand-in scene: a camera and a few boxes placed like the furniture of the author's
render, which is the picture under the grids. The review in them is a sample written by
hand, not the answer of a model.

## How it is meant to be used

1. **Before the render**, on the viewport: switch on a grid, level the camera, put the
   decor on the lines and power points, check what the edges of the frame cut.
2. **After the render**, optional: pick the rendered picture and ask for a review — of the
   picture as a whole, or only of its composition, decor, lighting, materials or realism.
   Its remarks appear as numbered pins over the viewport, where the scene can be changed.

Everything in step 1 works without a network and without any key.

## Features

- **Nine grids** inside the render frame: rule of thirds, golden ratio, diagonals, golden
  triangle, golden spiral, dynamic symmetry, centre cross, custom divisions, and a crop to
  another format. Own colour for each, opacity and line width for all.

  <img src="docs/shots/grids.jpg" width="610" alt="The grids">

- **A crop you can shrink and move.** Pick a format, pull the size down to see how the shot
  could be cropped in, and drag the crop by its outline on the viewport; what it cuts off
  is shaded.
- **A mirror.** *Viewport* shows the shot flipped left to right over the viewport, grids
  and all, to see the composition afresh; *Render…* opens the rendered picture flipped,
  read from the frame buffer of Corona (V-Ray is written from its documentation and not
  tried yet). The field next to them sets the gamma of both, 2.2 by default.
- **Flip the camera** across X or Y (or half way round Z) to see the same shot from the
  other side: the camera moves and looks at the same point at the same angle. The axis
  goes through the camera's pivot (its target) or through the selected object.
- **Camera hints** for the camera the viewport looks through: tilted horizon, converging
  verticals, lens, height. Buttons level the camera or switch on the automatic vertical
  tilt of a Corona Camera or a Physical Camera.
- **Hints for the selected objects**: how far each is from the nearest line and the nearest
  power point of the grids on show, in the units of the scene. *To line* slides the object
  sideways, *To point* moves it along the floor; its height never changes. A ring and a
  line on the viewport show where it belongs.
- **The whole frame**, on the *Check* button: objects the edges of the frame cut, barely
  show or touch, and how the objects weigh left against right. *Select* picks the object.
- **Render review** with your own API key, see below.
- **Every change to the scene is one undo step.**
- Interface in **English, Ukrainian and Russian** (button in the title bar); the size of
  the text is set apart for the panel and for the reviews (*Aa*).
- **Dark and light** palettes, picked from the 3ds Max colour scheme or with the button in
  the title bar. Rolls up into its title bar. The *Whole frame* and *Render review* blocks
  start folded: click a heading to open it.

| Action | How |
| --- | --- |
| Put a grid on the viewport | click its name |
| Colour of a grid | click the square next to it |
| Flip the triangle or the spiral | arrows button on its row |
| Shrink the crop | *Size* slider under *Crop* |
| Move the crop | drag its outline on the viewport; *Centre* puts it back |
| See the shot mirrored | *Viewport* and *Render…* in the mirror row under *Crop* |
| Show an issue of a review on the viewport | click its text, or its pin |
| Fix the horizon or the verticals | button under the hint |
| See the shot from the other side | *Flip X / Y / Z* under the camera hints |
| Move decor to the grid | select it, then *To line* or *To point* |
| Check the edges and the balance | *Check* under *Whole frame* |
| Language of the panel | *EN / UK / RU* button in the title bar |

The grids and the hints are fitted to the render frame, so the panel switches Safe Frames
on in the viewport it draws over. Hints for objects and the frame check need the camera
view to be the active viewport.

## Render review

The review is optional: without a key that block only says so, and the rest of the panel
works as it does.

1. Click **API key…**, paste a key. The service is recognised by the key; it can also be
   picked by hand.
2. **Choose…** the rendered picture (JPG, PNG, TIF, BMP, TGA). The render output of the
   scene is offered when that file exists.
3. Press **Review**. The review comes in the language of the panel; the list next to the
   button picks another.

What can be set before pressing it:

- **What the review is about**: *Everything* (the picture as a whole, the default), or one
  of *Composition*, *Decor*, *Lighting*, *Materials and colour*, *Realism*.
- **Your own wishes**, in the text field: what to look at and what to leave alone.
- **A part of the picture**: *Picture…* opens the render; drag a frame on it and the review
  is about that part only (the whole picture is still sent, as context).

Afterwards: a click on an issue picks its pin on the viewport and the other way round, and
**Save…** writes the review as a text file with the picture and its pins next to it.

<img src="docs/shots/key-dialog.png" width="400" alt="The API key dialog">

| Service | Model by default | Picked for keys beginning with |
| --- | --- | --- |
| Anthropic Claude | `claude-opus-5-5` | `sk-ant-` |
| OpenAI ChatGPT | `gpt-6.2-astra` | `sk-` |
| Google Gemini | `gemini-4-carbon` | `AIza` |
| xAI Grok | `grok-4.7` | `xai-` |
| OpenRouter | `google/gemini-3-flash-preview` | `sk-or-` |

The *Model* field takes any model of the service that accepts pictures; leave it empty for
the default. With OpenRouter one key reaches the models of all the others, so set the model
you want there.

What to know:

- **It is billed to your key** by the service, per review. A review already made is kept on
  this computer and shown again without a new request, for as long as the picture file, the
  language, the service, the model, what the review is about, the part of the picture and
  your wishes are the same. Change any of them and it is another review.
- **What is sent**: a copy of the picture scaled down to 2048 pixels on the long side (and
  a close-up of the part, when one is chosen), your wishes, the camera hints of the panel
  and the names of the grids that are on. Nothing else of the scene leaves the computer.
  The picture on disk is not changed.
- **The key** is kept in the settings of this computer and sent only to the service it
  belongs to.
- The requests follow each service's own documentation as it was on 2026-11-30. The author
  has made live reviews with Claude; the other services are checked against stand-ins
  only. If one of them answers with an error, the status line shows what it said.

## Installation

Works in 3ds Max 2021 – 2024 (PySide2) and 2025+ (PySide6); tested in 2024 and 2026.

1. Download `Composer.mzp` from the [releases](https://github.com/Shimodos/Composer/releases).
2. Drag it onto a 3ds Max viewport.
3. *Customize → Customize User Interface → Toolbars*, category **AD Tools**: drag
   **Composer** onto a toolbar.

Or run `src/composer.py` straight from a clone: *Scripting → Run Script…*, or in the
MAXScript Listener

```
python.ExecuteFile @"C:\path\to\Composer\src\composer.py"
```

An update is installed the same way, over the old version; the toolbar button stays.

## Development

One file, `src/composer.py`, with no dependencies beyond what 3ds Max ships.

| | |
| --- | --- |
| `tests/run_tests.ps1 -Years 2024,2026` | runs `tests/test_composer.py` inside 3ds Max through `3dsmaxbatch.exe` and prints the report; pictures of the panel and the grids go to `tests/out` |
| `tools/build_mzp.ps1` | builds `dist/Composer_<version>.mzp` |
| `tools/make_icons.ps1` | draws the toolbar icons and `docs/icon-256.png` |
| `tools/make_shots.ps1` | paints the screenshots of `docs/shots` and the slides of the website with the real panel |

The tests never call an AI service: the network is stood in for. They also walk the source
and fail when a text of the panel has no Ukrainian or Russian translation.

A release is a `v*` tag: the workflow builds the `.mzp` and publishes it.

Part of the AD Tools series with [Layer Manager](https://github.com/Shimodos/LayerManager)
and [Backdrop](https://github.com/Shimodos/Backdrop).

## Licence

MIT, see [LICENSE](LICENSE). The composition lines of the first version follow the idea of
Christoph Bülter's *Image Composition Helper* script; the code is new.
