"""Run RAG collection in the Agent environment; score separately with Ragas."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / 'src'))
from evals.rag_cli import main

if __name__ == '__main__':
    main()

