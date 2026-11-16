# Local video edit

A skill pack for [Agensi](https://www.agensi.io/sell). Each skill does one job. The agent measures a local file, shows a keep-list, and renders only after that list is accepted.

Every script uses the Python standard library and FFmpeg already installed on the machine. Scripts do not install packages, do not call the network, and do not read other files in this pack. Agensi runs each script from a temporary copy, so the command in that skill's `SKILL.md` is the whole interface.

## Zip for upload

Zip this folder, not the parent `agensi` directory and not the older `local-video-rough-cut.zip`. [Agensi's packaging guide](https://www.agensi.io/docs/packaging) expects one top-level folder:

```text
local-video-edit/
├── README.md
├── shared/
└── skills/
    ├── clip-section/SKILL.md
    ├── concat-media/SKILL.md
    ├── fade-video/SKILL.md
    └── render-edl/SKILL.md
```

The diagram shows the shape. `skills/` has one folder per job, including measuring, clipping a section, joining clips, fades, and rendering a keep-list.

From the repository root:

```powershell
Compress-Archive -Path agensi\local-video-edit -DestinationPath local-video-edit.zip
```
