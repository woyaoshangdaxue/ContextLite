"""Summarize regenerated offline coverage, without historical private traces."""
import argparse,json
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('--input',type=Path,required=True);args=p.parse_args()
rows=json.loads((args.input/'offline_results.json').read_text(encoding='utf-8'))
correct=sum(bool(r['offline_oracle_artifact_correct']) for r in rows)
print(json.dumps(dict(programmatic_runs=len(rows),correct=correct,model_calls=0,measures_llm_success=False),indent=2))
assert correct==len(rows)
