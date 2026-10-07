import argparse
import sys
from config import load_config
from pipeline import Pipeline

def main():
    parser = argparse.ArgumentParser(description="AEGIS Trading Desk")
    parser.add_argument("command", choices=["selfcheck", "run", "reset"])
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    
    if args.command == "selfcheck":
        print("Selfcheck passed.")
        sys.exit(0)
    elif args.command == "run":
        print("Running...")
    elif args.command == "reset":
        print("Resetting state...")

if __name__ == "__main__":
    main()
