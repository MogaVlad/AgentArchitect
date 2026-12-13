<div align="center">

<img src="assets/agentarchitect.png" alt="AgentArchitect logo" width="88" />

# AgentArchitect

**AI agents that review floor plans for fire safety**

[**Try the online demo →**](https://agent-architect-demo.vercel.app)

![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue)
![Python 3.13](https://img.shields.io/badge/python-3.13-blue)
![React + FastAPI](https://img.shields.io/badge/stack-React%20%2B%20FastAPI-informational)

</div>

AgentArchitect helps civil engineers check a building's floor plan against **P118/1-2025**, the Romanian fire-safety standard. You give it a plan, and its AI agents find the problems, mark them on the drawing, explain why they matter and suggest how to fix them.

Engineers can already paste a plan into a chatbot, but the chatbot guesses the distances and the rules, and nobody can verify its answer. In AgentArchitect, **tools do the measuring and the AI does the explaining**. Every finding comes with the measured value, the limit and, where there is one, the P118 article. The limits were taken from the [official text](https://legislatie.just.ro/Public/DetaliiDocumentAfis/295705), but no fire-safety engineer has reviewed them yet. The score and the pass or fail result never come from the AI.

It supports an engineer's review and doesn't replace it: the agents recommend, the engineer decides.

![AgentArchitect reviewing the Example Office floor plan, with findings marked on the drawing and listed beside it](docs/screenshot.jpg)

## Features

- **A full review in four steps.** Four agents read the plan, check it, explain the problems and propose fixes.
- **Findings on the drawing.** The plan is drawn like an architect's sheet, with a marker for each problem. Click a finding to circle it, or click a room to see only its findings.
- **Your own drawings.** Reads DXF, PDF, image and JSON floor plans. Five example plans are included.
- **Follow-up questions.** Ask an agent about its report. It remembers the plan, the measurements and what it already told you.
- **Your own agents.** Build an agent without code: choose its goal, inputs, outputs, rules and tools.
- **Prompt or agent.** See the same job done with a plain prompt and with an agent, side by side.
- **Works when the AI doesn't.** If the model is busy or unreachable, the app tries backup models, then uses a saved answer or writes a report from the tool results, and tells you which one you're reading.

## The agents

| Step | Agent | Its role | Tools it uses |
|:---:|---|---|---|
| 1 | **Floor Plan Parser** | Turns a drawing into a structured plan the other agents can read | DXF parser, vision parser |
| 2 | **Egress Validator** | Checks the plan against P118 and lists every problem | P118 validator, evacuation pathfinding, structural checker, exit load, blocked route check, room schedule |
| 3 | **Evacuation Diagnoser** | Explains the problems in plain language, ranked by the risk to people | Compliance metrics |
| 4 | **Exit Placement Advisor** | Proposes fixes, ranked by impact against effort | P118 validator, evacuation pathfinding, exit load, new exit check |

## The tools

The tools are ordinary code, so the same plan always gives the same measurements. The one exception is the vision parser, which uses AI to read images. Agents you build can use any of them.

| Tool | What it does |
|---|---|
| **P118 validator** | Checks route lengths, the number and capacity of exits, door and corridor widths and emergency lighting, with the limits for that type of building, and warns about values close to a limit |
| **Evacuation pathfinding** | Finds the shortest way out of every room with Dijkstra's algorithm, measured door to door |
| **Structural checker** | Finds rooms with no way out, dead-end corridors that are too long, overlapping spaces and missing or wrong data |
| **Exit load** | Works out which exit each room's occupants will use, and whether that exit is wide enough for them |
| **Blocked route check** | Blocks each corridor, exit and shared door in turn and lists the rooms that would be trapped |
| **Room schedule** | Measures every space and compares it with its declared area |
| **New exit check** | Tries one more exit on every wall that faces outside and measures which findings it would remove |
| **Compliance metrics** | Counts the findings by severity and calculates the score and the pass or fail result |
| **DXF parser** | Reads rooms, corridors, doors and walls from CAD files |
| **Vision parser** | Reads PDFs and images with Gemini Vision |

## Setup

To look around without installing anything, open the [online demo](https://agent-architect-demo.vercel.app). It runs the real tools on the example plans, but uses saved answers instead of calling the AI.

To run the full app, you need:

- [Git](https://git-scm.com/downloads)
- [Python 3.13](https://www.python.org/downloads/)
- [Node.js](https://nodejs.org/) 22.12 or later
- A free Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey). This is optional: without it, the tools still check any JSON plan, and the report is a saved answer or is written from the tool results.

The commands below are for Windows PowerShell.

**1. Download the project**

```powershell
git clone https://github.com/MogaVlad/AgentArchitect.git
cd AgentArchitect
```

**2. Install the Python packages**

```powershell
py -3.13 -m venv venv
venv\Scripts\python -m pip install -r requirements-desktop.txt
```

**3. Add your Gemini API key** (optional)

Create a file named `.env` in the project folder with this line. Git ignores the file, so your key stays on your computer.

```
GEMINI_API_KEY=your_key_here
```

**4. Start the app**

```powershell
venv\Scripts\python desktop.py
```

The first start takes a little longer, because it builds the interface. It also puts an **AgentArchitect** shortcut on your desktop, so next time you can open it like any other app.

<details>
<summary><b>Run it in a browser instead</b> (also for macOS and Linux)</summary>

<br>

Follow steps 1 to 3, then build the interface and start the server:

```powershell
cd web
npm install
npm run build
cd ..
venv\Scripts\python -m uvicorn server:app --port 8000
```

Open http://localhost:8000.

On macOS and Linux, use `python3.13` instead of `py -3.13`, `venv/bin/python` instead of `venv\Scripts\python`, and `requirements.txt` instead of `requirements-desktop.txt`.

</details>

## Using the app

1. **Pick a floor plan** in the top bar, or add your own JSON plan there. To use a DXF, PDF or image, add it in the **Floor Plan Parser**, run the agent, choose the building type and its fire stability level, then choose **Save as floor plan**.
2. **Run the Egress Validator** to check the plan.
3. **Read the findings** on the drawing and in the list. The **Report** tab has the agent's written answer.
4. **Run the Evacuation Diagnoser and the Exit Placement Advisor** for the explanation and the fixes. They build on the check you just ran.
5. **Ask follow-up questions** in the **Follow-up** tab, up to 10 per run.

To see which P118 rules are checked, or to change the AI model, the limits or the DXF layer names, or to host your own demo, see [Configuration](docs/configuration.md).

## Who built it

AgentArchitect began at the **PoliHack v19** hackathon in April 2026, where the four of us built the first version as a Python desktop app and placed 4th in the App Development category. Since November 2026, Vlad and Naomi have kept improving it: it has a new interface, more tools, more accurate measurements and an online demo.

| | At the hackathon | Since then |
|---|---|---|
| **Vlad-Mihai Moga**<br>[@MogaVlad](https://github.com/MogaVlad) | Team lead. Came up with the idea, and gave the pitch and live demo. Built the shared data models and example plans, and the first working agent builder, agent runner and prompt-or-agent comparison. | Redesigned the app and rebuilt its interface in React with a FastAPI server. Added the exit load, blocked route, room schedule and new exit tools, the backup AI models, the new desktop app and the online demo. |
| **Naomi-Aida Mudure**<br>[@mnaomii](https://github.com/mnaomii) | Built the agent engine: prompts, follow-up conversations, the Gemini connection and saved answers. Added DXF support. | Made the measurements more accurate, removed duplicate findings, made runs stop properly, secured the local server and set up automatic test runs. |
| **George-Sebastian Matenciuc**<br>[@MatenciucSebastian](https://github.com/MatenciucSebastian) | Built the measuring tools: the P118 validator, pathfinding, structural checker and metrics. Wrote the agent definitions and moved the app to PyQt6. | |
| **Ana-Maria Micle**<br>[@ana-m-13](https://github.com/ana-m-13) | Designed and built the look of the original desktop app: its screens, light and dark themes, icons and animations. | |

## License

[GNU General Public License v3.0](LICENSE). The licenses of the packages we use are in [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt).

Copyright (c) 2026 Moga Vlad-Mihai, Matenciuc George-Sebastian, Micle Ana-Maria, Mudure Naomi-Aida (The Bity Ministry of Vibes & Prayers).
