"""Work the waiting queue or one waiting claim from the command line."""

import argparse
from uuid import uuid4

from agent.main import run, waiting_claims


def main() -> None:
    parser = argparse.ArgumentParser(description="Work UnderCover claims.")
    parser.add_argument("claim_id", nargs="?")
    args = parser.parse_args()
    for claim_id in waiting_claims():
        if args.claim_id is None or args.claim_id == claim_id:
            print(f"{claim_id}: {run(claim_id, str(uuid4()))}")


if __name__ == "__main__":
    main()
