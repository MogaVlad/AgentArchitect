# Configuration

The app works without changing any of this. For installing it, see [Setup](../README.md#setup).

## Settings

| Setting | Where |
|---|---|
| Gemini API key | `GEMINI_API_KEY` in `.env` |
| AI model | `MODEL` and `VISION_MODEL` in `llm/gemini_client.py` |
| Backup models | `FALLBACK_MODELS` in `llm/gemini_client.py`, tried in order |
| Time limit for one AI answer | `MAX_TOTAL_SECONDS` in `llm/gemini_client.py`, including retries and backup models |
| P118 limits | `tools/p118_rules.py`, each next to its article (see [below](#p118-rules)) |
| How close to a limit gives a warning | `P118_BORDERLINE_TOLERANCE` in `config.py` |
| DXF layer names | `tools/dxf_parser.py` (see [below](#dxf-layer-names)) |
| Online demo mode | `AA_DEMO=1` turns it on, `AA_DEMO=0` turns it off |

## Check that the AI models answer

Google retires models from time to time. If the app keeps using saved answers even though you added a key, run:

```powershell
venv\Scripts\python scripts\check_models.py
```

It sends one short message to the main model and to each backup model, then shows which ones answered and why any failed. Each message counts towards your Gemini quota.

## Update the saved answers

The online demo shows AI answers recorded for the five example plans. After changing a tool, an agent or an example plan, record them again:

```powershell
venv\Scripts\python scripts\record_saved_answers.py
```

It makes about 30 calls to Gemini. To record only some of them, add `--agent` or `--plan` (see the top of the script). Read the new answers in `data/cache` before you publish them, because the model can still get something wrong.

## P118 rules

The limits come from **P118/1-2025**, which replaced P118-99 in May 2025 ([official text](https://legislatie.just.ro/Public/DetaliiDocumentAfis/295705)). They were read from the text, and no fire-safety engineer has reviewed them yet.

| What is checked | Rule | Article |
|---|---|---|
| Length of the route to an exit, and of a dead-end corridor | Depends on the building type, the fire stability level, and whether people can leave in one direction or two. For an office of level III: 16 m or 30 m | 2.5.14.1, 2.5.14.3 and the table for the building type |
| Way out of a corridor | Through another corridor, an exit or an adjoining room | 2.5.1.2, 2.5.1.3 |
| Number of exits | Two, unless there are at most 10 people, or fewer than 100 and every route is within the one-direction limit. Hospitals and nursery schools always need two | 2.5.3.1 |
| Width of exits, doors and corridors | Counted in lanes of people: 0.80 m for 1, 1.10 m for 2, 1.60 m for 3, 2.10 m for 4, 2.50 m for 5 | 2.5.11.1, 2.5.15.1.1 |
| Lanes needed | The number of people divided by 50, 70 or 80 (by building type), rounded up | 2.5.12.1, 3.1.5.6 |
| Emergency lighting | In every corridor people escape through | 2.5.16.1 |

A JSON plan gives the two facts about the building next to its name. Without them, the app uses the limits for an office of level III and says so in a finding.

```json
"building_use": "school",
"fire_stability_level": "II"
```

- `building_use`: `residential`, `office`, `commercial`, `hospital`, `clinic`, `culture`, `preschool`, `school`, `university`, `hotel`, `worship` or `sport`.
- `fire_stability_level`: `I` (resists fire best) to `V`. In the standard it is called *nivel de stabilitate la incendiu*.

**Not covered:** tall and underground buildings, crowded rooms (the app points them out), factories and warehouses, the separate rules for existing buildings, stairs, and the 25% longer routes allowed with full fire detection, sprinklers and smoke control.

## Desktop app

- To put the desktop shortcut back after deleting it or moving the project folder, run `venv\Scripts\python desktop.py --shortcut`.
- When you open the app from the shortcut, its log goes to `%LOCALAPPDATA%\AgentArchitect\desktop.log`.

## DXF layer names

| Entity | Layers |
|---|---|
| Walls | `A-WALL`, `WALL`, `WALLS`, `S-WALL`, `AR-WALL` |
| Doors | `A-DOOR`, `DOOR`, `DOORS`, `AR-DOOR` |
| Rooms | `A-ROOM`, `ROOM`, `ROOMS`, `A-AREA`, `SPACE` |
| Corridors | `A-CORRIDOR`, `CORRIDOR`, `CORRIDORS`, `HALL`, `HALLWAY` |
| Windows | `A-GLAZ`, `WINDOW`, `WIN` |

On other layers, closed polylines become rooms or corridors (by their proportions), arcs become doors and lines become walls. DWG files aren't supported. Convert them to DXF first, for example with the free ODA File Converter.

## Host your own online demo on Vercel

1. On vercel.com, choose **Add New → Project**, import the repository, and pick the **FastAPI** app when Vercel lists the apps it found.
2. Deploy. No settings or environment variables are needed.

Demo mode turns on by itself there. It is read-only, and the AI answers are saved ones.

If you add `GEMINI_API_KEY` to the Vercel project, the demo uses the live model. Anyone who opens the page then uses your quota, so add a limit on runs first. Follow-up questions stay off, because Vercel may answer each request from a different copy of the server.
