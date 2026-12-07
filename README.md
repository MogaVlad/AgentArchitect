<div align="center">

<img src="assets/agentarchitect.png" alt="AgentArchitect logo" width="88" />

# AgentArchitect

**Fire-safety review agents for civil engineers**

Check floor plans against the Romanian **P118** fire-safety standard with AI agents whose findings are measured by real tools, not guessed by a model.

[**Try the online demo →**](https://agent-architect-demo.vercel.app)

![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue)
![Python 3.13](https://img.shields.io/badge/python-3.13-blue)
![React + FastAPI](https://img.shields.io/badge/stack-React%20%2B%20FastAPI-informational)

</div>

![AgentArchitect reviewing the Example Office floor plan: findings on the drawing, a revision cloud around the selected finding, and the title block showing FAIL, 0/100](docs/screenshot.jpg)

Built at **PoliHack v.19** (App Development track, theme *"Apps that encourage AI adoption"*) by **The Bity Ministry of Vibes & Prayers**.

---

## Contents

- [Why](#why)
- [What it does](#what-it-does)
- [Getting started](#getting-started)
- [Using AgentArchitect](#using-agentarchitect)
- [Online demo](#online-demo)
- [Configuration](#configuration)
- [Development](#development)
- [Project structure](#project-structure)
- [Tech stack](#tech-stack)
- [License](#license)

---

## Why

Engineers already paste floor-plan data into chatbots and get back prose they can't verify, reuse or build on:

- **No tools:** the model guesses distances and rules instead of computing them.
- **No structure:** the answer is free text, not data the next step can use.
- **No follow-up:** asking again means resending the whole prompt.
- **No reuse:** every engineer writes their own prompts.

AgentArchitect packages the work into **agents**: each has a defined role, typed inputs and outputs, explicit rules, and tools that do the measuring. The model only writes its answer from the tool results, and the score and pass/fail come from the tools, never from the model.

## What it does

### A review pipeline of four agents

| Step | Agent | What it does |
|---|---|---|
| 1 | **Floor Plan Parser** | Turns a drawing (DXF, PDF, image or JSON) into the structured floor plan the other agents use. |
| 2 | **Egress Validator** | Checks the plan against P118 and lists every violation with its location, measured value, limit and article. |
| 3 | **Evacuation Diagnoser** | Explains the violations in plain language and ranks them by real-world risk. |
| 4 | **Exit Placement Advisor** | Proposes fixes, ranked by impact against effort. |

You can also **build your own agents**: choose what they do, their inputs, outputs and rules, and which tools they may use.

### Tools do the measuring

| Tool | Measures |
|---|---|
| **P118 validator** | Travel distance to exits, exit count and capacity, door and corridor widths, dead-end corridors, room exits, emergency lighting, and values close to a limit. |
| **Evacuation pathfinding** | The shortest route from every room to an exit (Dijkstra's algorithm over rooms, corridors and doors). |
| **Structural checker** | Rooms with no way out, dead ends, overlapping spaces, rooms without doors and other data problems. |
| **Exit load** | Which exit each room's occupants head for, and whether its width can take them (80 people per metre). |
| **Blocked route check** | Which rooms lose every way out if one corridor, exit or shared door is blocked. |
| **Room schedule** | Each space's area measured from its outline against the declared area, and totals per floor and room type. |
| **Compliance metrics** | Findings by severity, a compliance score and PASS/FAIL. |
| **DXF parser** and **vision parser** | CAD files read exactly, PDFs and images read by Gemini Vision. |

### A drawing you can read

The plan is drawn like an architect's sheet, in a dark blueprint or light drafting theme. Findings appear as markers (octagon critical, triangle major, circle minor), and rooms are hatched by their worst finding. Selecting a finding circles it with a revision cloud and its measured value and limit. A title block records the plan, scale, date, the agent that checked it, and the result.

### Learn the difference

Two views show what agents add over plain prompting: **Plain prompting** (a template, pasted data, raw text back) and **Prompt or agent** (the same job written both ways, side by side).

### Dependable when the model isn't

If the model is busy or unreachable, AgentArchitect tries backup models, gives up after 60 seconds, and then uses a saved answer for the example plans or writes a report from the tool results. It always says so plainly at the top of the findings, and never shows raw error text or keys.

---

## Getting started

### Requirements

- **Python 3.13** (3.12 should also work)
- **Node.js 20 or later**, to build the interface
- A **Gemini API key** from [Google AI Studio](https://aistudio.google.com/apikey), for live answers. Without one, the app still runs and uses saved answers for the example plans.

The commands are for Windows PowerShell. On macOS or Linux, use `python3` instead of `py -3.13` and `venv/bin/python` instead of `venv\Scripts\python`.

### 1. Install

```powershell
git clone https://github.com/MogaVlad/AgentArchitect.git
cd AgentArchitect
py -3.13 -m venv venv
venv\Scripts\python -m pip install -r requirements-desktop.txt
```

`requirements-desktop.txt` installs the server packages from `requirements.txt` plus pywebview for the desktop window.

### 2. Add your API key

Create a file named `.env` in the project folder:

```
GEMINI_API_KEY=your_gemini_api_key_here
```

`.env` is ignored by git, so your key stays on your machine.

### 3. Run it

**As a desktop app (recommended):**

```powershell
venv\Scripts\python desktop.py
```

The app opens in its own window. The first launch builds the interface (this needs Node.js) and puts an **AgentArchitect shortcut on your desktop**. From then on, open it from the shortcut like any other app.

- Opening the shortcut while the app is running brings its window to the front.
- If you delete the shortcut, it isn't recreated. `venv\Scripts\python desktop.py --shortcut` puts it back, also after moving the project folder.
- The interface is rebuilt automatically whenever its source changes.
- The server log goes to `%LOCALAPPDATA%\AgentArchitect\desktop.log`.
- It uses Microsoft Edge WebView2, which is part of Windows 10 and 11.

**In a browser:**

```powershell
cd web
npm install
npm run build
cd ..
venv\Scripts\python -m uvicorn api.app:app --port 8000
```

Then open http://localhost:8000.

**For development, with hot reload:** run the API as above in one terminal, and `npm run dev` in `web/` in another, then open http://localhost:5173.

---

## Using AgentArchitect

1. **Pick a floor plan** in the top bar. Five example plans are included (an office, a hospital, a school, a borderline case and a fully compliant office). **Add floor plan…** in the same menu adds your own JSON plan.
2. **Choose an agent** in the left column and **run it**. Each tool step is shown as it runs.
3. **Read the result.** Findings appear on the drawing and in the **Findings** list. Click a finding to circle it on the plan, or click a room to list only its findings. The **Report** tab has the agent's written answer.
4. **Ask follow-up questions** in the **Follow-up** tab, up to 10 per run. The agent keeps the plan, the measurements and its report in mind.

Good to know:

- The Diagnoser and the Advisor build on your latest Egress Validator run for the same plan, and offer to run it first if needed.
- To parse a drawing, choose the **Floor Plan Parser**, add a DXF, PDF, image or JSON file in its **Drawing** menu, and run it. The result is previewed on the sheet, and **Save as floor plan** adds it to the plan menu. DWG files aren't supported; convert them to DXF first, for example with the free ODA File Converter.
- **New agent** opens the agent builder. New agents must be about civil engineering, are saved to `user_agents/`, and can be deleted later. Built-in agents can't be deleted.
- Both side bars can be hidden from the top bar or resized by dragging their edges. The agent list also folds to an icon strip.
- Plans and drawings you add are copied into `user_plans/` and `user_sources/`. Removing them deletes only the copy, never your original file.

<details>
<summary>DXF layer names the parser recognises</summary>

| Entity | Layers |
|---|---|
| Walls | `A-WALL`, `WALL`, `WALLS`, `S-WALL`, `AR-WALL` |
| Doors | `A-DOOR`, `DOOR`, `DOORS`, `AR-DOOR` |
| Rooms | `A-ROOM`, `ROOM`, `ROOMS`, `A-AREA`, `SPACE` |
| Corridors | `A-CORRIDOR`, `CORRIDOR`, `HALL`, `HALLWAY` |
| Windows | `A-GLAZ`, `WINDOW`, `WIN` |

On other layers, closed polylines become rooms or corridors (by their proportions), arcs become doors and lines become walls.

</details>

---

## Online demo

**[agent-architect-demo.vercel.app](https://agent-architect-demo.vercel.app)** is a read-only demo for visitors:

- The agents answer from saved answers for the example plans, without calling the model. The findings, score and drawing are still measured live by the tools. A plan without a saved answer gets a report written from the tool results.
- Adding or removing plans, drawings and agents, saving parsed plans and follow-up questions are switched off. The Floor Plan Parser reads the example plans as its drawings.

<details>
<summary>Deploying your own copy to Vercel</summary>

1. On vercel.com, choose **Add New → Project**, import the repository, and pick the **FastAPI** app when Vercel lists the apps it found.
2. Deploy. No settings or environment variables are needed: `vercel.json` builds the interface, `pyproject.toml` lists the server packages and points Vercel at `server.py`, and `.python-version` selects Python 3.13.

Demo mode turns itself on when Vercel sets `VERCEL=1`. To try it locally, set `AA_DEMO=1` before starting the API (`$env:AA_DEMO="1"` in PowerShell); `AA_DEMO=0` turns it off, even on Vercel.

If you add `GEMINI_API_KEY` to the Vercel project, the demo uses the live model, but follow-up questions stay off, because Vercel may answer each request from a different copy of the server. A public page with your key lets anyone use your quota, so add a limit on runs first.

</details>

---

## Configuration

| Setting | Where |
|---|---|
| Gemini API key | `GEMINI_API_KEY` in `.env` |
| Model | `MODEL` and `VISION_MODEL` in `llm/gemini_client.py` (both `gemini-flash-lite-latest`) |
| Backup models | `FALLBACK_MODELS` in `llm/gemini_client.py`, tried in order. One model call, including retries and backups, is capped at `MAX_TOTAL_SECONDS` (60 s). |
| P118 limits | `config.py`: travel distances, door and corridor widths, exit capacity and more |
| Online demo | `AA_DEMO=1` / `AA_DEMO=0` (see [Online demo](#online-demo)) |

To check which models your key can use, and why any fail, run:

```powershell
venv\Scripts\python scripts\check_models.py
```

---

## Development

Run the tests:

```powershell
venv\Scripts\python -m pytest
```

All tests run offline except `test_full_pipeline_with_llm`, which calls the Gemini API when a key is set in `.env`. To stay offline:

```powershell
venv\Scripts\python -m pytest -k "not full_pipeline_with_llm"
```

Check the interface for type errors, lint it and build it:

```powershell
cd web
npx tsc -b
npm run lint
npm run build
```

`requirements.txt` and `pyproject.toml` must list the same server packages (Vercel installs from `pyproject.toml`). A test checks this.

---

## Project structure

```
.
├── api/                     # FastAPI server for the interface
│   ├── app.py               # Endpoints: agents, plans, drawings, runs, demo mode
│   ├── plans.py, sources.py # Floor plans and drawings you add
│   ├── model_errors.py      # Plain explanations for model errors
│   └── tool_report.py       # Report written from tool results
├── web/                     # Interface (React, TypeScript, Vite)
│   └── src/
│       ├── App.tsx          # Layout and state: plans, agents, runs
│       ├── components/      # Drawing, agent list, run panel, learning views, builder
│       ├── plan.ts          # Drawing geometry
│       └── wording.ts       # Plain-language names for tools and rules
├── engine/                  # Agent runner, prompts, conversations, saved answers
├── llm/gemini_client.py     # Gemini client: retries, backup models, time limit, vision
├── tools/                   # Validator, pathfinding, checker, exit load, routes, schedule, metrics, DXF
├── models/                  # Agent, floor plan, violation and chat models
├── data/
│   ├── agents/              # Built-in agent definitions
│   ├── floor_plans/         # Example floor plans
│   └── cache/               # Saved answers for the example plans
├── prompts/                 # Prompt templates for Plain prompting
├── desktop.py               # Desktop app: the interface in its own window
├── server.py                # Entry point for hosting (Vercel)
├── config.py                # P118 limits, paths, demo mode
├── scripts/                 # Model check, icon generator, cache tools
├── assets/                  # App icon
├── docs/                    # README screenshot
├── tests/                   # API, engine, tools, models, demo mode
├── requirements.txt         # Server packages
├── requirements-desktop.txt # Server packages plus pywebview
├── pyproject.toml           # Server packages and entry point for Vercel
└── vercel.json              # Vercel build settings
```

---

## Tech stack

- **Python** engine: tools, agent runner and Gemini client
- **FastAPI** for the API
- **React**, **TypeScript** and **Vite** for the interface
- **pywebview** (Edge WebView2) for the desktop window
- **Google Gemini API** (`gemini-flash-lite-latest`, with `gemini-3.5-flash-lite` and `gemini-3.5-flash` as backups) for agents and vision
- **ezdxf** for DXF files, **Pillow** for images
- **Vercel** for the online demo

---

## License

Licensed under the **GNU General Public License v3.0**. See [LICENSE](LICENSE) and [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).

Copyright (c) 2026 Moga Vlad-Mihai, Matenciuc George-Sebastian, Micle Ana-Maria, Mudure Naomi-Aida (The Bity Ministry of Vibes & Prayers).
