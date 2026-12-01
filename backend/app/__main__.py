import argparse
import logging
import os

from backend.app.core.config import Settings
from backend.app.db import create_database, upgrade_database


def main():
    parser = argparse.ArgumentParser(description="Run the RootSignal application")
    parser.add_argument("command", choices=["migrate", "seed", "model", "analyze", "serve"])
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if args.command == "model":
        from huggingface_hub import snapshot_download

        from backend.app.ml.embeddings import MODEL, REVISION

        snapshot_download(
            repo_id=MODEL,
            revision=REVISION,
            allow_patterns=[
                "*.json", "*.txt", "1_Pooling/config.json", "model.safetensors",
            ],
        )
        print("Pinned MiniLM model available in the local Hugging Face cache.")
        return
    if args.command == "serve":
        import uvicorn

        uvicorn.run("backend.app.main:app", host=os.getenv("HOST", "127.0.0.1"),
                    port=int(os.getenv("PORT", "8000")), access_log=False)
        return
    settings = Settings.load()
    engine, sessions = create_database(settings.database_url)
    if args.command == "migrate":
        upgrade_database(engine)
        return
    with sessions() as session:
        if args.command == "seed":
            from backend.app.core.security import hash_password
            from backend.seed import seed_demo

            demo_passwords = {role: os.getenv(f"DEMO_{role.upper()}_PASSWORD")
                              for role in ("citizen", "officer", "admin")}
            if settings.secure_cookie and not all(demo_passwords.values()):
                parser.error("Set all three DEMO_*_PASSWORD values before seeding production.")
            if settings.secure_cookie and any(len(password) < 16 for password in demo_passwords.values()):
                parser.error("Production demo passwords must each have at least 16 characters.")
            if settings.secure_cookie and len(set(demo_passwords.values())) != 3:
                parser.error("Production demo passwords must be distinct.")
            defaults = {"citizen": "Citizen-demo-29!", "officer": "Officer-demo-29!", "admin": "Admin-demo-29!"}
            result = seed_demo(session, hash_password,
                               {role: value or defaults[role] for role, value in demo_passwords.items()})
            session.commit()
            print(f"Synthetic seed completed: {result}")
        else:
            from backend.app.ml.pipeline import run_analysis

            result = run_analysis(sessions)
            print(result)
            if result["state"] != "succeeded":
                raise SystemExit(1)


if __name__ == "__main__":
    main()
