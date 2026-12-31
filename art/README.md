# Screen drawings

One SVG file per expression of the companion's face, drawn on a 466 x 466 canvas. The firmware scales it to the
shorter side of any screen, centres it and draws the edge ring to match the glass.

After changing a drawing:

    python tools/make_art.py

That rewrites `firmware/JazAI_Companion/art.h`.

## Rules for a drawing

- Each `<g class="frame" data-ms="...">` is one key picture. The face flows from one to the next and back to the
  first after `data-loop-ms`. To see a frame in an editor, remove its `display:none`.
- Every frame holds the same paths, with the same `id`s, in the same order. Start each outline at the same side in
  every frame, or it will twist on the way.
- Only filled paths (no strokes, arcs or `<circle>`: convert to path first, and turn arcs into curves).
- `data-blink="1"` on a path lets it blink. A `<g class="voice">` shows shapes at full loudness.
- `data-ring` on `<svg>` is the colour of the edge ring.

## Where it stands

This is the start of the vector screens, for new screen sizes. The two current boards still draw the face with
`rig.h`; `vector.h` is not yet switched on in the sketch.
