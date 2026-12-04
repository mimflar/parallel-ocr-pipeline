import os

# Folder that holds master.py / worker.py, so paths work from any working directory
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def load_config(config_path):
    """Reads key=value lines into a dict. Blank lines and # comments are skipped."""
    config = {}
    with open(config_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, value = line.split('=', 1)
            config[key.strip()] = value.strip()
    return config


def resolve_path(path, relative_to):
    """Returns an absolute path. Relative paths are taken from `relative_to`, not the cwd."""
    path = os.path.expanduser(path)
    if not os.path.isabs(path):
        path = os.path.join(relative_to, path)
    return os.path.normpath(path)


def config_path_from_args(argv, default_name):
    """Uses the first command-line argument as the config path, else the default next to the script."""
    if len(argv) > 1:
        return os.path.abspath(argv[1])
    return os.path.join(BASE_DIR, default_name)


def setup_tessdata():
    """Points Tesseract at the repo's tessdata folder, if one exists next to or above this script."""
    for candidate in (os.path.join(BASE_DIR, 'tessdata'), os.path.join(BASE_DIR, '..', 'tessdata')):
        candidate = os.path.normpath(candidate)
        if os.path.isfile(os.path.join(candidate, 'eng.traineddata')):
            os.environ['TESSDATA_PREFIX'] = candidate
            return candidate
    return None  # fall back to the system Tesseract install's own tessdata
