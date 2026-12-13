# Configuration

The app works without changing any of this. For installing it, see [Setup](../README.md#setup).

## Settings

| Setting | Where |
|---|---|
| Gemini API key | `GEMINI_API_KEY` in `.env` |
| AI model | `MODEL` and `VISION_MODEL` in `llm/gemini_client.py` |
| Backup models | `FALLBACK_MODELS` in `llm/gemini_client.py`, tried in order |
| Time limit for one AI answer | `MAX_TOTAL_SECONDS` in `llm/gemini_client.py`, including retries and backup models |
| P118 limits | `config.py`: travel distances, door and corridor widths, exit capacity and more |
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
