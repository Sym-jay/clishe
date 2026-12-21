"""Tests for knowledge.py - the offline command dictionary and error-pattern
matcher. No network, no providers, no AI - these should be fast and free."""
import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from knowledge import lookup_command, format_explanation, diagnose_error


# ---------- lookup_command ----------

def test_lookup_known_command():
    entry = lookup_command("ls -la")
    assert entry is not None
    assert "summary" in entry


def test_lookup_uses_first_word_only():
    entry = lookup_command("chmod 755 script.sh")
    assert entry is not None
    assert "permission" in entry["summary"].lower()


def test_lookup_unknown_command_returns_none():
    assert lookup_command("some-made-up-tool --flag") is None


def test_lookup_empty_string_returns_none():
    assert lookup_command("") is None
    assert lookup_command("   ") is None


def test_lookup_handles_unbalanced_quotes_without_crashing():
    # shlex.split raises ValueError on unbalanced quotes - make sure we
    # degrade gracefully instead of propagating the exception.
    result = lookup_command('echo "unterminated')
    assert result is None or isinstance(result, dict)


# ---------- format_explanation ----------

def test_format_explanation_includes_summary():
    entry = {"summary": "Does a thing.", "flags": {}, "example": None}
    text = format_explanation(entry)
    assert "Does a thing." in text


def test_format_explanation_includes_danger_warning():
    entry = {"summary": "Deletes stuff.", "danger": "Be careful!"}
    text = format_explanation(entry)
    assert "Be careful!" in text
    assert "⚠" in text


def test_format_explanation_includes_flags():
    entry = {"summary": "Lists things.", "flags": {"-l": "long format"}}
    text = format_explanation(entry)
    assert "-l" in text
    assert "long format" in text


# ---------- diagnose_error ----------

def test_diagnose_permission_denied():
    hint = diagnose_error("bash: ./script.sh: Permission denied")
    assert hint is not None
    assert "permission" in hint.lower()


def test_diagnose_no_such_file():
    hint = diagnose_error("cat: missing.txt: No such file or directory")
    assert hint is not None


def test_diagnose_is_case_insensitive():
    hint_lower = diagnose_error("permission denied")
    hint_upper = diagnose_error("PERMISSION DENIED")
    assert hint_lower is not None
    assert hint_lower == hint_upper


def test_diagnose_unmatched_error_returns_none():
    assert diagnose_error("a completely novel error string xyz123") is None


def test_diagnose_empty_string_returns_none():
    assert diagnose_error("") is None
    assert diagnose_error(None) is None


# ---------- per-flag explanations ----------

from knowledge import explain_flags


def test_combined_short_flags_are_split():
    entry = lookup_command("tar -xzvf a.tgz")
    known, unknown = explain_flags("tar -xzvf a.tgz", entry)
    assert [f for f, _ in known] == ["-x", "-z", "-v", "-f"]
    assert unknown == []


def test_old_style_tar_flags_without_dash():
    entry = lookup_command("tar xzvf a.tgz")
    known, _ = explain_flags("tar xzvf a.tgz", entry)
    assert [f for f, _ in known] == ["-x", "-z", "-v", "-f"]


def test_unknown_flags_are_reported():
    entry = lookup_command("ls -laZ")
    known, unknown = explain_flags("ls -laZ", entry)
    assert [f for f, _ in known] == ["-l", "-a"]
    assert unknown == ["-Z"]


@pytest.mark.parametrize("command,flags", [
    ("awk -F, '{print $1}' data.csv", ["-F"]),
    ("cut -d: -f1 /etc/passwd", ["-d", "-f"]),
])
def test_a_value_attached_to_a_flag_is_not_read_as_more_flags(command, flags):
    known, unknown = explain_flags(command, lookup_command(command))
    assert [f for f, _ in known] == flags
    assert unknown == []


@pytest.mark.parametrize("command", [
    "ip -br addr", "ss -tlnp", "ping -c 4 example.com", "dig +short example.com",
    "traceroute -n example.com", "nc -zv example.com 443", "nmap -sn 192.168.1.0/24",
    "sed -i s/a/b/ notes.txt", "sort -rh", "uniq -c", "tr -d x", "xargs -r rm", "tee -a log.txt",
])
def test_networking_and_text_tools_explain_every_flag_used(command):
    known, unknown = explain_flags(command, lookup_command(command))
    assert known and unknown == [], (known, unknown)


def test_subcommands_are_explained():
    entry = lookup_command("git status")
    known, _ = explain_flags("git status", entry)
    assert known and known[0][0] == "status"


def test_sudo_is_skipped():
    assert lookup_command("sudo apt install htop") is lookup_command("apt")


def test_format_explanation_mentions_used_flags():
    entry = lookup_command("grep -rn foo .")
    text = format_explanation(entry, "grep -rn foo .")
    assert "In 'grep -rn foo .'" in text
    assert "-r" in text and "-n" in text
    assert "Common flags" not in text


def test_format_explanation_without_flags_lists_common_ones():
    entry = lookup_command("chmod 755 x")
    text = format_explanation(entry, "chmod 755 x")
    assert "Common flags" in text


# ---------- programs that aren't installed ----------

import pytest  # noqa: E402
@pytest.mark.parametrize("command,expected", [
    ("git add .", {"add": "stage"}),
    ("git remote add origin https://example.com/x.git", {"remote": "online copies", "add": "link this project"}),
    ("git stash push -m wip", {"push": "aside", "-m": "message"}),
    ("git push -u origin main", {"push": "upload", "-u": "remember"}),
    ("git switch -c new", {"switch": "another branch", "-c": "create the branch"}),
    ("git commit -am fix", {"-a": "already tracks", "-m": "message"}),
    ("git branch -m new", {"-m": "rename"}),
    ("git reset --hard HEAD~1", {"--hard": "throw away"}),
    ("7z x a.7z -ophotos", {"x": "keeping the folders", "-o": "unpack into"}),
    ("sudo systemctl enable --now ssh", {"enable": "computer starts", "--now": "right away"}),
])
def test_notes_fit_the_subcommand(command, expected):
    known, unknown = explain_flags(command, lookup_command(command))
    assert unknown == []
    notes = dict(known)
    for flag, words in expected.items():
        assert words in notes[flag], (flag, notes)
    assert set(notes) <= set(expected) | {command.split()[1]}


from knowledge import missing_program_hint, output_guide  # noqa: E402


@pytest.mark.parametrize("family,expected", [
    (["pop", "ubuntu", "debian"], "sudo apt install dnsutils"),
    (["fedora"], "sudo dnf install bind-utils"),
    (["endeavouros", "arch"], "sudo pacman -S bind"),
    (["opensuse-tumbleweed", "opensuse"], "sudo zypper install bind-utils"),
    (["alpine"], "sudo apk add dig"),
])
def test_install_hint_uses_the_distros_package_manager(family, expected):
    assert expected in missing_program_hint("dig", family)


def test_install_hint_same_name_package():
    assert "sudo apt install htop" in missing_program_hint("htop", ["ubuntu"])


def test_install_hint_unknown_distro_stays_generic():
    hint = missing_program_hint("htop", ["nixos"])
    assert "isn't installed" in hint and "sudo" not in hint


def test_python_points_to_python3():
    assert "python3" in missing_program_hint("python", ["ubuntu"])


def test_command_not_found_names_the_program():
    hint = diagnose_error("bash: line 3: htop: command not found")
    assert "'htop' isn't installed" in hint


@pytest.mark.parametrize("error,expected", [
    ("git@github.com: Permission denied (publickey).", "SSH key"),
    ("error: externally-managed-environment", "virtual environment"),
    ("E: Could not open lock file /var/lib/dpkg/lock-frontend", "sudo"),
    ("E: Unable to locate package htopp", "apt update"),
    ("fatal: not a git repository (or any of the parent directories): .git", "git init"),
    ("curl: (6) Could not resolve host: example.invalid", "internet"),
    ("cp: failed: No space left on device", "disk is full"),
    ("touch: cannot touch 'a.txt': Read-only file system", "doesn't allow writes"),
    ("Error: listen tcp :8080: bind: Address already in use", "already using"),
    ("bash: /usr/bin/rm: Argument list too long", "too many files"),
    ("Segmentation fault (core dumped)", "crashed"),
    ("! [rejected] main -> main (non-fast-forward)", "git pull"),
    ("! [rejected] main -> main (fetch first)", "git pull"),
    ("fatal: refusing to merge unrelated histories", "--allow-unrelated-histories"),
    ("ping: exampel.invalid: Name or service not known", "spelling"),
    ("ssh: connect to host 10.0.0.9 port 22: No route to host", "can't be reached"),
    ("Host key verification failed.", "ssh-keygen -R"),
    ("ssl.SSLCertVerificationError: certificate verify failed: certificate has expired", "date"),
    ("bash: line 1:  4242 Killed                  python3 big.py", "ran out of memory"),
    ("bash: fork: Cannot allocate memory", "out of memory"),
    ("OSError: [Errno 24] Too many open files: 'a.txt'", "ulimit -n"),
    ("rm: cannot remove 'mnt': Device or resource busy", "still using"),
    ("cat: write error: Broken pipe", "harmless"),
    ("cp: error writing 'b.iso': Disk quota exceeded", "allowed"),
    # These three also contain text an older, more general hint matches
    ("bash: ./app: cannot execute binary file: Exec format error", "uname -m"),
    ("bash: ./s.sh: /bin/bash^M: bad interpreter: No such file or directory", "saved on Windows"),
    ("E: Could not get lock /var/lib/dpkg/lock-frontend. It is held by process 91 (apt)", "still running"),
    ("E: Package 'foo' has no installation candidate", "apt search"),
    ("CONFLICT (content): Merge conflict in a.txt", "git merge --abort"),
    ("You are in 'detached HEAD' state.", "git switch"),
    ("cat: skilled.txt: No such file or directory", "doesn't exist"),
    # npm's text also contains "permission denied", so the npm hint must win
    ("npm ERR! code EACCES\nnpm ERR! Error: EACCES: permission denied, mkdir '/usr/lib/node_modules'", "npm config set prefix"),
    ("npm error code EACCES\nnpm error Error: EACCES: permission denied, mkdir '/usr/lib/node_modules'", "npm config set prefix"),
])
def test_common_beginner_errors_are_explained(error, expected):
    assert expected in diagnose_error(error)


def test_a_node_port_error_is_not_blamed_on_npm():
    assert "npm" not in diagnose_error("Error: listen EACCES: permission denied 0.0.0.0:80")


# ---------- output guides ----------

@pytest.mark.parametrize("command,label", [
    ("ls -la", "ls -l"),
    ("ls", "ls"),
    ("sudo df -h", "df"),
    ("du -sh * | sort -h", "du"),
    ("git status", "git status"),
    ("FOO=1 uptime", "uptime"),
])
def test_output_guide_matches(command, label):
    assert output_guide(command)[0] == label


@pytest.mark.parametrize("command", ["git push", "cat notes.txt", "", "echo 'unterminated"])
def test_output_guide_none(command):
    assert output_guide(command) is None
