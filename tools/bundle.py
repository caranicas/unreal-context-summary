"""Build and test a single-platform executable archive for a GitHub release."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import zipfile
from importlib.metadata import distribution

ROOT = Path(__file__).resolve().parents[1]
NAME = "unreal-context-summary"


def build(target):
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        package = work / NAME
        package.mkdir()
        subprocess.run([
            sys.executable, "-m", "PyInstaller", "--onefile", "--name", NAME,
            "--distpath", package, ROOT / "unreal_context_summary.py"
        ], cwd=work, check=True)
        cli = package / (NAME + (".exe" if os.name == "nt" else ""))
        from importlib.metadata import version
        expected = os.environ.get("RELEASE_VERSION") or version(NAME)
        actual = subprocess.check_output([cli, "--version"], text=True, cwd=work).strip()
        if actual != f"{NAME} {expected}":
            raise RuntimeError(f"Expected {expected}, got {actual}")
        output = subprocess.check_output(
            [cli, ROOT / "examples/cook.log", "--no-stats"], cwd=work, text=True)
        if "ERROR line 3 [cook]" not in output or "(x2)" not in output:
            raise RuntimeError(output)
        shutil.copy(ROOT / "LICENSE", package)
        licenses = [Path(sys.base_prefix) / "LICENSE.txt",
                    Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"]
        shutil.copy(next(p for p in licenses if p.is_file()), package / "PYTHON-LICENSE.txt")
        dist = distribution("pyinstaller")
        license_file = next(p for p in dist.files if p.name == "COPYING.txt")
        shutil.copy(dist.locate_file(license_file), package / "PYINSTALLER-LICENSE.txt")
        with zipfile.ZipFile(ROOT / f"{NAME}-{target}.zip", "w", zipfile.ZIP_DEFLATED) as archive:
            for path in sorted(package.iterdir()):
                archive.write(path, path.name)


if __name__ == "__main__":
    build(sys.argv[1])
