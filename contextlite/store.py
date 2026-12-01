import hashlib
import json
import sqlite3
import numpy as np
import math
import re
import os
import posixpath

def source_identity(path):
    if '://' in path:return path
    value=posixpath.normpath(path.replace('\\','/'))
    return value.casefold() if os.name=='nt' else value

class Store:
    def __init__(self, path, provider):
        self.db = sqlite3.connect(str(path))
        self.provider = provider
        self.db.execute('CREATE TABLE IF NOT EXISTS chunks (id TEXT PRIMARY KEY, text TEXT, source TEXT, vector TEXT)')
        self.db.execute('CREATE TABLE IF NOT EXISTS cache (id TEXT PRIMARY KEY, vector TEXT)')
        self.db.execute('CREATE TABLE IF NOT EXISTS evidence_blobs (hash TEXT PRIMARY KEY, text TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS evidence_sources (ref TEXT PRIMARY KEY, path TEXT, call_id TEXT, hash TEXT, keys_json TEXT, offset INTEGER, length INTEGER, pointer TEXT)')
        self.db.execute('CREATE TABLE IF NOT EXISTS evidence_fragments (ref TEXT, pointer TEXT, offset INTEGER, length INTEGER, PRIMARY KEY(ref,pointer))')
        self.retrieval_events=[]

    def archive_evidence(self,text,path,call_id,offset=0):
        """Source-level immutable archive with exact, source-relative spans."""
        digest=hashlib.sha256(text.encode()).hexdigest()
        ref=hashlib.sha256(json.dumps([path,call_id,digest,offset],ensure_ascii=False).encode()).hexdigest()[:24]
        self.db.execute('INSERT OR IGNORE INTO evidence_blobs VALUES (?,?)',(digest,text))
        fragments=[];key_names=set()
        def walk(value,pointer):
            if isinstance(value,dict):
                for key,child in value.items():key_names.add(str(key));walk(child,pointer+'/'+str(key).replace('~','~0').replace('/','~1'))
            elif isinstance(value,list):
                for i,child in enumerate(value):walk(child,pointer+'/'+str(i))
            else:fragments.append(pointer)
        try:
            from .compression import strict_json
            obj=strict_json(text);walk(obj,'')
        except ValueError:fragments=[]
        if path.lower().endswith('.csv') and not key_names:
            import csv,io
            try:key_names.update(next(csv.reader(io.StringIO(text,newline=''),strict=True),[]))
            except csv.Error:pass
        keys=sorted(key_names)
        self.db.execute('INSERT OR IGNORE INTO evidence_sources VALUES (?,?,?,?,?,?,?,?)',(ref,path,call_id,digest,json.dumps(keys,ensure_ascii=False),offset,len(text),''))
        from .compression import json_spans
        try:
            for pointer,(start,length) in json_spans(text).items():
                self.db.execute('INSERT OR IGNORE INTO evidence_fragments VALUES (?,?,?,?)',(ref,pointer,offset+start,length))
        except (ValueError,IndexError):pass
        if path.lower().endswith('.csv'):
            import csv,io
            lines=text.splitlines(keepends=True);ends=[0]
            for line in lines:ends.append(ends[-1]+len(line))
            reader=csv.reader(io.StringIO(text,newline=''),strict=True);previous=0
            try:
                for i,record in enumerate(reader):
                    finish=reader.line_num;start=ends[previous];length=ends[finish]-start;previous=finish
                    self.db.execute('INSERT OR IGNORE INTO evidence_fragments VALUES (?,?,?,?)',(ref,f'/rows/{i}',offset+start,length))
            except csv.Error:pass
        # Offsets refer to original source characters, never reserialized JSON.
        self.db.commit()
        return ref

    def evidence_catalog(self):
        return [dict(ref=r[0],path=r[1],call_id=r[2],hash=r[3],keys=json.loads(r[4]),offset=r[5],length=r[6],pointer=r[7]) for r in self.db.execute('SELECT * FROM evidence_sources ORDER BY rowid')]

    def restore_evidence(self,ref,offset=0,limit=None,pointer=None):
        if offset<0 or (limit is not None and limit<0):raise ValueError('Invalid fragment range')
        row=self.db.execute('SELECT b.text,s.path,s.call_id,s.hash,s.offset FROM evidence_sources s JOIN evidence_blobs b ON b.hash=s.hash WHERE s.ref=?',(ref,)).fetchone()
        if not row:raise ValueError('Unknown evidence reference')
        text=row[0]
        source_start=row[4]
        if hashlib.sha256(text.encode()).hexdigest()!=row[3]:raise ValueError('Archive integrity failure')
        if pointer is not None:
            fragment=self.db.execute('SELECT f.offset,f.length,s.offset FROM evidence_fragments f JOIN evidence_sources s ON s.ref=f.ref WHERE f.ref=? AND f.pointer=?',(ref,pointer)).fetchone()
            if fragment is None:raise ValueError('Unknown or ambiguous JSON pointer')
            start,length,base=fragment;text=text[start-base:start-base+length];source_start=start
        result=dict(ref=ref,path=row[1],call_id=row[2],hash=row[3],offset=offset,total_chars=len(text),pointer=pointer,text=text[offset:offset+limit] if limit is not None else text[offset:])
        result.update(source_offset=source_start+offset,length=len(result['text']),fragment_hash=hashlib.sha256(result['text'].encode()).hexdigest())
        self.retrieval_events.append(dict(method='exact_ref',ref=ref,pointer=pointer,offset=offset,length=len(result['text'])))
        return result

    def retrieve_evidence(self,query=None,ref=None,path=None,key=None,k=3):
        if ref:return [self.restore_evidence(ref)]
        catalog=self.evidence_catalog()
        selected=[r for r in catalog if (path is None or source_identity(r['path'])==source_identity(path)) and (key is None or key in r['keys'] or self.db.execute('SELECT 1 FROM evidence_fragments WHERE ref=? AND pointer=?',(r['ref'],key)).fetchone())] if path is not None or key is not None else []
        method='exact_source'
        if not selected and query:
            method='keyword_bm25';terms=re.findall(r'\w+',query.lower());docs=[re.findall(r'\w+',(' '.join([r['path']]+r['keys'])+' '+self.db.execute('SELECT text FROM evidence_blobs WHERE hash=?',(r['hash'],)).fetchone()[0]).lower()) for r in catalog]
            average=sum(map(len,docs))/max(1,len(docs));ranked=[]
            for item,words in zip(catalog,docs):
                score=0
                for term in terms:
                    tf=words.count(term);df=sum(term in d for d in docs)
                    score+=math.log(1+(len(docs)-df+.5)/(df+.5))*tf*2.2/(tf+1.2*(.25+.75*len(words)/max(1,average))) if tf else 0
                if score>0:ranked.append((score,item))
            selected=[r for score,r in sorted(ranked,key=lambda x:-x[0])]
        results=[]
        for item in selected:
            pointers=[key] if key and key.startswith('/') else []
            if key and not key.startswith('/'):
                pointers=[p for (p,) in self.db.execute('SELECT pointer FROM evidence_fragments WHERE ref=?',(item['ref'],)) if p and p.rsplit('/',1)[-1].replace('~1','/').replace('~0','~')==key]
            for pointer in pointers or [None]:
                results.append(self.restore_evidence(item['ref'],pointer=pointer))
                if len(results)>=k:break
            if len(results)>=k:break
        self.retrieval_events.append(dict(method=method,query=query,path=path,key=key,hits=len(results)))
        return results

    def put(self, text, source):
        ref = hashlib.sha256((source+'\0'+text).encode()).hexdigest()[:24]
        self.db.execute('INSERT OR IGNORE INTO chunks VALUES (?,?,?,NULL)',(ref,text,source))
        self.db.commit()
        return ref

    def read(self, ref, offset=0, limit=2000):
        row = self.db.execute('SELECT text,source FROM chunks WHERE id=?',(ref,)).fetchone()
        if not row:
            raise ValueError('Unknown reference')
        return dict(ref=ref, source=row[1], offset=offset, total_chars=len(row[0]), text=row[0][offset:offset+limit])

    async def vector(self,text):
        namespace = self.provider.env.get('EMBEDDING_MODEL','mock') + ':' + self.provider.env.get('EMBEDDING_DIMENSIONS','') + ':' + self.provider.env.get('EMBEDDING_BASE_URL','')
        key = hashlib.sha256((namespace+text).encode()).hexdigest()
        row = self.db.execute('SELECT vector FROM cache WHERE id=?',(key,)).fetchone()
        if row:
            return json.loads(row[0])
        v = (await self.provider.embed([text]))[0]
        self.db.execute('INSERT OR REPLACE INTO cache VALUES (?,?)',(key,json.dumps(v)))
        self.db.commit()
        return v

    async def index(self,ref):
        raw = self.read(ref,0,10**9)
        # Bounded chunks retain parent provenance, precise offsets are in source.
        for offset in range(0,len(raw['text']),1200):
            text = raw['text'][offset:offset+1400]
            child = self.put(text,f'{ref}@{offset}')
            row = self.db.execute('SELECT vector FROM chunks WHERE id=?',(child,)).fetchone()
            if row[0] is None:
                v = await self.vector(text)
                self.db.execute('UPDATE chunks SET vector=? WHERE id=?',(json.dumps(v),child))
        self.db.commit()

    async def search(self,query,k=3,budget=1000,allow_semantic=False):
        from .tokens import count
        exact=self.retrieve_evidence(query=query,k=k)
        if exact:
            result=[]
            for item in exact:
                if count(item)<=budget:result.append(dict(item,score=1.0));budget-=count(item)
            return result
        if not allow_semantic:
            terms=set(re.findall(r'\w+',query.lower()));candidates=[]
            for ref,text,source in self.db.execute('SELECT id,text,source FROM chunks'):
                score=len(terms & set(re.findall(r'\w+',text.lower())))
                if score:candidates.append((score,ref,text,source))
            result=[]
            for score,ref,text,source in sorted(candidates,reverse=True):
                item=dict(ref=ref,text=text,source=source,score=score)
                if count(item)<=budget:result.append(item);budget-=count(item)
                if len(result)>=k:break
            return result
        if not self.db.execute('SELECT 1 FROM chunks WHERE vector IS NOT NULL LIMIT 1').fetchone():return []
        q = np.array(await self.vector(query))
        scores = []
        for ref,text,source,vector in self.db.execute('SELECT * FROM chunks WHERE vector IS NOT NULL'):
            v = np.array(json.loads(vector))
            score = float(q@v/(np.linalg.norm(q)*np.linalg.norm(v)+1e-9))
            scores.append((score,ref,text,source))
        results=[]
        for score,ref,text,source in sorted(scores,reverse=True):
            item=dict(ref=ref,text=text,source=source,score=score)
            size=count(item)
            if size<=budget:
                results.append(item); budget-=size
            if len(results)>=k: break
        return results

    def close(self):
        self.db.close()
