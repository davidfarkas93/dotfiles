"""Render shared dotfiles in temporary homes. No login scripts are run."""
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def verify(home, mode):
    env = {"HOME": str(home), "PATH": os.environ["PATH"]}
    if mode == "work":
        launcher = ROOT / "work-dots"
        (home / ".zprofile").write_text("previous")
        (home / ".gitconfig").write_text("unchanged")
        subprocess.check_output([launcher, "preview"], env=env)
        assert (home / ".zprofile").read_text() == "previous"
        subprocess.check_output([launcher, "apply"], env=env)
        assert b"match" in subprocess.check_output([home / ".local/bin/work-dots"], env=env)
        assert (home / ".config/keyclu/favorites.keyclu").read_bytes() == (ROOT / "dot_config/keyclu/favorites.keyclu").read_bytes()
        assert os.access(home / ".local/bin/keyclu-favorites", os.X_OK)
        rc = (home / ".zshrc").read_text()
        assert rc.index("/opt/homebrew/bin") < rc.index("zoxide init zsh")
        subprocess.run(["/bin/zsh", "-fn", home / ".zshrc"], check=True)
        backup = next((home / ".local/state/work-dots").glob("*/.zprofile"))
        assert backup.read_text() == "previous"
        assert (home / ".gitconfig").read_text() == "unchanged"
        for path in (".ssh", ".local/bin/claude", ".config/atuin-ai-server", ".Brewfile", ".codex"):
            assert not (home / path).exists()
    else:
        config = home / "config.toml"
        config.touch()
        if mode == "private":
            fragments = home / ".config/dev-toolkit/chezmoi"
            fragments.mkdir(parents=True)
            for name in ("git-identity", "ssh-hosts", "zed-ssh-connections", "zed-context-servers"):
                text = f'"{name}": [],\n' if name.startswith("zed") else "# fixture\n"
                (fragments / name).write_text(text)
        subprocess.run(["chezmoi", "--config", config, "--cache", home / "cache",
                        "--persistent-state", home / "state", "--source", ROOT,
                        "--destination", home, "--no-tty", "apply", "--exclude", "scripts"],
                       env=env, check=True)
        assert not (home / "work-dots").exists()
        assert not (home / "tests").exists()
    shell = (home / ".zshrc").read_text()
    assert shell.index("/opt/homebrew/bin") < shell.index("zoxide init zsh")
    assert not (home / "launcher").exists()
    text = (home / ".config/zed/settings.json").read_text()
    settings = json.loads(re.sub(r"(?m)^\s*//.*$", "", text))
    assert settings["edit_predictions"]["provider"] == "ollama"
    assert "claude-acp" in settings["agent_servers"]
    assert ("zed-ssh-connections" in settings) == (mode == "private")
    assert ("homeassistant-token" in (home / ".zshrc").read_text()) == (mode != "work")
    for path in (".config/atuin/config.toml", ".aerospace.toml", ".config/ghostty/config"):
        assert (home / path).read_bytes() == (ROOT / ("dot_" + path[1:])).read_bytes()


for profile in ("work", "generic", "private"):
    with tempfile.TemporaryDirectory() as folder:
        verify(Path(folder).resolve(), profile)
        print(profile, "passed")

with tempfile.TemporaryDirectory() as folder:
    render = runpy.run_path(str(ROOT/"work-dots"))["render"]
    dest = render(Path(folder).resolve(), vm=True)
    assert {str(p.relative_to(dest)) for p in dest.rglob("*") if p.is_file()} == {
        ".zshrc", ".zimrc", ".p10k.zsh", ".zprofile", ".config/atuin/config.toml"}
    shell = (dest/".zshrc").read_text()
    for part in ("zoxide init zsh", "atuin init zsh", "mise activate zsh", "vm_label", "alias j=", "zimfw.zsh"):
        assert part in shell
    assert (dest/".p10k.zsh").read_bytes() == (ROOT/"dot_p10k.zsh").read_bytes()
    assert (dest/".zimrc").read_bytes() == (ROOT/"private_dot_zimrc").read_bytes()
    for part in ("/Applications/", "homebrew", "security find-", "codex()"):
        assert part not in shell + (dest/".zprofile").read_text()
    history = (dest/".config/atuin/config.toml").read_text()
    assert "auto_sync = false" in history and "[ai]" not in history
    print("dev-vm passed")
