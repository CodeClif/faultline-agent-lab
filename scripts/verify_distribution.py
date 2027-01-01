"""Build twice, verify wheel reproducibility and exercise clean installed entry points."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile
import tarfile

ROOT = Path(__file__).resolve().parents[1]

def run(args, cwd, env=None, expected=0):
    result = subprocess.run([str(x) for x in args], cwd=cwd, env=env, capture_output=True, text=True)
    if result.returncode != expected:
        raise RuntimeError(f"{args}: expected {expected}, got {result.returncode}\n{result.stdout}\n{result.stderr}")
    return result.stdout

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    env = dict(os.environ, SOURCE_DATE_EPOCH="1798761600", PYTHONHASHSEED="0", PYTHONUTF8="1")
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)
    with tempfile.TemporaryDirectory(prefix="faultline-release-") as directory:
        temp = Path(directory)
        wheels = []
        for i in (1, 2):
            source = temp / f"source-{i}"
            shutil.copytree(ROOT, source, ignore=shutil.ignore_patterns(".git", ".github", ".venv*", "__pycache__", "*.egg-info", "build", "dist", "report.json"))
            output = temp / f"dist-{i}"
            output.mkdir()
            run([sys.executable, "-c", "import sys; import setuptools.build_meta as b; b.build_wheel(sys.argv[1])", output], source, env)
            wheels.append(next(output.glob("*.whl")))
            if i == 1:
                run([sys.executable, "-c", "import sys; import setuptools.build_meta as b; b.build_sdist(sys.argv[1])", output], source, env)
        if wheels[0].read_bytes() != wheels[1].read_bytes():
            raise RuntimeError("wheel not reproducible with identical pinned tools")
        with zipfile.ZipFile(wheels[0]) as archive:
            names = archive.namelist()
            if not any(n.endswith("/licenses/LICENSE") for n in names) or not any(n.endswith("faultline/cli.py") for n in names):
                raise RuntimeError("wheel missing licence or CLI")
            if any(".venv" in n or n.endswith(".db") or "__pycache__" in n for n in names):
                raise RuntimeError("unexpected private or generated content in wheel")
        source_archive = next(wheels[0].parent.glob("*.tar.gz"))
        with tarfile.open(source_archive) as archive:
            names = [n.split("/", 1)[-1] for n in archive.getnames()]
            for required in ["LICENSE","README.md","docs/baseline-report.json","docs/evidence/openai-agents-checkpoints.json","tests/test_reporting.py","requirements-agents.txt","requirements-build.txt"]:
                if required not in names:
                    raise RuntimeError(f"sdist missing {required}")
            if any(".venv" in n or n.endswith(".db") or "__pycache__" in n or n.startswith(".git/") for n in names):
                raise RuntimeError("unexpected private or generated content in source archive")
        venv = temp / "installed"
        run([sys.executable,"-m","venv",venv], temp, env)
        scripts = venv / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        cli = scripts / ("faultline.exe" if os.name == "nt" else "faultline")
        run([python, "-m", "pip", "install", "--no-index", "--no-deps", wheels[0]], temp, env)
        run([python, "-m", "pip", "check"], temp, env)
        run([python, "-I", "-c", "import faultline, sys; from pathlib import Path; assert Path(faultline.__file__).is_relative_to(Path(sys.prefix))"], temp, env)
        version = run([cli,"--version"], temp, env).strip()
        evidence = temp / "installed-report.json"
        run([cli,"run","--policy","keyed-retry","--strict","--json",evidence],temp,env)
        run([cli,"run","--transport","http","--policy","blind-retry","--fault","lost-ack","--strict"],temp,env,expected=1)
        run([cli,"render",evidence,"--output",temp/"installed-report.md"],temp,env)
        for existing in [ROOT/"docs/baseline-report.json",*sorted((ROOT/"docs/evidence").glob("*.json"))]:
            run([cli,"render",existing],temp,env)
        run([python,"-m","faultline","--policy","keyed-retry","--fault","none","--strict"],temp,env)
        print(f"Installed {version}; strict gates, all three report schemas and legacy entry point verified.")
        print(f"Reproduced wheel SHA-256: {sha(wheels[0])}")
        print(f"Source archive SHA-256 (this build): {sha(source_archive)}")
        dist = ROOT / "dist"
        dist.mkdir(exist_ok=True)
        for item in (wheels[0], source_archive):
            shutil.copy2(item, dist / item.name)
        (dist/"SHA256SUMS").write_text("".join(f"{sha(item)}  {item.name}\n" for item in (wheels[0],source_archive)),encoding="utf-8",newline="\n")

if __name__ == "__main__":
    main()
