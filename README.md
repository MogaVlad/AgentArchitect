# AgentArchitect

**Fire-safety review agents for civil engineers**

AgentArchitect helps civil engineering teams move from copy-paste prompting to structured AI agents. It focuses on one high-stakes job: checking floor plans against the Romanian **P118** fire safety standard. Each agent has a defined role, real computational tools, and a conversation you can continue.

Built during **PoliHack v.19** [App Development] under the theme *"Apps that encourage AI adoption"*.

**Team:** The Bity Ministry of Vibes & Prayers

---

## Why

Engineers already paste floor plan data into chatbots and get back prose they can't verify, reuse or build on:

- **No tools:** the model guesses distances and rules instead of computing them.
- **No structure:** answers are free text, not data other steps can use.
- **No follow-up:** asking again means resending the whole prompt.
- **No reuse:** every engineer writes their own prompts.

AgentArchitect packages the work into agents with typed inputs and outputs, explicit rules, and tools that do the measuring. The model writes its answer from the tool results.

---

## Quick start

You need:

- **Python 3.13**. Versions 3.10 to 3.13 should work; 3.13 is what the project is tested on.
- **Node.js 20 or later**, for the web interface.
- A **Gemini API key** from [Google AI Studio](https://aistudio.google.com/apikey).

The commands below are for Windows PowerShell. On macOS or Linux, use `python3` instead of `py -3.13`, and `venv/bin/python` instead of `venv\Scripts\python`.

### 1. Get the code

```powershell
git clone https://github.com/MogaVlad/polihack-v19-bmvp.git
cd polihack-v19-bmvp
```

### 2. Create a virtual environment and install the Python packages

A virtual environment keeps the project's packages tied to one Python. Without one, `python` may start a different installed version that doesn't have the packages, and you get errors like `No module named 'fastapi'`.

```powershell
py -3.13 -m venv venv
venv\Scripts\python -m pip install -r requirements-desktop.txt
```

`requirements-desktop.txt` is everything in `requirements.txt` (the server) plus pywebview for the desktop window. A server-only install, such as the online demo, uses `requirements.txt`.

### 3. Add your API key

Create a file named `.env` in the project root:

```
GEMINI_API_KEY=your_gemini_api_key_here
```

`.env` is ignored by git, so your key stays on your machine.

### 4. Run the web interface

The web interface runs as two processes: the Python API, and the React UI in development mode. Open two terminals in the project root.

Terminal 1, the API:

```powershell
venv\Scripts\python -m uvicorn api.app:app --port 8000
```

Terminal 2, the UI:

```powershell
cd web
npm install
npm run dev
```

Then open http://localhost:5173.

To run everything from one process instead, build the UI once (`npm run build` in `web/`), start only the API, and open http://localhost:8000.

### Or run it as a desktop app

`desktop.py` opens the same interface in its own window instead of a browser tab. It starts the API itself. Launch it once from the project folder:

```powershell
venv\Scripts\python desktop.py
```

The first launch puts an **AgentArchitect shortcut on your desktop**. From then on, open the app from that shortcut like any other app: no console, no commands.

- Opening the shortcut while the app is already running brings the open window to the front instead of starting a second copy.
- If you delete the shortcut, it isn't recreated. To get it back, run `venv\Scripts\python desktop.py --shortcut`. If the project folder moves, run that same command again from the new location.
- Without a console, the server log, including any `[model error]` lines, goes to `%LOCALAPPDATA%\AgentArchitect\desktop.log`.
- The window opens at once on a start-up screen while the interface is built (if needed) and the server starts. The first build needs Node.js. After that, it rebuilds automatically whenever the files in `web/src` are newer than the last build.
- The window keeps its own settings (theme, side bar widths, last plan) between launches. The title bar follows the light or dark theme.
- It uses Microsoft Edge WebView2, which is part of Windows 10 and 11.

### Online demo (Vercel)

The repository deploys to Vercel as a read-only demo for visitors. It turns itself on there (Vercel sets `VERCEL=1`):

- **No model calls without a key.** The four built-in agents answer from the saved answers in `data/cache/` for the example plans. A plan without a saved answer gets the report built from the tool results. The findings, the score and the drawing are always measured live by the tools.
- **Read-only.** Visitors can't add or remove plans or drawings, build or delete agents, save a parsed plan, or ask follow-up questions. The server refuses those requests and the interface hides them. The Floor Plan Parser reads the example plans as its drawings.
- **Plain prompting** shows the saved answers for the Example Office plan.
- An "Online demo" label next to the logo explains this to visitors.

To deploy:

1. Push the repository to GitHub.
2. On vercel.com, choose **Add New → Project** and import the repository. `vercel.json` and `pyproject.toml` already set the build (`npm run build` in `web/`), the FastAPI entry point (`server.py`, which loads `api/app.py`) and Python 3.13. No other settings are needed.
3. Deploy. Every later push deploys again.

To try the demo on your own computer, start the API with `AA_DEMO=1` (in PowerShell: `$env:AA_DEMO="1"` before starting it). `AA_DEMO=0` turns the demo off even on Vercel.

If you later add `GEMINI_API_KEY` in the Vercel project's settings, the agents use the live model in the demo, but follow-up questions stay off: Vercel can answer each request from a different copy of the server, so a conversation can't be kept in memory. A public page with your key lets anyone use your quota, so add a limit on runs first.

---

## Using the web interface

1. **Pick a floor plan** in the top bar. Four examples ship in `data/floor_plans/`. The plan is drawn straight away, with each room's occupancy and its walking distance to the nearest exit.
   - **Add floor plan…** in the same menu adds a floor plan JSON file from anywhere on your computer. The app keeps its own copy in `user_plans/`.
   - Remove plans you don't need from the menu. A plan you added is deleted as a copy only; your original file is never touched. Examples are hidden rather than deleted, and **Show hidden examples** brings them back.
2. **Choose an agent** in the left column. The built-in agents form a pipeline:
   1. **Floor Plan Parser** turns a drawing into the structured plan the other agents use. Pick the drawing from its own **Drawing** menu, where **Add drawing…** takes a DXF, PDF, image (PNG, JPG, BMP, TIFF, GIF) or JSON file. A DXF is read exactly; PDFs and images are read by the vision model. The result is previewed on the sheet, and **Save as floor plan** adds it to the Floor plan menu.
   2. **Egress Validator** checks the plan against P118 and lists every violation with its location, measured value, limit and article.
   3. **Evacuation Diagnoser** explains the violations in plain language and ranks them by real-world risk.
   4. **Exit Placement Advisor** proposes fixes, ranked by impact against effort, and offers alternatives when you push back.
3. **Run it.** You see each tool step as it runs. Findings appear on the plan as markers: octagon for critical, triangle for major, circle for minor. Rooms with findings are hatched by their worst one. The title block in the corner records which agent checked the plan, when, and the result.
4. **Explore the result.** Select a finding, in the list or on the plan, to circle it with a revision cloud (red for critical, orange for warnings) and a note with its measured value and limit. Click a room to list only its findings. The **Report** tab shows the agent's written answer, and **View definition** shows exactly how the agent is set up.
5. **Ask follow-up questions** in the **Follow-up** tab. The agent keeps the plan, the tool measurements and its report in mind, for up to 10 follow-ups.

Diagnoser and Advisor reuse the findings from your latest Egress Validator run on the same plan. If you haven't run the validator yet, they offer to run it first.

**Learn the difference**, at the bottom of the left column, shows what agents add over plain prompting:
- **Plain prompting**: pick a prompt template, paste data (or the current floor plan) and get raw text back, with no tools and no follow-up.
- **Prompt or agent**: each job as a prompt template next to its agent definition, with notes on what changes.

**Your agents**, in the left column, holds agents you build yourself. **New agent** opens the builder: name, what the agent does, instructions for the model, typed inputs and outputs, rules, and which tools it may use. It refuses agents that aren't about civil engineering, saves to `user_agents/`, and **Save and run** runs the new agent on the current plan straight away. Agents you built can be deleted from their panel; built-in ones can't.

---

## Features

### Tools do the measuring

Agents call real tools instead of letting the model estimate:

- **P118 validator:** travel distance, exit count and capacity, door and corridor widths, dead-end corridors, room exits and emergency lighting.
- **Evacuation pathfinding:** builds a graph of rooms, corridors and doors, and finds the shortest route to an exit with Dijkstra's algorithm.
- **Structural checker:** rooms with no path to an exit, dead ends, overlapping spaces, rooms without doors and other data problems.
- **Compliance metrics:** counts findings by severity and computes a pass/fail compliance score.
- **DXF parser and vision parser:** turn CAD files and images into structured floor plans.

### Floor plan formats

| Format | How it's read |
|--------|---------------|
| **DXF** | Parsed directly with `ezdxf` into exact geometry. This is the most precise path. |
| **Images** (PNG, JPG, BMP, TIFF, GIF) and **PDF** | Read by Gemini Vision, which identifies rooms, corridors, doors and exits. |
| **JSON** | A FloorPlan JSON file, hand-written or saved from an earlier parse. |

DWG files aren't supported. Convert them to DXF first, for example with the free ODA File Converter.

The DXF parser recognizes common AutoCAD layer names:

| Entity | Layers |
|--------|--------|
| Walls | `A-WALL`, `WALL`, `WALLS`, `S-WALL`, `AR-WALL` |
| Doors | `A-DOOR`, `DOOR`, `DOORS`, `AR-DOOR` |
| Rooms | `A-ROOM`, `ROOM`, `ROOMS`, `A-AREA`, `SPACE` |
| Corridors | `A-CORRIDOR`, `CORRIDOR`, `HALL`, `HALLWAY` |
| Windows | `A-GLAZ`, `WINDOW`, `WIN` |

On other layers, closed polylines become rooms or corridors (by aspect ratio), arcs become doors and lines become walls.

### Conversation with limits

- Agents keep the conversation history and their tool results across turns.
- Off-topic questions are refused, first by a keyword check and then by a model check when the keywords are unclear.
- Each agent stays in its own scope and points you to the right agent for other questions.

### Learning and building

- **Plain prompting:** pick a versioned prompt template, paste data and get raw text back. It's there to show what changes when you move to agents.
- **Prompt or agent:** the same task as a prompt template and as an agent definition, side by side, with notes on what changes.
- **Agent builder:** create your own agent with typed inputs, rules, outputs and a choice of tools. It checks that new agents stay within civil engineering, and saves them to `user_agents/`.

All three are in both the web interface and the desktop app.

### Works through API outages

Known-good model answers for the example plans are cached in `data/cache/`. When the API is unavailable (rate limits, outages, timeouts), agents fall back to them.

---

## Configuration

| Setting | Where |
|---------|-------|
| Gemini API key | `GEMINI_API_KEY` in `.env` |
| Model | `MODEL` and `VISION_MODEL` in `llm/gemini_client.py`, both `gemini-flash-latest`: Google's alias for its current Flash model, which reads text, images and PDFs. |
| Backup models | `FALLBACK_MODELS` in `llm/gemini_client.py` (`gemini-2.5-flash`, then `gemini-flash-lite-latest`), tried in order when the main model is busy or unavailable. One model call, including retries and backups, is capped at `MAX_TOTAL_SECONDS` (60 s). |
| P118 limits | `config.py` (travel distances, door and corridor widths, exit capacity and more) |

If the model can't be reached, agents fall back to saved demo answers and the app says why above the findings. To see which models your key can use, list them with the `google-genai` SDK (`client.models.list()`).

---

## Development

Run the tests:

```powershell
venv\Scripts\python -m pytest
```

All tests run offline except `test_full_pipeline_with_llm`, which calls the Gemini API when a key is set in `.env`. To skip it and stay offline:

```powershell
venv\Scripts\python -m pytest -k "not full_pipeline_with_llm"
```

Check the web UI for type errors, lint it and build it:

```powershell
cd web
npx tsc -b
npm run lint
npm run build
```

---

## Project structure

```
.
├── api/
│   └── app.py               # HTTP API for the web UI (FastAPI)
├── web/                     # Web UI (React, TypeScript, Vite)
│   └── src/
│       ├── App.tsx          # Layout and state: plan, agents, runs
│       ├── components/      # Plan view, agent list, run panel
│       ├── plan.ts          # Geometry: bounds, locations, door angles
│       └── wording.ts       # Plain-language names for tools and rules
│
├── desktop.py               # Desktop app: the web UI in its own window (pywebview)
├── config.py                # P118 limits, paths, tool settings
├── requirements.txt         # Python packages for the server
├── requirements-desktop.txt # Plus pywebview, for desktop.py
├── vercel.json              # Online demo: build command and function settings
├── pyproject.toml           # Server packages for Vercel (same as requirements.txt) and its entry point
├── server.py                # Online demo: entry point that exposes the FastAPI app
├── .env                     # Your Gemini API key (not committed)
│
├── engine/                  # Agent execution
│   ├── runner.py            # Tools → prompt → model → structured output
│   ├── prompt_builder.py    # Prompt assembly and topic checks
│   ├── conversation.py      # Multi-turn conversations
│   └── cache.py             # Cached answers for API outages
├── llm/
│   └── gemini_client.py     # Gemini API client: retries, chat, vision
├── models/                  # Agent, floor plan, violation and chat models
├── tools/                   # Validator, pathfinding, structural checker, metrics, DXF parser
│
├── data/
│   ├── agents/              # Built-in agent definitions
│   ├── floor_plans/         # Example plans: office, hospital, school, borderline case
│   └── cache/               # Cached model answers
├── user_agents/             # Agents you create
├── prompts/                 # Legacy prompt templates
└── tests/                   # Engine, tools, models and API tests
```

---

## Tech stack

- **Python** engine: tools, agent runner and Gemini client
- **FastAPI** for the HTTP API
- **React**, **TypeScript** and **Vite** for the web UI
- **pywebview** (Edge WebView2) for the desktop window
- **Google Gemini API** (`gemini-flash-latest` for agents and vision)
- **ezdxf** for DXF parsing, **Pillow** for images

---

## License

This project is licensed under the **GNU General Public License v3.0**. See the [LICENSE](LICENSE) file for details.

Copyright (c) 2026 Moga Vlad-Mihai, Matenciuc George-Sebastian, Micle Ana-Maria, Mudure Naomi-Aida [Team: The Bity Ministry of Vibes & Prayers].
