import subprocess, sys
sys.exit(subprocess.run([sys.executable, "-B", "-m", "floorreport", "--version"]).returncode)
