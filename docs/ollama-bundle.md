# One-file installer with its own Ollama

The official Ollama Windows zip is about 1.8 GB, almost all of it NVIDIA graphics libraries. JazAI runs on the CPU, so
`tools/build_ollama_cpu.py` keeps `ollama.exe` and the CPU libraries (the right one for each processor is chosen at run time)
and drops the CUDA, ROCm and Vulkan folders. For Ollama 0.40.24 that is about 33 MB (92 MB unpacked).

## Building

```powershell
py tools\build_ollama_cpu.py          # once per Ollama version; downloads the official zip, checks it, trims it
powershell -File tools\build_installer.ps1
```

The first command writes `JazAI-Ollama-CPU-<version>.zip` next to the release files and pins its SHA-256 in
`setup/components.lock.json`. The second puts that zip inside `JazAI-Setup-<version>.exe`.

## What the installer does

- An Ollama that is already installed is never touched.
- Otherwise it unpacks the trimmed copy to `%LOCALAPPDATA%\Programs\JazAI\ollama` (checked against the pinned SHA-256 first). Nothing is downloaded.
- If a setup file has no trimmed package pinned, it falls back to downloading the full Ollama installer, as before.
- JazAI looks in that folder when it needs to start Ollama. Downloaded AI models stay in `%USERPROFILE%\.ollama` and survive uninstall.

Ollama is MIT licensed; its licence ships inside the package (`OLLAMA_LICENSE.txt`). The AI model itself is still downloaded on first setup.
