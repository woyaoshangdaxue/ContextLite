"""Offline recomputation of the original static corpus; no provider imports."""
import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from contextlite.compression import encode,decode,equivalent
from contextlite.tokens import count
root=Path(__file__).resolve().parents[1]
corpus=json.loads((root/'experiments/v3/data/static_inputs.json').read_text(encoding='utf-8'))
raw=encoded=valid=0
for item in corpus:
 text=item['text']; kind=item['kind']; packet=encode(text,kind)
 raw+=count(text);encoded+=count(packet.text)
 valid+=bool(equivalent(text,decode(packet),kind))
print(json.dumps(dict(samples=len(corpus),raw_tokens=raw,encoded_tokens=encoded,semantic_roundtrips=valid),indent=2))
assert valid==len(corpus)
