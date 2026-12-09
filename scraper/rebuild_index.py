import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from run import build_index
build_index()
