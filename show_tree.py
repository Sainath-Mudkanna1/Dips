import os

IGNORE_DIRS = {"__pycache__", ".git", ".venv", "venv", "instance", ".pytest_cache"}


def print_tree(root, prefix=""):
    entries = sorted(os.listdir(root))
    visible = [e for e in entries if e not in IGNORE_DIRS and not e.endswith(".pyc")]
    for idx, name in enumerate(visible):
        path = os.path.join(root, name)
        connector = "`-- " if idx == len(visible) - 1 else "|-- "
        print(prefix + connector + name)
        if os.path.isdir(path):
            extension = "    " if idx == len(visible) - 1 else "|   "
            print_tree(path, prefix + extension)


if __name__ == "__main__":
    base = os.path.dirname(os.path.abspath(__file__))
    print(os.path.basename(base) + "/")
    print_tree(base)
