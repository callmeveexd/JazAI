# Model advisor and model switching

JazAI can look at your computer, suggest which `qwen3.5` model it can run comfortably, and switch to it
from the Settings page. It never downloads or changes a model without asking you first.

## In the app

Open **Settings**, then the **Model** section:

1. **Check model fit for this computer** shows a report and selects the recommended model.
2. **Switch to the selected model** asks for confirmation, downloads the model if needed, tests it with a
   short question, and only then saves it. If anything fails, JazAI keeps using the model it had before.

The choice is saved in `%LOCALAPPDATA%\JazAI\config\model.json`. The first time, JazAI uses `qwen3.5:2b`.

**Restart the memory service after switching.** The Hindsight memory service reads the model name when it
starts, so it keeps using the old model until it restarts. Until then, two models may take turns in memory,
which is slower. Close JazAI and open it again. If the memory service was started outside JazAI, end
`hindsight-api.exe` in Task Manager first.

## From the command line

```powershell
$env:PYTHONPATH = "src"
py -m app.core.model_advisor
```

Use `--current qwen3.5:4b` to check a different model, or `--json` for machine-readable output.

## What it looks at

- Total and free memory (RAM)
- Graphics card and its video memory (NVIDIA cards only, read with `nvidia-smi`)
- CPU core count
- Free disk space where Ollama keeps its models

## How it decides

Rules of thumb, not measurements:

- A model needs about its download size plus 1.5 GB.
- On a graphics card it can use the card's memory minus 1 GB.
- In system memory it can use the smaller of 75% of total memory, or total memory minus 4.5 GB
  (3 GB for Windows and other programs, 1.5 GB for JazAI's memory service and window).
- "Comfortable" means using at most 90% of that budget.
- Without a supported graphics card, only models up to 4B are recommended, and only up to 2B on computers
  with fewer than 8 CPU cores, because larger ones answer slowly. They can still appear under "Also possible".
- A model is only recommended if there is enough free disk space for it plus 5 GB.
- Other graphics cards (AMD, Intel) are noted, but their memory is not read, so the advice assumes the CPU.
- It warns when less memory is free right now than the recommended model needs.

## Changing the model list

Sizes come from https://ollama.com/library/qwen3.5. To add or change models, create
`%LOCALAPPDATA%\JazAI\config\model_catalog.json`:

```json
[
  {"tag": "qwen3.5:2b", "params_b": 2.0, "download_gb": 3.1},
  {"tag": "qwen3.5:9b", "params_b": 9.0, "download_gb": 7.6, "aliases": ["qwen3.5:latest"]}
]
```

If the file is invalid, JazAI ignores it and uses the built-in list.
