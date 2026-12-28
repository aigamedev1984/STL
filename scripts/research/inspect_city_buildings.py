"""Bounded CityWorks building-layer aggregate profiler; never exports source records."""
import argparse, json, math, statistics, urllib.parse, urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

URL="https://maps8.stlouis-mo.gov/arcgis/rest/services/CITYWORKS/CW_PRINT/MapServer/3"
AOI={"xmin":-90.196,"ymin":38.615,"xmax":-90.1735,"ymax":38.634}
WANTED=("BLDGHEIGHT","EAVEHEIGHT","ROOFFORM","BASEELEV","ROOFDIR","RoofDirAdj","Boundary_T","Const_Date","Demo_Date")

class CityServiceError(RuntimeError): pass

def request_json(url, params):
    req=urllib.request.Request(url+"?"+urllib.parse.urlencode(params),headers={"User-Agent":"STL-3D-Research/1.0"})
    with urllib.request.urlopen(req,timeout=45) as response: data=json.loads(response.read().decode("utf-8"))
    if not isinstance(data,dict): raise CityServiceError("Invalid JSON response")
    if "error" in data: raise CityServiceError(str(data["error"]))
    return data

def numeric_summary(values):
    v=sorted(values)
    if not v: return None
    def q(p):
        x=(len(v)-1)*p; lo=math.floor(x); hi=math.ceil(x)
        return v[lo] if lo==hi else v[lo]+(v[hi]-v[lo])*(x-lo)
    return {"count":len(v),"zeroCount":sum(x==0 for x in v),"positiveCount":sum(x>0 for x in v),"negativeCount":sum(x<0 for x in v),"min":v[0],"p10":q(.1),"median":statistics.median(v),"p90":q(.9),"max":v[-1]}

def inspect(max_features=5000,page_size=500):
    if max_features<1 or page_size<1: raise ValueError("limits must be positive")
    meta=request_json(URL,{"f":"json"})
    available={x.get("name","").casefold():x.get("name") for x in meta.get("fields",[])}
    fields=[available[x.casefold()] for x in WANTED if x.casefold() in available]
    oid=meta.get("objectIdField") or meta.get("objectIdFieldName")
    if not oid:
        oid=next((field.get("name") for field in meta.get("fields", [])
                  if field.get("type") == "esriFieldTypeOID"), None)
    if not oid: raise CityServiceError("Missing object ID field in metadata")
    records=[]; offset=0
    while len(records)<max_features:
        count=min(page_size,max_features-len(records))
        params={"f":"json","where":"1=1","geometry":json.dumps(AOI,separators=(",",":")),
          "geometryType":"esriGeometryEnvelope","inSR":"4326","spatialRel":"esriSpatialRelIntersects",
          "outSR":"6344","outFields":",".join(fields),"returnGeometry":"true",
          "resultOffset":str(offset),"resultRecordCount":str(count),"orderByFields":oid+" ASC"}
        page=request_json(URL+"/query",params); batch=page.get("features")
        if not isinstance(batch,list): raise CityServiceError("Missing feature list")
        if not batch: break
        records.extend(batch); offset+=len(batch)
        if len(batch)<count or not page.get("exceededTransferLimit",False): break
    report_fields={}; status_counts=Counter(); presence_by_status={}
    for feature in records:
        status=str(feature.get("attributes",{}).get("Boundary_T") or "Unspecified")
        status_counts[status]+=1
        presence_by_status.setdefault(status,{name:0 for name in fields})
        for name in fields:
            value=feature.get("attributes",{}).get(name)
            if value not in (None,""): presence_by_status[status][name]+=1
    for name in fields:
        vals=[x.get("attributes",{}).get(name) for x in records]
        present=[x for x in vals if x not in (None,"")]
        nums=[float(x) for x in present if isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(float(x))]
        report_fields[name]={"presentCount":len(present),"nullOrEmptyCount":len(records)-len(present),
          "numeric":numeric_summary(nums),"categories":dict(sorted(Counter(str(x) for x in present).items())[:20]) if not nums else None}
    types=Counter(); rings=vertices=missing=0
    for feature in records:
        g=feature.get("geometry")
        if not isinstance(g,dict): missing+=1
        elif isinstance(g.get("rings"),list):
            types["polygon"]+=1; rings+=len(g["rings"]); vertices+=sum(len(r) for r in g["rings"] if isinstance(r,list))
        elif isinstance(g.get("paths"),list):
            types["polyline"]+=1; vertices+=sum(len(p) for p in g["paths"] if isinstance(p,list))
        else: types["other"]+=1
    field_metadata=[]
    for item in metadata.get("fields",[]):
        name=item.get("name")
        if name in fields:
            domain=item.get("domain")
            field_metadata.append({"name":name,"alias":item.get("alias"),"type":item.get("type"),
              "length":item.get("length"),"domain":domain})
    extent=metadata.get("extent",{})
    layer_metadata={"description":metadata.get("description"),"copyrightText":metadata.get("copyrightText"),
      "displayField":metadata.get("displayField"),"geometryType":metadata.get("geometryType"),
      "objectIdField":oid,"spatialReference":extent.get("spatialReference")}
    return {"reportSchemaVersion":"1.0.0","layerMetadata":layer_metadata,"fieldMetadata":field_metadata,"source":{"service":"CITYWORKS/CW_PRINT","layerId":3,
      "layerName":meta.get("name"),"retrievedAtUtc":datetime.now(timezone.utc).isoformat(),
      "sourceSpatialReference":meta.get("extent",{}).get("spatialReference",{}).get("latestWkid") or meta.get("extent",{}).get("spatialReference",{}).get("wkid"),
      "outputSpatialReference":6344,"hasZ":meta.get("hasZ"),"boundedAoiWgs84":AOI,
      "queryLimit":max_features,"truncatedAtLimit":len(records)>=max_features},
      "coverage":{"returnedFeatureCount":len(records),"geometry":{"types":dict(sorted(types.items())),
      "missingGeometryCount":missing,"ringCount":rings,"vertexCount":vertices}},
      "statusCounts":dict(sorted(status_counts.items())),"fieldPresenceByBoundaryType":{k:dict(sorted(v.items())) for k,v in sorted(presence_by_status.items())},"fields":report_fields,"interpretation":{"unitsAndHeightSemanticsVerified":False,
      "verticalDatumVerified":False,"accuracyVerified":False,"sourceLineageVerified":False,
      "independentValidationPerformed":False,"productionEligible":False,
      "note":"Aggregate-only profile. No feature IDs, addresses, raw feature records, or geometries are emitted."}}

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--output",type=Path,required=True)
    p.add_argument("--max-features",type=int,default=5000); p.add_argument("--page-size",type=int,default=500)
    a=p.parse_args(); result=inspect(a.max_features,a.page_size); a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps({"featureCount":result["coverage"]["returnedFeatureCount"],"statusCounts":result["statusCounts"],"fields":result["fields"],"productionEligible":False},sort_keys=True))
if __name__=="__main__": main()
