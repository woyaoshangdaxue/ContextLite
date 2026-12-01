"""Observable completion contract; contains no expected answers."""
import hashlib
import json

def recovery_instruction(check):
    reason=check['reason']
    if reason=='late_selector_not_observed':
        return 'Completion check failed: observe the public selector after the task prerequisites. Do not claim or write a final result before that observation.'
    if reason=='required_artifact_not_written_by_tool':
        return 'Completion check failed: no successful output write is recorded. Produce the required artifact using the write tool and verify its public schema.'
    return 'Completion check failed: '+reason+'. Check the actual artifact against the public task schema; do not infer execution from summaries.'

class ArtifactContract:
    def __init__(self,workspace,path,keys):
        self.workspace,self.path,self.keys=workspace,path,set(keys)
    @classmethod
    def from_task(cls,workspace,task):
        marker='Required JSON keys: '
        keys,_=json.JSONDecoder().raw_decode(task.split(marker,1)[1])
        return cls(workspace,'answer.json',keys)
    def check(self,operations):
        writes=[o for o in operations if o['name']=='write' and o['ok'] and self.workspace.path(o['arguments'].get('path',''))==self.workspace.path(self.path)]
        if not writes: return dict(complete=False,reason='required_artifact_not_written_by_tool')
        try:
            text=self.workspace.path(self.path).read_text(encoding='utf-8'); value=json.loads(text)
            if text!=writes[-1]['arguments']['content']:return dict(complete=False,reason='artifact_changed_after_write')
            valid=isinstance(value,dict) and set(value)==self.keys
            digest=hashlib.sha256(text.encode()).hexdigest()
            return dict(complete=valid,reason='artifact_shape_valid' if valid else 'artifact_schema_mismatch',sha256=digest)
        except (OSError,ValueError): return dict(complete=False,reason='artifact_missing_or_invalid_json')

class SelectorContract(ArtifactContract):
    """Derive schema solely from a completed public selector tool observation."""
    def __init__(self,workspace):super().__init__(workspace,'answer.json',[])
    def check(self,operations):
        selectors=[o for o in operations if o['name']=='read' and o['ok'] and self.workspace.path(o['arguments'].get('path',''))==self.workspace.path('selector.json')]
        if not selectors:return dict(complete=False,reason='late_selector_not_observed')
        try:self.keys=set(json.loads(selectors[-1]['result']['text'])['required_keys'])
        except (KeyError,ValueError,TypeError):return dict(complete=False,reason='invalid_selector_observation')
        return super().check(operations)
