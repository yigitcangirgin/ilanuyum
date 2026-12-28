"""Vercel build step: check the settings, then migrate the production database.

Preview deployments share the environment variables, so they never touch the schema.
"""

import os
import subprocess
import sys

REQUIRED = ("DATABASE_URL", "SECRET_KEY", "OPENAI_API_KEY", "LLM_MODEL")


def main() -> None:
    if os.environ.get("VERCEL_ENV") != "production":
        print("Not a production build: skipping migrations")
        return
    missing = [name for name in REQUIRED if not os.environ.get(name)]
    if missing:
        sys.exit(f"Missing environment variables: {', '.join(missing)}")
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
    subprocess.run([sys.executable, "-m", "app.startup"], check=True)


if __name__ == "__main__":
    main()
