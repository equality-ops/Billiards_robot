# Firmware workflow preferences

- Unless the user explicitly requests compilation, do NOT run make or a C compiler, flash hardware, or copy old binaries as a new release.
- For requested firmware source changes, use the next firmware-Vx.0 directory under D:\Users\billiards_robot (latest source delivery: V11.0). Preserve earlier versions.
- Include source snapshot, examples, pin assignment TXT, changes/limitations and a manual build script which saves successful build artifacts into that version directory.
- Preserve existing user edits and soft-reset resource cleanup. Never reset/clean/push Git without an explicit request.
- Distinguish static checks from compilation and hardware validation.
