import os
import re
import glob
import argparse
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def find_client_secrets_file(explicit_path: str | None = None) -> str:
    if explicit_path:
        if not os.path.exists(explicit_path):
            raise FileNotFoundError(f"Client secrets file not found: {explicit_path}")
        return explicit_path

    candidates = []
    for pattern in ("client_secrets.json", "client_secret*.json"):
        candidates.extend(glob.glob(pattern))
    if not candidates:
        raise FileNotFoundError(
            "No client_secrets.json or client_secret*.json found in project root."
        )
    return sorted(candidates)[0]


def update_env_youtube_token(token_json: str, env_path: str = ".env") -> None:
    single_line = token_json.strip().replace("\n", "")
    new_line = f"YOUTUBE_TOKEN_JSON='{single_line}'"

    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            content = f.read()
        if re.search(r"^YOUTUBE_TOKEN_JSON=.*$", content, flags=re.MULTILINE):
            content = re.sub(
                r"^YOUTUBE_TOKEN_JSON=.*$",
                lambda _: new_line,
                content,
                flags=re.MULTILINE,
            )
        else:
            if content and not content.endswith("\n"):
                content += "\n"
            content += new_line + "\n"
    else:
        content = new_line + "\n"

    with open(env_path, "w", encoding="utf-8") as f:
        f.write(content)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate YouTube OAuth2 YOUTUBE_TOKEN_JSON")
    parser.add_argument("--secrets", help="Path to Google OAuth client_secret JSON file")
    parser.add_argument("--env-file", default=".env", help="Target .env file to update")
    args = parser.parse_args()

    secrets_path = find_client_secrets_file(args.secrets)
    print(f"Using OAuth client file: {secrets_path}")
    print("Opening browser for Google/YouTube authorization...")

    flow = InstalledAppFlow.from_client_secrets_file(secrets_path, scopes=SCOPES)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    token_json = creds.to_json()

    update_env_youtube_token(token_json, env_path=args.env_file)
    print(f"\nSaved YOUTUBE_TOKEN_JSON into {args.env_file}!")
    print("\n--- Copy this exact value into GitHub Secret: YOUTUBE_TOKEN_JSON ---")
    print(token_json)


if __name__ == "__main__":
    main()
