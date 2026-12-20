# Reference UI implementation plan

## Target

Reproduce the supplied 1024 × 1536 reference as a responsive, functional Ashar Window dashboard. Use the screenshot for visual direction and the existing API for actual forecast values. The image is a visual reference; its example numbers and live-data wording do not override the backtest semantics.

## Reference study

- Dark forest-green left rail, approximately 144 px wide, with Devanagari brand, stacked English wordmark, three icon navigation links, fine divider, pagoda illustration, italic tagline and data status. Rail ends after the forecast/map section. Lower sections span the full page.
- Full-bleed mountain and terraced-field hero to the right, with pale sky behind text. Eyebrow and outlined status pill sit at the top. Large two-line serif headline with italic “planting”, short sans-serif introduction below. Hero background continues behind the overlapping controls.
- Warm ivory paper throughout, dark near-black green text, restrained thin taupe borders, deep green buttons, muted green and ochre accents. Reference uses elegant editorial serif headings and compact sans-serif labels. Match spacing, corners and type hierarchy at the reference size.
- One rounded horizontal control strip with three numbered groups and subtle vertical dividers. District selector with location icon, year and date selectors, two horizon buttons with probability subtitles, dark Run Forecast button with play icon.
- Forecast summary and map share a cream section. Left column has uppercase underlined kicker, oversized probability, serif sentence, climatology comparison and graduated probability bar. Right column has uppercase district title, map explanation, vertical three-color legend, district outline and selected district label.
- Full-width bordered season panel below the rail. Left side has serif heading, contextual subtitle, horizontal season track with colored markers and month labels. Right side has two compact metric cards and an information card.
- Three editorial text columns with fine separators, followed by a full-width rounded detailed-results table. Subtle contour lines decorate the lower background. Dark illustrated mountain footer spans the viewport.

## Implementation sequence

1. Restructure `web/index.html` so the rail and hero/summary occupy the top grid, while the calendar, evidence, results and footer span the page. Keep existing IDs and API bindings where practical. Set desktop reference proportions and add responsive breakpoints for smaller screens.
2. Inspect `web/hero.png`, `web/pagoda.png` and `web/footer-ridge.png` visually. Use existing assets where they match; identify any missing landscape or contour artwork for replacement. Apply background positioning and subtle overlays to keep text legible.
3. Implement the typography, palette, outlined controls, icons, spacing and section borders. Match the reference at 1024 px wide first, then adapt to wide desktop and mobile. Preserve keyboard focus and readable contrast.
4. Connect district, year, date, horizon and Run Forecast to existing prediction logic. Show horizon probabilities from the returned data. Keep abstention, onset-already, loading and error states. Make map selection and navigation usable by keyboard and pointer.
5. Improve the map geometry if needed. Existing map uses schematic Voronoi cells; obtain suitable district boundary artwork or data for a closer outline if available. Retain clear attribution for any added assets. Show tooltips and selected labels.
6. Refine the timeline markers and card layout, keeping the selected date and onset semantics accurate. Preserve the backtest disclaimer, ERA5 attribution and validation results.
7. Run Python tests and preview the page in a browser. Compare a 1024 px screenshot against the reference, checking hero crop, rail boundary, card alignment, map, typography and footer. Test mobile widths, district changes, both horizons, year/date changes, abstention and keyboard navigation.

## Acceptance

The reference composition is recognizable at 1024 px, with matching section order, major proportions, visual hierarchy and color treatment. Controls display real API results and remain usable at smaller widths. Exact landscape artwork, fonts and geographic boundaries may require source assets from the user if the bundled images cannot reproduce them.
