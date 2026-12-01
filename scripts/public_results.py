"""Recalculate original online aggregates without credentials or model calls."""
import csv,json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
rows=list(csv.DictReader((root/'experiments/v3_online/agent_results.csv').open(encoding='utf-8')))
result={}
for strategy in ('full','compact','v3'):
 group=[r for r in rows if r['strategy']==strategy]
 result[strategy]={'runs':len(group),'correct':sum(r['artifact_correct']=='True' for r in group),'local_input_tokens':sum(int(r['local_input_tokens']) for r in group),'reported_credits':sum(float(r['reported_credits']) for r in group)}
print(json.dumps(result,indent=2))
