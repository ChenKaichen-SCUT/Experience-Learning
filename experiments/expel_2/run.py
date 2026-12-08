"""Reproducible entry points. 'verify' runs offline using only the standard library."""

import argparse


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["prepare", "blind", "intervene", "analyze", "verify", "run"])
    action = parser.parse_args().action
    if action in ("prepare", "run"):
        from prepare_transfer import build
        build()
    if action in ("blind", "run"):
        from analyze_experiences import run_blind
        run_blind()
    if action in ("intervene", "run"):
        from evaluate_interventions import run_episodes
        run_episodes()
    if action in ("analyze", "run"):
        from analyze_transfer import analyze
        analyze()
    if action in ("verify", "run"):
        from verify2 import verify
        verify()


if __name__ == "__main__":
    main()
