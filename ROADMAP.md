# Roadmap

What is planned, roughly in this order. Nothing here is promised or dated.

## The crop

- **Moving the crop.** Today it shrinks around the middle of the frame. Next: drag it off
  centre, to try a crop that takes more from one side.
- **Grids inside the crop.** Draw the grids for the cropped frame, not the full one, so a
  crop can be composed before the render size is changed.
- **Apply the crop**: set the render size and shift or zoom the camera to match.

## Hints from the scene

- **Height above the floor**, not above the scene zero: pick the floor object once.
- **A power point without leaving the surface.** Moving to a point slides an object along
  the floor in depth, which can take decor off a table top. Keep it on the surface it
  stands on.
- **The whole-frame check by silhouette.** It works on bounding boxes now, which are larger
  than the things in them and ignore what hides what.

## Render review

- **Reviews of a service checked against the service.** The requests follow each service's
  documentation as read on 2026-11-30; model names change, so the model is a field.
- **From a review to the scene**: select the object an issue is about, where it can be
  found from the point of the frame.
- **Compare two renders** of the same shot, before and after.
- **Decor from your own library.** Point the panel at a folder of decor models with their
  previews; a catalogue of it is written once, and a review then names two or three models
  that would suit the shot by colour and composition, with their thumbnails.
- **What the client liked.** A folder of approved renders that the review learns the taste
  from.

## Other

- Screenshots from real scenes: the ones on the website are painted over a render, on a
  stand-in scene of boxes.
