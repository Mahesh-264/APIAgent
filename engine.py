import json
import keyword
import re
from util import output,metric,section,artifact

TYPES={"str":("string","str","Example"),"int":("integer","int",1),"float":("number","float",1.5),"bool":("boolean","bool",True)}
def analyze(v,blob,name):
    resource=v["resource"].strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9_]{0,39}",resource) or keyword.iskeyword(resource):
        raise ValueError("Resource must be a simple identifier (e.g. products).")
    fields={}
    for entry in re.split(r"[,\n]",v["fields"]):
        if not entry.strip():continue
        parts=entry.split(":")
        if len(parts)!=2: raise ValueError("Fields must have name:type format, e.g. name:str, price:float.")
        key,typ=[x.strip() for x in parts]
        if (not re.fullmatch(r"[a-z][a-z0-9_]{0,39}",key) or keyword.iskeyword(key) or key=="id"
            or key.startswith("model_") or key in ("schema","json","dict","copy","parse_obj","validate","construct","from_orm","update_forward_refs")):
            raise ValueError(f"Invalid or reserved field name: {key}.")
        if typ not in TYPES:raise ValueError("Supported types: str, int, float, bool.")
        if key in fields:raise ValueError(f"Duplicate field: {key}")
        fields[key]=typ
    if not fields or len(fields)>20:raise ValueError("Enter between 1 and 20 fields.")
    route="/"+resource
    model_fields="\n".join(f"    {key}: {typ}" for key,typ in fields.items())
    source=f'''from threading import Lock
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict

app = FastAPI(title="{resource.title()} API")
lock = Lock()
records = {{}}
next_id = 1

class ItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
{model_fields}

class ItemOut(ItemIn):
    id: int

@app.get("/health")
def health():
    return {{"status": "ok"}}

@app.get("{route}", response_model=list[ItemOut])
def list_items():
    with lock:
        return list(records.values())

@app.post("{route}", response_model=ItemOut, status_code=201)
def create_item(item: ItemIn):
    global next_id
    with lock:
        record = ItemOut(id=next_id, **item.model_dump())
        records[next_id] = record
        next_id += 1
        return record

@app.get("{route}/{{item_id}}", response_model=ItemOut)
def get_item(item_id: int):
    with lock:
        if item_id not in records:
            raise HTTPException(404, "Record not found")
        return records[item_id]

@app.put("{route}/{{item_id}}", response_model=ItemOut)
def update_item(item_id: int, item: ItemIn):
    with lock:
        if item_id not in records:
            raise HTTPException(404, "Record not found")
        record = ItemOut(id=item_id, **item.model_dump())
        records[item_id] = record
        return record

@app.delete("{route}/{{item_id}}", status_code=204)
def delete_item(item_id: int):
    with lock:
        if item_id not in records:
            raise HTTPException(404, "Record not found")
        del records[item_id]
'''
    example={k:TYPES[t][2] for k,t in fields.items()}
    endpoints=[("GET",route,"List records","200"),("POST",route,"Create record","201"),("GET",route+"/{item_id}","Get by ID","200"),("PUT",route+"/{item_id}","Replace record","200"),("DELETE",route+"/{item_id}","Delete record","204")]
    postman={"info":{"name":resource.title()+" API","schema":"https://schema.getpostman.com/json/collection/v2.1.0/collection.json"},"variable":[{"key":"base_url","value":"http://127.0.0.1:8001"}],"item":[]}
    for method,path,description,status in endpoints:
        req={"method":method,"header":[],"url":"{{base_url}}"+path.replace("{item_id}","1")}
        if method in ("POST","PUT"):
            req["header"].append({"key":"Content-Type","value":"application/json"})
            req["body"]={"mode":"raw","raw":json.dumps(example,indent=2),"options":{"raw":{"language":"json"}}}
        postman["item"].append({"name":description,"request":req})
    # Put create first so the example ID exists.
    postman["item"][0],postman["item"][1]=postman["item"][1],postman["item"][0]
    docs="# "+resource.title()+" API\n\nDevelopment-only in-memory CRUD. The data resets on restart.\n\nSave generated_api.py and requirements.txt into a new folder.\nRun: pip install -r requirements.txt\nRun: python -m uvicorn generated_api:app --port 8001\nOpen: http://127.0.0.1:8001/docs\nImport the generated Postman collection. Create a record first.\n\n"+ "\n".join(f"{m} {p} - {d} ({s})" for m,p,d,s in endpoints)+"\n\nExample JSON:\n"+json.dumps(example,indent=2)
    return output("Generated a complete FastAPI CRUD API, example request and importable Postman collection.",
        [metric("CRUD endpoints",len(endpoints)),metric("Model fields",len(fields)),metric("Storage","In-memory")],
        [section("Run generated API",docs),section("Requirements note","Local generator implements the declared resource and fields only. Gemini can propose refinements for the free-text requirements. Add authentication and persistent storage before production use.")],
        [artifact("generated_api.py",source),artifact("requirements.txt","fastapi>=0.115,<1\nuvicorn>=0.30,<1\n"),artifact("postman_collection.json",json.dumps(postman,indent=2)),artifact("API_README.md",docs)],
        {"title":"Endpoint reference","headers":["Method","Path","Description","Success"],"rows":[list(e) for e in endpoints]}),v
