"""Run business-knowledge ingestion from a source checkout."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from DataQuery.business_knowledge_cli import main  # noqa: E402

if __name__ == '__main__':
    main()
