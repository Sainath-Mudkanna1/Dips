import os
import sys

project_dir = os.path.dirname(os.path.abspath(__file__))
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

from app import app


def main():
    print("=== Himyagiri Venture Routes ===")
    for rule in sorted(app.url_map.iter_rules(), key=lambda r: r.rule):
        if rule.endpoint.startswith("static"):
            continue
        methods = ",".join(sorted(m for m in rule.methods if m not in {"HEAD", "OPTIONS"}))
        print(f"{rule.rule:32s} [{methods}] -> {rule.endpoint}")


if __name__ == "__main__":
    main()
