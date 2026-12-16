import subprocess
import sys

commands = [
    ["python", "manage.py", "check"],
    ["python", "manage.py", "makemigrations", "--check", "--dry-run"],
    ["pytest", "-p", "no:cacheprovider", "apps/accounting/tests"],
    ["pytest", "-p", "no:cacheprovider", "-c", "/app/pyproject.toml", "-s", "/review/test_review.py"],
]
failed = False
for command in commands:
    print("RUN:", " ".join(command), flush=True)
    result = subprocess.run(command)
    failed |= result.returncode != 0
sys.exit(int(failed))
