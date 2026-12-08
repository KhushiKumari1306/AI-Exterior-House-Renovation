# 🏠 AI-Based Exterior House Renovation & Cost Estimation System

A pre-construction planning assistant. A homeowner uploads **one photo** of their house. The app identifies
walls, windows, doors, balconies, pillars, parapet, gate and roof edge, **redesigns the actual house** with the
selected materials, and produces **material quantities and an itemised cost estimate** as a downloadable PDF.

![Workflow on the bundled sample house](docs/images/workflow.jpg)

[Sample PDF report](docs/sample_report.pdf) generated from the image above.

---

## Requirement coverage

| # | Requirement | Implementation |
|---|---|---|
| 5.1 | Media upload, reject poor input, guide user | Resolution, sharpness (Laplacian variance), exposure and contrast gates with specific retake advice; EXIF rotation; downscale to 1280 px |
| 5.2 | Identify structure, review and correct | SegFormer-B2 (building envelope) + CLIPSeg (open-vocabulary parts) + geometric parapet/roof-edge derivation; colour-coded review; add/erase rectangle editor; reset to AI result |
| 5.3 | Material catalogue, per-part materials, multiple designs | 14 materials with unit, coverage, wastage, rates, durability and maintenance; per-component material + colour; named design variants, switch and compare side by side |
| 5.4 | Realistic visualisation, preserve structure, before/after | Procedural textures sized in real feet, modulated by the photo's luminance so shadows and mouldings remain; feathered edges; side-by-side comparison; PNG download |
| 5.5 | Surface area estimation | Pixel area → sq ft via scale from storey count, facade width or standard door/window size; camera-angle correction; per-component surface factors; manual override per component |
| 5.6 | Quantities with wastage and coverage | `ceil(surface × coats × (1 + wastage) / coverage)` in purchase units (litres, kg, tiles, sheets, rft) |
| 5.7 | Material + labour cost, per category, editable rates | Itemised material and labour cost, subtotal per component, grand total; editable rate table; live recalculation; cost comparison across designs |
| 5.8 | Downloadable report | PDF with before/after, detected regions, materials, scale basis, measurements, quantities, costs, assumptions |
| NFR | Non-technical users, re-edit/save, multi-user | Guided 5-step flow and sample house; SQLite project store (WAL) for save/open/delete; per-session state, no shared temp files; images ≤ 1280 px for low bandwidth |

## Quick start

Requires Python 3.10+.

```bash
git clone https://github.com/KhushiKumari1306/AI-Exterior-House-Renovation.git
cd AI-Exterior-House-Renovation
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

Open http://localhost:8501 and click **Try the sample house**. The first detection downloads the two
models (~700 MB) to the Hugging Face cache. After that the app works offline, and detection takes about
3 s per photo on a laptop CPU.

## User workflow

1. **Photo**: upload a photo (or use the sample). Unusable photos are rejected with retake guidance.
2. **Structure**: review colour-coded components; add missed areas or erase mistakes with the box editor.
3. **Design**: pick a material and colour per component; create named variants and compare them.
4. **Estimate**: set the scale (storeys, facade width or automatic), optionally override any measurement,
   edit rates; see quantities, itemised costs, per-category totals and a cost comparison of designs.
5. **Report**: generate and download the PDF.

Projects (photo, regions, designs, scale, overrides, rates) can be saved and reopened from the sidebar.

## System architecture

```mermaid
flowchart LR
    subgraph UI["ui/ (Streamlit, one module per step)"]
        U1[upload] --> U2[review] --> U3[design] --> U4[estimate] --> U5[report]
        S[state: session + cache] -.-> U1 & U2 & U3 & U4 & U5
        P[projects sidebar]
    end
    subgraph Core["renovation/ (pure Python, no UI imports)"]
        Q[quality] --> D[detection]
        D --> R[regions]
        R --> RE[rendering]
        R --> E[estimation] --> C[costing] --> PDF[report]
        ST[storage]
        CFG[config: components, materials, assumptions]
    end
    U1 --> Q & D
    U2 --> R
    U3 --> RE
    U4 --> E & C
    U5 --> PDF
    P --> ST --> DB[(SQLite)]
    D --> M1[[SegFormer-B2 ADE20K]] & M2[[CLIPSeg]]
```

- **`renovation/`** holds all domain logic. It is framework-independent and unit-tested, and every rate,
  coverage value and assumption lives in `config.py`.
- **`ui/`** is a thin Streamlit layer. Models are cached once per process (`st.cache_resource`), and renders
  are memoised per session.
- **Concurrency**: each browser session has isolated state. The only shared resources are the read-only
  models and the SQLite database in WAL mode.

## How the estimation works

### 1. Structure detection

No public model labels every renovation surface, so two models are combined:

| Source | Provides |
|---|---|
| SegFormer-B2 (ADE20K) | Crisp building envelope (`building`, `house`, `wall`), plus `column`, `railing`, `fence` |
| CLIPSeg (text prompts) | Windows, doors, gate, balconies, pillars, railings. ADE20K labels these as "building" on facades |
| Geometry | **Parapet** = top band (9 % of facade height) below the roof line; **Roof edge** = roof-line run |

Post-processing: each pixel goes to the strongest prompt above its threshold. Parts must lie in or near the
envelope. Windows are also scored on 2×2 tiles to separate neighbours. Rectangular parts are snapped to
boxes, pillars must be tall (h ≥ 2w), and doors found on a gate are dropped. Masks are made mutually exclusive
so no area is counted twice.

### 2. Scale (pixels → feet)

| Method | Formula | Default |
|---|---|---|
| Number of storeys | `facade height px / (storeys × 10 ft + 3 ft parapet)` | ✔ |
| Facade / plot width | `facade width px / width ft` (e.g. 30 ft for a 30×40 plot) | |
| Automatic | Tallest door = 7 ft, else median window = 4 ft; accepted only if it agrees with the storey estimate within ±35 %, otherwise falls back to storeys | |

### 3. Surface

```
area (sq ft)  = mask pixels / ppf² × surface factor / cos(camera angle)
length (rft)  = horizontal run px / ppf / cos(camera angle)
```

Surface factors: pillars ×3 (hidden sides), gate ×2 (both faces). The user can override any value.

### 4. Quantity and cost

```
quantity      = ceil(surface × coats × (1 + wastage %) / coverage per unit)
material cost = quantity × material rate            (wastage is paid for)
labour cost   = surface  × labour rate              (labour is paid on net surface)
```

Worked example from the sample report, with main walls at 513.8 sq ft clad in 2×1 ft tiles
(2 sq ft per tile, 8 % wastage):

- Tiles: ceil(513.8 × 1.08 / 2) = **278 tiles**
- Material: 278 × ₹110 = ₹30,580
- Labour: 513.8 × ₹45 = ₹23,121
- Total: **₹53,701**

## Limitations

- **Single-view geometry.** Areas come from one photo. Accuracy is roughly ±10–20 % on a straight-on,
  unobstructed photo and worse on angled shots. Side and rear walls are not measured.
- **Scale assumptions.** These are a 10 ft storey, a 7 ft door and a 4 ft window. Non-standard houses need
  the facade-width method or manual overrides.
- **Detection is zero-shot.** Prompted parts (especially balconies and pillars) can be missed or over-segmented
  on cluttered photos, and trees or vehicles hide surfaces. The region editor exists for this.
- **Visualisation is a preview.** It is a texture overlay, not a generative re-render or an architectural
  drawing. Geometry (adding a balcony, for example) cannot change.
- **Rates are indicative** INR values. Estimates exclude scaffolding, surface repair, taxes and transport.
- **No authentication.** All users of a deployment share the saved-project list. Production would need accounts
  and a server database such as PostgreSQL.

## Project structure

```text
app.py                  Streamlit entry point (tabs + sidebar)
renovation/             Domain logic (UI-independent)
  config.py             Components, material catalogue, rates, assumptions, env settings
  quality.py            Image loading and usability checks
  detection.py          Model wrapper + pure post-processing
  regions.py            Exclusivity, box editing, overlays
  rendering.py          Material textures and shading-preserving blend
  estimation.py         Scale, measurement, quantities
  costing.py            Material/labour cost model
  report.py             PDF generation
  storage.py            SQLite project persistence
ui/                     One module per workflow step + state/session helpers
tests/                  Unit tests per module + end-to-end AppTest flow
assets/sample_house.jpg Bundled demo photo
docs/                   README images and sample report
```

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `RENOVATION_DB_PATH` | `data/projects.db` | SQLite file for saved projects |
| `SCENE_MODEL_ID` | `nvidia/segformer-b2-finetuned-ade-512-512` | Building envelope model |
| `PROMPT_MODEL_ID` | `CIDAS/clipseg-rd64-refined` | Open-vocabulary part model |

Rates, coverage, wastage and estimation assumptions are in `renovation/config.py`. Rates are also editable
in the app.

## Testing

```bash
pip install -r requirements-dev.txt
pytest                          # 53 tests: unit tests + end-to-end UI flow (fake detector)
RUN_MODEL_TESTS=1 pytest        # 54: also runs the real models on the sample house
ruff check .
```

## Credits

- Sample photo: [*A Duplex House at Hydershakote*](https://commons.wikimedia.org/wiki/File:A_Duplex_House_at_Hydershakote1.jpg)
  by Adityamadhav83, [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0).
- Models: [SegFormer](https://huggingface.co/nvidia/segformer-b2-finetuned-ade-512-512) (NVIDIA),
  [CLIPSeg](https://huggingface.co/CIDAS/clipseg-rd64-refined) (Lüddecke & Ecker).

## Author

**Khushi Kumari**, B.Tech Computer Science and Engineering, Amity University Rajasthan.
GitHub: [KhushiKumari1306](https://github.com/KhushiKumari1306)

> Estimates are advisory and not legally binding. Verify measurements on site and confirm rates locally.
