# Building and signing the installer

The setup exe (`JazAI-Setup-X.Y.Z.exe`) is built automatically by GitHub from this repository, so what you download is what the source says. Signing is applied for from the [SignPath Foundation](https://signpath.org), which gives free certificates to open source projects through [SignPath.io](https://signpath.io). **Status: applied for, not yet approved.** Until it is approved the installer is unsigned and Windows SmartScreen may warn on first run; compare the file's SHA-256 with the `.sha256` file next to it on the release page.

## Who does what

One person maintains JazAI ([callmeveexd](https://github.com/callmeveexd)) and holds every role: author, reviewer of outside changes, and approver of each signing request. Each release is signed only after that person approves the request in SignPath. Outside contributions are reviewed before they are merged.

## The release routine

1. Bump `VERSION`, add a `## [X.Y.Z]` section to `CHANGELOG.md` (what changed, in plain words) and commit both. `py tools\release_notes.py X.Y.Z` prints the section for the release page.
2. `py tools\make_release.py` builds `JazAI-X.Y.Z.zip` and its checksum. Publish the GitHub release with both files, and do not build them again: a second zip has another checksum.
3. `py tools\pin_release.py X.Y.Z`, then commit and push the lock file (the installer must point at the published zip).
4. On GitHub: **Actions > Build installer > Run workflow**, type the version. Tick *attach_to_release* to have the finished exe and checksum added to the release; otherwise download them from the run's artifacts.

The workflow ([.github/workflows/build-installer.yml](../.github/workflows/build-installer.yml)) runs on GitHub's own Windows machines and: checks the version and the pin, runs the installer tests, downloads the pinned Python installers and the release zip (each checked against its SHA-256 in `setup/components.lock.json`), builds the trimmed CPU-only Ollama package from the official download (checked against its pinned checksum), builds the exe with PyInstaller, and writes its checksum. The exe carries the product name `JazAI` and the release version in its file properties (`tools/make_version_info.py`).

You can still build on your own computer with `tools\build_installer.ps1`; that build is never signed. It works in `%LOCALAPPDATA%\JazAI-InstallerBuild`, copies the finished exe to `..\JazAI-Releases`, and downloads any part that is missing there or that OneDrive keeps only in the cloud.

## Turning signing on (after SignPath approves the project)

1. In SignPath, add the GitHub.com trusted build system and link it to the project, and install the SignPath GitHub App for this repository.
2. In the repository settings add the variable `SIGNPATH_ORGANIZATION_ID` (and `SIGNPATH_PROJECT_SLUG`, `SIGNPATH_SIGNING_POLICY_SLUG` if they differ from `JazAI` and `release-signing`) and the secret `SIGNPATH_API_TOKEN`.
3. In SignPath create an artifact configuration for the uploaded file. A starting point (check SignPath's documentation for the current format):

```xml
<artifact-configuration xmlns="http://signpath.io/artifact-configuration/v1">
  <zip-file>
    <pe-file path="JazAI-Setup-*.exe">
      <authenticode-sign/>
    </pe-file>
  </zip-file>
</artifact-configuration>
```

From then on the workflow submits the exe for signing after the build, waits for you to approve it in SignPath, checks that the returned file has a valid signature, and publishes its checksum.

## SignPath's conditions and where JazAI stands

| Condition | Status |
| --- | --- |
| OSI-approved license, no proprietary parts | MIT; bundled Python and Ollama are unmodified upstream programs (Ollama with graphics libraries removed) |
| Actively maintained, version already released | Yes |
| Automated build from the repository | The workflow above |
| Multi-factor authentication on GitHub and SignPath | Maintainer must have it switched on |
| Code signing policy on the home and download pages | In the [README](../README.md) |
| Privacy policy | [docs/privacy.md](privacy.md) |
| Product name and version in the exe | Set by `tools/make_version_info.py` |
| Uninstall | Run the setup file with `uninstall`; documented in [setup/README.md](../setup/README.md). A Start-menu or Apps & features entry is not built yet |
| Each release approved before signing | Yes, by design |
