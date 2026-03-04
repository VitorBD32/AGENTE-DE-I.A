"""CI helper to audit built wheel and other dependencies.

This script is intended to be called from CI and is cross-platform.
It will:
 - create a small venv '.audit-venv'
 - install any wheel found in 'dist/' into that venv
 - install pip-audit in the venv and run it (does not fail the script)
 - generate 'tmp_pip_audit_reqs.txt' in the workspace excluding 'agente-de-ia'
 - run pip-audit on that requirements file (will print results)

The script exits 0 to avoid failing the whole CI job; the workflow can be adjusted
if you want the CI to fail on vulnerabilities.
"""
import os
import sys
import subprocess
import glob
from pathlib import Path

root = Path(__file__).resolve().parents[1]
os.chdir(root)

def run(cmd, check=True, **kwargs):
    print("Running:", cmd)
    return subprocess.check_call(cmd, **kwargs) if check else subprocess.call(cmd, **kwargs)

def create_venv(venv_dir):
    run([sys.executable, '-m', 'venv', venv_dir])
    if os.name == 'nt':
        pip_path = Path(venv_dir) / 'Scripts' / 'pip.exe'
        py_path = Path(venv_dir) / 'Scripts' / 'python.exe'
    else:
        pip_path = Path(venv_dir) / 'bin' / 'pip'
        py_path = Path(venv_dir) / 'bin' / 'python'
    return str(pip_path), str(py_path)


def audit_wheel():
    venv_dir = '.audit-venv'
    pip_path, py_path = create_venv(venv_dir)
    run([pip_path, 'install', '--upgrade', 'pip'])
    wheels = glob.glob('dist/*.whl')
    if wheels:
        run([pip_path, 'install'] + wheels)
    run([pip_path, 'install', 'pip-audit'])
    try:
        run([py_path, '-m', 'pip_audit'])
    except subprocess.CalledProcessError:
        print('pip-audit in venv returned non-zero')


def audit_other_deps():
    # create requirements excluding local package
    reqs = subprocess.check_output([sys.executable, '-m', 'pip', 'freeze']).decode().splitlines()
    reqs = [r for r in reqs if not r.lower().startswith('agente-de-ia')]
    out = root / 'tmp_pip_audit_reqs.txt'
    out.write_text('\n'.join(reqs))
    print('Wrote', out)
    # install pip-audit in current interpreter and run against file
    try:
        run([sys.executable, '-m', 'pip', 'install', 'pip-audit'])
        run([sys.executable, '-m', 'pip_audit', '-r', str(out)])
    except subprocess.CalledProcessError:
        print('pip-audit on other deps returned non-zero')


if __name__ == '__main__':
    audit_wheel()
    audit_other_deps()
    sys.exit(0)
