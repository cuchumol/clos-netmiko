from pathlib import Path
from datetime import datetime
from rich.console import Console


console = Console()

CURRENT_TIME = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')


BASE_DIR = Path(__file__).parent


DEFAULT_FILE_NAME =  BASE_DIR / 'topology.xlsx'
DEFAULT_SETTINGS_FILE_NAME =  BASE_DIR / 'settings.yaml'

RESULT_DIR = BASE_DIR / 'generated_topologies'
CONFIG_DIR = BASE_DIR / 'all_configs'

TEMPLATES_DIR = BASE_DIR / 'templates'
REQUIRED_TEMPLATES = {'full', 'links'}

TEMPLATES = [
    d.name for d in TEMPLATES_DIR.iterdir()
    if d.is_dir() and not d.name.startswith(('_', '.'))
]

STATE_DIR = BASE_DIR / 'state'

SCP_SERVER='172.16.102.128'

LOG_DIR = BASE_DIR / 'logs'