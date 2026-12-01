"""Remove the SWE-bench Docker images and leftover eval containers to reclaim disk.

Only touches images under swebench/sweb.eval.* (SWE-bench) or starryzhang/sweb.eval.*
(SWE-bench-Live), and containers named sbx-* (agent runs) or sweb.eval.* (grader).
Results are kept; re-grading later just re-pulls the images.

Usage:
  uv run python -m spelleval.cleanup         # dry run: list what would be removed
  uv run python -m spelleval.cleanup --yes   # remove
"""

import argparse
import subprocess


def lines(*cmd: str) -> list[str]:
    out = subprocess.run(cmd, check=True, text=True, capture_output=True).stdout
    return [l for l in out.splitlines() if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true", help="actually remove (default: dry run)")
    args = ap.parse_args()

    containers = [
        c for c in lines("docker", "ps", "-a", "--format", "{{.Names}}")
        if c.startswith(("sbx-", "sweb.eval."))
    ]
    images = [
        i for i in lines("docker", "images", "--format", "{{.Repository}}:{{.Tag}}")
        if i.startswith(("swebench/sweb.eval.", "starryzhang/sweb.eval."))
    ]
    running = lines("docker", "ps", "--format", "{{.Names}}")
    busy = [c for c in containers if c in running]
    print(f"{len(containers)} eval containers ({len(busy)} running), {len(images)} SWE-bench images")
    if not args.yes:
        print("dry run; pass --yes to remove")
        return
    if busy:
        raise SystemExit(f"eval still running ({', '.join(busy[:3])}); stop it first")
    if containers:
        subprocess.run(["docker", "rm", "-f", *containers], check=True, capture_output=True)
    for i in range(0, len(images), 20):
        subprocess.run(["docker", "rmi", *images[i : i + 20]], check=False)
    subprocess.run(["docker", "system", "df"], check=False)


if __name__ == "__main__":
    main()
